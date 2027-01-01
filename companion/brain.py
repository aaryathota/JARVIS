"""
Runs the existing JARVIS (main.py) on its own thread, for the robot.

Voice and typed text go through the same main.process_audio(); nothing is re-implemented here. This file only decides
when the microphone is open, turns terminal input() questions into questions in the panel, and reports what happens
through tell(kind, data).
"""

import builtins
import os
import re
import threading
import traceback

import jarvis_events
from companion import mood

_POLITE = r"(?:(?:hey |ok |okay )?jarvis[, ]+)?(?:please )?"
_OWN = [                                                     # commands about the robot himself
    (r"(?:stop|cancel|stop (?:talking|it|that)|cancel (?:it|that)|be quiet|shut up|never ?mind)", "stop"),
    (r"(?:go to sleep|take a nap|go to bed|sleep now|rest now)", "sleep"),
    (r"wake up", "wake"),
    (r"(?:do not disturb|be silent|quiet mode)(?: on)?|don'?t disturb me", "quiet"),
    (r"(?:do not disturb|quiet mode) off|you can talk(?: again)?", "unquiet"),
    (r"(?:open|show)(?: me)? (?:the |your )?control (?:cent(?:er|re)|panel)|open jarvis", "centre"),
    (r"(?:open|show)(?: me)? your settings", "settings"),
    (r"(?:open|show)(?: me)? your memory(?: page)?", "memory"),
    (r"(?:jump|wave|spin|stretch|giggle|nod)(?: for me)?|say hi|do a (?:jump|spin|trick)", "trick"),
]


