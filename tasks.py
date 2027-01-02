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
    "scout": "phone screen reading find_file",
    "dj": "play_music entertainment",
    "tube": "youtube",
    "sage": "quiz research news weather restaurant events_summary suggestions decision aiml clipboard",
    "clipper": "daily_clips youtube_shorts clip_live instagram_reels channel_management media progress",
    "penny": "clients send_email check_email reminder calendar alerts todo expense memory_save memory_recall communication focus briefing",
    "dash": "quick hands office design open_website system system_stats directions maps workflow dashboard website_builder project_starter developer typing",
    "vera": "check self_check site_test critic",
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
        self.fact = None                      # something lasting about you that the AI noticed in it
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


_NAMES = "|".join(AGENTS)
_CALL = r"^(?:(?:hey|hi|ok|okay|so|now|and|please|jarvis|can|could|will|would|you|use|i|want|to|me|let'?s|tell|ask|get|let|have|make|agent|my|your)[, ]+)*"
_VERBS = (r"(?:can|could|please|research|deep|do|look|find|play|open|check|search|remind|read|what|tell|show|get|start|run|make|send|conduct|verify|write|add|give|"
          r"pause|skip|stop|launch|close|set|cut|clip|explain|compare|draw|note|create|summari[sz]e)\b")
# how speech recognition writes their names, where somebody is being spoken to or about
_SOUNDS = {"vera": "veera|vira|viera|wera|beera|vara|verra", "penny": "pennie|peny|penney", "sage": "saj|saage|sej|saige", "scout": "scott|skout|scouts",
           "clipper": "klipper|clippers|flipper|clippa", "tube": "toob|tubes", "dj": "dee ?jay|d j"}


def fix_agents(text):
    """"ask Veera to check it" -> "ask Vera to check it" """
    about = re.search(r"\bagents?\b", text, re.I)
    for name, sounds in _SOUNDS.items():
        before = r"\b" if about else r"(?:^|\b(?:use|ask|tell|hey|jarvis|call|let|have|get)[, ]+)"
        text = re.sub(rf"({before})(?:{sounds})\b", lambda m: m[1] + AGENTS[name][0], text, flags=re.I)
    return text


def for_agent(text):
    """The command without the agent it was meant for: "can you use Vera to check that" -> "check that" """
    return re.sub(rf"{_CALL}(?:{_NAMES})(?: agent)?[, ]+(?:(?:to|and) )?(?={_VERBS})", "", text, flags=re.I)


def about_agents(low):
    """The answer to "who are your agents?", "isn't Vera your sub agent?", "Scout", or '' """
    low = re.sub(r"^(?:(?:hey|hi|ok|okay|jarvis|so|and) )+", "", fix_agents(low)).lower()
    does = {name: what for name, (_, what, _) in AGENTS.items()}
    if re.fullmatch(r"(?:who|what|which|how many|name|list|introduce|tell me about)\b.*\b(?:sub ?)?agents?(?: (?:do )?(?:you|i) have| are there| (?:called|named|do))?|do you (?:have|know)(?: about)? (?:any |your |the )?(?:sub ?)?agents?", low):
        return "I have eight. " + " ".join(f"{AGENTS[n][0]} {what}." for n, what in does.items()) + " Say run my agents and they come out."
    if m := re.fullmatch(rf"({_NAMES})", low):
        return f"{AGENTS[m[1]][0]} is here, and {does[m[1]]}. What do you need?"
    if (m := re.search(rf"\b({_NAMES})\b", low)) and re.fullmatch(
            rf"(?:who(?: is|s)?|what (?:does|can|is|about)|whats|do you (?:know|have)|tell me about|is|isnt|isn t|is not|where is|wheres)(?: (?:your|the|agent))? (?:{_NAMES})(?: (?:do|agent|(?:not )?(?:an? |one of )?(?:your|my|the)? ?(?:sub ?)?agents?))?", low):
        yes = "Yes. " if re.match(r"is|do", low) else ""
        return f"{yes}{AGENTS[m[1]][0]} is one of my agents, and {does[m[1]]}."
    return ""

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
