"""
What JARVIS is doing right now. Each command the robot runs is a Task on its own thread, so several go at once. Every task
has its own cancel switch and belongs to one agent. In terminal mode there are no tasks: current() is None.
"""

import itertools
import re
import threading
import time
import traceback

import jarvis_events

# name: (what it is called, what it does, colour)
AGENTS = {
    "scout": ("Scout", "looks at your screen and reads files", "#8fc7ff"),
    "dj": ("DJ", "plays music", "#c9a2ff"),
    "tube": ("Tube", "searches YouTube", "#ff8f8f"),
    "sage": ("Sage", "looks things up", "#7fe0c3"),
    "clipper": ("Clipper", "makes your Shorts", "#ffb86b"),
    "penny": ("Penny", "handles mail, reminders and lists", "#ffd965"),
    "dash": ("Dash", "opens apps and websites", "#9be37a"),
    "vera": ("Vera", "checks the others' work", "#aab4cc"),
}
_INTENTS = {
    "scout": "screen reading find_file",
    "dj": "play_music entertainment",
    "tube": "youtube",
    "sage": "research news weather restaurant events_summary suggestions decision aiml clipboard",
    "clipper": "daily_clips youtube_shorts clip_live instagram_reels channel_management media progress",
    "penny": "send_email check_email reminder calendar alerts todo expense memory_save memory_recall communication focus briefing",
    "dash": "quick hands open_website system system_stats directions maps workflow dashboard website_builder project_starter developer typing",
    "vera": "check",
}
_AGENT_OF = {intent: agent for agent, intents in _INTENTS.items() for intent in intents.split()}

_local, _lock, _numbers = threading.local(), threading.Lock(), itertools.count(1)
_running = {}


class Task:
    def __init__(self, text):
        self.id, self.text, self.intent, self.note = next(_numbers), text, "", ""
        self.cancel = threading.Event()
        self.answered = False                 # the command itself is done; a job it started may still be running
        self.began, self.threads = time.time(), 0
        self.replies, self.details = [], []
        self.ignored = self.shown = False
        self.followup = False                 # said without his name, soon after his answer: it may be for somebody else
        self.quiet = 0                        # until then its words are only shown: you talked over them

    @property
    def agent(self):
        return _AGENT_OF.get(self.intent, "")

    def public(self):
        return {"id": self.id, "text": self.text, "intent": self.intent, "agent": self.agent, "note": self.note, "began": self.began,
                "answered": self.answered, "stopping": self.cancel.is_set()}


def current():
    """The task this thread works for, or None"""
    return getattr(_local, "task", None)


def running():
    """Oldest first. Something you cancelled is gone at once, except a video job, which finishes its step first."""
    with _lock:
        return [t for t in _running.values() if not t.ignored and (not t.cancel.is_set() or t.agent == "clipper")]


def changed():
    jarvis_events.emit("tasks", list=[t.public() for t in running()])


def _stop_if_cancelled():
    if current() and current().cancel.is_set():
        import control
        raise control.Cancelled


def step(intent, text):
    """This task goes on with `text`; the agent for `intent` takes it over. Ends the task here if you stopped it."""
    _stop_if_cancelled()
    task = current()
    if task:
        task.intent, task.note = intent, text
        changed()
    name = AGENTS[_AGENT_OF[intent]][0]
    print(f"[TEAM] {name}: {text}")
    jarvis_events.emit("line", text=f"{name}: {text}")


def pause(seconds):
    """Sleep, but wake at once when you stop the task"""
    current().cancel.wait(seconds) if current() else time.sleep(seconds)
    _stop_if_cancelled()


def for_agent(text):
    """The command without the agent it was meant for: "Sage, research cars" -> "research cars" """
    return re.sub(rf"^(?:(?:hey|ok|okay|jarvis|please|tell|ask)[, ]+)*(?:{'|'.join(AGENTS)})[, ]+(?:to )?(?=(?:can|could|please|research|deep|do|look|find|"
                  r"play|open|check|search|remind|read|what|tell|show|get|start|run|make|send|conduct)\b)", "", text, flags=re.I)


def _go(task, work, name):
    with _lock:
        _running[task.id] = task
        task.threads += 1

    def run():
        _local.task = task
        try:
            work()
        except BaseException as e:            # Cancelled is not an Exception
            if type(e).__name__ != "Cancelled":
                traceback.print_exc()
        finally:
            _local.task = None
            with _lock:
                task.threads -= 1
                if not task.threads:
                    _running.pop(task.id, None)
            changed()
    threading.Thread(target=run, name=name, daemon=True).start()
    changed()


def start(text, work, intent="", background=False):
    """background: nobody is waiting for an answer"""
    task = Task(text)
    task.intent, task.answered = intent, background
    _go(task, work, f"task-{task.id}")
    return task


def thread(work):
    """A background job. Started by a task, it belongs to that task, which then lasts until the job ends."""
    if current():
        _go(current(), work, f"job-{current().id}")
    else:
        threading.Thread(target=work, daemon=True).start()


def cancel(task):
    task.cancel.set()
    if task.agent == "clipper":
        import job_status
        job_status.cancel()
    changed()