class Brain:
    def __init__(self, tell):
        self.tell = tell
        self.main = self.voice = None
        self.asleep = False
        self.mode = "always"
        self.talk = threading.Event()               # the push-to-talk key was pressed
        self.busy = self.asking = False
        self._heard = None
        self._reset()
        jarvis_events.on(self._event)

    def _reset(self):
        self.intent, self.replies, self.details = "", [], []
        self.ignored = self.shown = False

    # ------------------------------------------------------------ what JARVIS reports
    def _event(self, kind, data):
        mine = threading.current_thread() is getattr(self, "thread", None)
        if kind == "heard":
            self._heard = data["text"]
        elif kind == "intent" and mine:
            self.intent = data["name"]
            self.ignored = data["name"] == "ignore"
            if not self.ignored:
                self._show_user()
                self.tell("intent", {"name": data["name"]})
            return
        elif kind == "say":
            if threading.current_thread().name == "persona":
                return
            if mine:
                self._show_user()
                self.replies.append(data["text"])
            self._log("jarvis", data["text"])
            self.tell("say", {"text": data["text"], "asked": mine and self.busy})
            return
        elif kind == "log":
            if mine and self.busy and data["line"].strip():
                self.details = (self.details + [data["line"]])[-60:]
            return
        self.tell(kind, data)

    def _show_user(self):
        """Spoken words appear in the chat once it is clear they were meant for JARVIS"""
        if self.busy and not self.shown:
            self.shown = True
            text = f"Read {os.path.basename(self.text[6:])}" if self.text.startswith("\0file:") else self.text
            self._log("user", text)
            self.tell("user", {"text": text})

    @staticmethod
    def _log(role, text):
        try:
            import long_memory
            long_memory.log_chat(role, text)
        except Exception as e:
            print(f"[MEMORY] Chat not saved: {type(e).__name__}")

    # ------------------------------------------------------------ the loop
    def start(self, run_plan=True):
        self.thread = threading.Thread(target=self._run, args=(run_plan,), name="brain", daemon=True)
        self.thread.start()

    def _run(self, run_plan):
        try:
            import main
            import voice
        except Exception as e:
            traceback.print_exc()
            self.tell("broken", {"text": f"JARVIS couldn't start: {type(e).__name__}: {e}"})
            return
        self.main, self.voice = main, voice
        voice.should_stop = lambda forced: self.asleep or (self.talk.is_set() and not forced)
        main.on_shutdown = lambda: self.tell("quit", {})
        builtins.input = self.ask
        main.start_services(run_plan)
        self.tell("ready", {})
        while main.RUNNING:
            self._heard = None
            text = self._next()
            if text and text.strip():
                self._do(text, spoken=text == self._heard)

    def _next(self):
        if self.talk.is_set() and not self.asleep:
            self.talk.clear()
            self.tell("talk", {"on": True})
            try:
                return self.voice.listen(push_to_talk=True)
            finally:
                self.tell("talk", {"on": False})
        if self.asleep or self.mode == "push" or self.voice.MUTED:
            try:
                return self.voice.typed.get(timeout=0.15)
            except Exception:
                return ""
        return self.voice.listen()

    def _do(self, text, spoken):
        import control
        self._reset()
        self.text, self.busy = text, True
        if not spoken:
            self._show_user()
        own = next((name for pattern, name in _OWN if re.fullmatch(_POLITE + f"(?:{pattern})", text.lower().strip(" .!?"))), None)
        if own:
            self._show_user()
            self.busy = False
            self.tell("own", {"name": own, "text": text.lower()})
            return
        self.tell("command", {"text": text})
        crashed = False
        control.clear_cancel()
        try:
            if text.startswith("\0file:"):
                import skills
                skills.read_file(text[6:], self.main.speak)
            else:
                self.main.process_audio(text)
        except control.Cancelled:
            control.cancel_event.set()
            self.tell("line", {"text": "Okay, cancelled."})
        except Exception:
            traceback.print_exc()
            crashed = True
        self.busy = False
        result = mood.outcome(self.intent, self.replies, crashed, control.is_cancelled())
        self.tell("done", {"result": result, "ignored": self.ignored, "replied": bool(self.replies), "crashed": crashed})
        if self.replies and not self.ignored and self.intent in ("chat", "", "unknown", "suggestions", "decision"):
            threading.Thread(target=self._learn, args=(text,), name="learn", daemon=True).start()

    def _learn(self, text):
        try:
            import long_memory
            for fact in long_memory.learn(text):
                self.tell("learned", {"text": fact})
        except Exception as e:
            print(f"[MEMORY] Learning skipped: {type(e).__name__}")

    # ------------------------------------------------------------ from the robot's windows
    def send(self, text):
        """A typed command, or the answer to a question JARVIS is asking"""
        if re.fullmatch(_POLITE + f"(?:{_OWN[0][0]})", text.lower().strip(" .!?")) and (self.busy or self.asking):
            self.cancel()                            # don't wait in line behind the thing it should stop
        elif self.voice:
            self.voice.type_in(text)

    def press_to_talk(self):
        import utils
        utils.stop_speaking()
        self.talk.set()

    def release_to_talk(self):
        if self.voice:
            self.voice.finish_phrase()

    def cancel(self):
        import control
        import utils
        control.request_cancel()
        utils.stop_speaking()
        if self.asking:
            self.voice.typed.put(None)

    def ask(self, prompt=""):
        """Replaces input(): the question appears in the panel, with what was printed before it. Only typed answers
        count, so something overheard can never confirm sending an email. Cancel, or no answer, stops the command."""
        import control
        typed, held = self.voice.typed, []
        while not typed.empty():                     # commands typed earlier aren't the answer
            held.append(typed.get())
        details, self.details = [d for d in self.details if not re.match(r"\s*(?:\[[A-Z]|[=\-─]{5})", d)], []
        question = re.sub(r"^[^\w]+", "", str(prompt)).strip().rstrip(":").strip() or "What should I use?"
        self.asking = True
        self.tell("question", {"text": question, "details": "\n".join(list(dict.fromkeys(details))[-24:])})
        try:
            answer = typed.get(timeout=240)
        except Exception:
            answer = None
            self.tell("line", {"text": "I didn't get an answer, so I left it."})
        finally:
            self.asking = False
            self.tell("answered", {})
            for text in held:
                typed.put(text)
        if answer is None:
            raise control.Cancelled
        return answer
