"""
Runs the existing JARVIS (main.py) for the robot.

The brain thread only listens. Each command goes to main.process_audio() on a thread of its own (see tasks.py), so he keeps
hearing you while he works. This file decides when the microphone is open, hands questions (input() and listen() inside a
command) to you and the answer back to the command that asked, and reports what happens through tell(kind, data).
"""

import builtins
import os
import queue
import re
import threading
import time
import traceback

import jarvis_events
import tasks
from companion import games
from companion import mood

_POLITE = r"(?:(?:hey|hi|hello|yo|ok|okay|no|so|and|now)[, ]+)*(?:jarvis[, ]+)?(?:(?:can|could|will) you )?(?:please )?"
_CREW = r"(?:(?:all )?(?:of )?(?:my|the|your|these|those) )?(?:sub[- ]?)?(?:agents?|crew)"
_SHORT = r"(?:(?:the|my|today'?s|making the|making my|that|this|plan|youtube) )*(?:shorts?|videos?|uploads?|uploading|clips?|plan)"
_NAMES = "|".join(tasks.AGENTS)
_WHO = rf"(?:{_CREW}|(?:{_NAMES})(?:(?:,? and|,|&) (?:{_NAMES}))*|you(?: guys| all| two)?|them|everyone|everybody|(?:the )?(?:ro)?bots)"
_LET = rf"(?:(?:let'?s|let us|i want(?: to)?|(?:let|make|tell|ask|have|get|i want) {_WHO}(?: to)?|{_WHO})(?: all)?(?: (?:go|do|have))?)"
_OWN = [                                                     # commands about the robot himself
    (r"(?:just )?(?:stop|cancel)(?: stop)*(?: now)?(?: jarvis)?|stop(?: [a-z]+){0,3} stop|(?:stop (?:talking|speaking|reading|it|that)|cancel (?:it|that)|be quiet|shut up|never ?mind|let'?s stop|(?:that'?s )?enough)(?: now)?(?: jarvis)?", "stop"),
    (r"(?:shut ?down|power off|switch off|turn off|quit|exit|close)(?: (?:jarvis|yourself|everything|now|(?:the )?(?:(?:entire|whole|full) )?system))+|shut ?down|quit|exit|(?:shut|turn|switch) (?:yourself|jarvis|everything|the system) (?:down|off)|good ?bye(?: jarvis)?", "shut_down"),
    (r"(?:stop|cancel) (?:everything|all(?: (?:the )?tasks)?)", "stop_all"),
    (rf"(?:stop|cancel) {_SHORT}", "stop_short"),
    (rf"(?:stop|cancel|dismiss|recall|hide|close|put away|send(?: away| home| back)?|tell|get rid of) {_CREW}(?: to)?(?: (?:go|come))?(?: home| back| away)?(?: now)?"
     rf"|{_CREW}[, ]+(?:stop|(?:go|come)(?: back)? home|go away|go back|you can go)(?: now)?|(?:send|tell) them(?: to)?(?: go)? (?:home|back|away)", "agents_home"),
    (rf"(?:stop|cancel) (?:the )?(?:{_NAMES})(?: agent)?", "stop_agent"),
    (r"(?:(?:you (?:can|should|may)|(?:it'?s )?time to|i want you to|let'?s) )?(?:(?:go|get)(?: back)?(?: to)? (?:sleep|bed)|(?:take|have) a (?:nap|rest|break)|sleep|nap|rest|get some (?:sleep|rest))(?: for (?:now|a (?:bit|while)))?", "sleep"),
    (r"wake up", "wake"),
    (r"(?:do not disturb|be silent|quiet mode)(?: on)?|don'?t disturb me", "quiet"),
    (r"(?:do not disturb|quiet mode) off|you can talk(?: again)?", "unquiet"),
    (r"(?:open|show)(?: me)? (?:the |your )?control (?:cent(?:er|re)|panel)|open jarvis", "centre"),
    (r"(?:open|show)(?: me)? your settings", "settings"),
    (r"(?:open|show)(?: me)? your memory(?: page)?", "memory"),
    (r"(?:jump|wave|spin|stretch|giggle|nod)(?: for me)?|say hi|do a (?:jump|spin|trick)", "trick"),
    (rf"(?:run|start|call|summon|spawn|show|wake(?: up)?|bring(?: out)?|launch|deploy|activate|get)(?: me)? {_CREW}(?: out| up| here)?"
     r"|agents assemble", "agents"),
    (rf"(?:what (?:are|is) (?:you|{_CREW}) (?:doing|working on|up to)|what'?s running)(?: (?:right )?now)?", "status"),
    (r"(?:speak|talk)(?: out)?(?: loud| aloud)?(?: (?:to|with) me)?(?: again)?|say (?:it|something)(?: out)? (?:loud|aloud)|why (?:are|aren'?t) you (?:not )?(?:talking|speaking|so quiet|quiet|silent)(?: to me)?|unmute yourself", "aloud"),
    (r"(?:are you (?:feeling )?(?:playful|bored|happy|sad|lonely|tired|okay|ok|angry)|how (?:are|do) you feel(?:ing)?|what'?s your mood)(?: (?:today|right now|now))?", "feeling"),
    (r"(?:ok(?:ay)? )?stop (?:guys|everyone|everybody|agents|it guys)(?: (?:back to work|now))*|(?:ok(?:ay)? )?(?:everyone |guys )?back to work(?: guys)?|(?:stop|end) (?:the |this |that |your )?(?:game|games|fight|fighting|race|racing|dancing|party)|break it up|game over|no (?:more )?fighting", "game_over"),
    (rf"(?:{_LET},? )?(?:{games.PLAY})", "play"),
    (r"(?:stop|quit) (?:being|acting) (?:so )?(?:silly|silny|stupid|childish|annoying|like a (?:kid|child))|(?:stop|quit) (?:playing|messing|goofing) around|be serious|behave(?: yourself)?|grow up|stop (?:distracting|bothering|annoying) me", "serious"),
    (r"(?:(?:be|act|get|go) (?:silly|silny|stupid|crazy)|(?:be|act|behave) like a (?:kid|child)|distract me|annoy me|play around|mess around|goof around)(?: again)?", "silly"),
    (r"come (?:here|to me|over here)", "come"),
    (r"(?:go|walk|roam|run|wander) around(?: (?:my|the) (?:screen|laptop|desktop))?|explore", "roam"),
    (r"go (?:home|to your (?:corner|place|spot))", "home"),
]


def fix_name(text):
    """What speech recognition makes of his name: "Javis", "Jervis", "Javistock" (Jarvis, stop)"""
    text = re.sub(r"^\W*j[ae]+r?v[iae]s?[ -]?(?:stock|stuck|stop)\W*$", "Jarvis stop", text, flags=re.I)
    return re.sub(r"\b(?:jav[iae]s|jerv[iae]s|jarv[ae]s)\b", "Jarvis", text, flags=re.I)


def own_command(text):
    """The name of the command about the robot himself, or None"""
    text = fix_name(text).lower().strip(" .!?")
    return next((name for pattern, name in _OWN if re.fullmatch(_POLITE + f"(?:{pattern})(?: (?:please|now|jarvis|buddy|bro))*", text)), None)


_YES = re.compile(r"(?:(?:yes|yeah|yep|yup|ya|sure|ok|okay|correct|right|exactly|absolutely|go ahead|do it|confirm|send(?: it| that| this)?|(?:that'?s|this is|it'?s|thats|its)(?: the)? (?:it|one|right|correct)|(?:this|that) one|please|jarvis|now|the one)\b ?)+", re.I)


def yes_or_no(text):
    """What you said to a yes/no question: "yes", "no" with what follows it, or "" for anything else, such as the TV"""
    text = re.sub(r"^(?:(?:hey |ok )?jarvis|um+|uh+|well)\b ?", "", re.sub(r"[^\w' ]", "", text).strip(), flags=re.I)
    if _YES.fullmatch(text) and not re.fullmatch(r"(?:please|jarvis|now|the one)(?: .*)?", text, re.I):
        return "yes"
    m = re.match(r"(?:no|nope|nah|not (?:that|this)(?: one)?|wrong(?: one)?|next(?: one)?|(?:the |an)other(?: one)?)\b ?", text, re.I)
    return f"no {text[m.end():]}".strip() if m else ""


class _YesNo:
    """Ears for a yes/no question: only a clear answer, in your own voice, gets through"""

    def __init__(self, answers, voice, tell):
        self.answers, self.voice, self.tell = answers, voice, tell

    def put(self, text):
        said = yes_or_no(text)
        if said == "yes" and self.voice.by_you is False and not self.voice.pressed:
            self.tell("line", {"text": "That didn't sound like you. Say yes again, or press Yes."})
        elif said:
            self.answers.put(said)
        else:
            self.tell("line", {"text": "Say yes or no, or press the button."})


class Brain:
    def __init__(self, tell):
        self.tell = tell
        self.main = self.voice = None
        self.asleep = False
        self.mode = "always"
        self._asker = None
        self.talk = threading.Event()               # the push-to-talk key was pressed
        self._floor = threading.Lock()              # one question at a time
        self._answers = None                        # where a typed answer goes while a question is in the panel
        self.playing = lambda: False                # are the agents in a game?
        self._ears = None                           # where the next phrase goes while a command asked something aloud
        self._heard = None
        jarvis_events.on(self._event)

    @property
    def asking(self):
        return self._answers is not None

    @property
    def busy(self):
        return any(not t.answered for t in tasks.running())

    # ------------------------------------------------------------ what JARVIS reports
    def _event(self, kind, data):
        task = tasks.current()
        if kind == "heard":
            self._heard = data["text"]
        elif kind == "intent" and task:
            task.intent, task.ignored = data["name"], data["name"] == "ignore"
            if not task.ignored:
                self._show_user(task)
                self.tell("intent", {"name": data["name"]})
                tasks.changed()
            return
        elif kind == "say":
            if threading.current_thread().name == "persona":
                return
            asked = bool(task) and not task.answered         # False: a reminder, an alert, or a job ending by itself
            if asked:
                self._show_user(task)
                task.replies.append(data["text"])
            self._log("jarvis", data["text"])
            self.tell("say", {"text": data["text"], "asked": asked})
            return
        elif kind == "hush":
            self.cancel()
            return
        elif kind == "log":
            if task and data["line"].strip():
                task.details = (task.details + [data["line"]])[-60:]
            return
        self.tell(kind, data)

    def _show_user(self, task):
        """Spoken words appear in the chat once it is clear they were meant for JARVIS"""
        if not task.shown:
            task.shown = True
            self._log("user", task.text)
            self.tell("user", {"text": task.text})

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
        voice.other_listener = lambda: self._listen_for_task if tasks.current() else None
        main.on_shutdown = lambda: self.tell("quit", {})
        builtins.input = self.ask
        main.start_services(run_plan)
        self.tell("ready", {})
        while main.RUNNING:
            self._heard = None
            try:
                text = self._next()
            except Exception as e:                   # the listening loop must survive anything
                print(f"[MIC] {type(e).__name__}: {e}")
                time.sleep(.5)
                continue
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
        if self.asleep or self.voice.MUTED or (self.mode == "push" and not self._ears):
            try:
                return self.voice.typed.get(timeout=0.1)
            except queue.Empty:
                return ""
        return self.voice.listen()

    def _do(self, text, spoken):
        """Start a command. Returns at once; the task works on its own thread."""
        import control
        control.clear_cancel()
        text = tasks.fix_agents(fix_name(text)) if spoken else text
        own = own_command(text)
        followup = False
        if spoken and not self._ears and time.monotonic() - getattr(self.voice, "answering", -9) >= 1 and not (own in ("stop", "stop_all", "stop_agent", "stop_short", "agents_home", "game_over") and (self.busy or self._speaking() or self.playing())):
            if not self.voice.for_him(text):
                print(f"[IGNORED] Said without his name: {text}")
                if self.voice.clear_order(text):
                    self.tell("line", {"text": "If that was for me, start with Jarvis."})
                return
            if self.voice.not_for_others(text):
                print("[IGNORED] Somebody else's voice asked for something private")
                self.tell("line", {"text": "That didn't sound like you, so I left it. Use the talk key, or type it."})
                return
            followup = not (self.voice.pressed or self.voice.named(text))
        if own:
            self._log("user", text)
            self.tell("user", {"text": text})
            self.tell("own", {"name": own, "text": text.lower()})
            return
        if spoken and time.monotonic() - getattr(self.voice, "answering", -9) < 1:      # said before he had finished asking: the task is about to listen
            until = time.monotonic() + .6
            while not self._ears and time.monotonic() < until:
                time.sleep(.01)
        ears = self._ears
        if ears:                                     # a command asked you something aloud: this is the answer
            ears.put(text)
            return
        if any(t.text.lower() == text.lower() for t in tasks.running() if not t.answered):
            self.tell("line", {"text": "Already on that one."})
            return
        file = text[6:] if text.startswith("\0file:") else ""
        tasks.start(f"Read {os.path.basename(file)}" if file else text, lambda: self._work(text, file, spoken, followup),
                    "reading" if file else "")

    @staticmethod
    def _speaking():
        import utils
        return utils.SPEAKING

    def _work(self, text, file, spoken, followup=False):
        import control
        task, crashed = tasks.current(), False
        task.followup = followup
        if not spoken:
            self._show_user(task)
        try:
            if file:
                import skills
                skills.read_file(file, self.main.speak)
            else:
                self.main.process_audio(text)
        except control.Cancelled:
            task.cancel.set()
            self.tell("line", {"text": "Okay, cancelled."})
        except Exception:
            traceback.print_exc()
            crashed = True
        task.answered = True
        if self.voice and not task.ignored:
            self.voice.attend()
        result = mood.outcome(task.intent, task.replies, crashed, task.cancel.is_set())
        self.tell("done", {"result": result, "ignored": task.ignored, "crashed": crashed, "agent": task.agent})
        if task.replies and not task.ignored and not file and not followup and task.intent in ("chat", "", "unknown", "suggestions", "decision"):
            self._learn(text)

    def _learn(self, text):
        try:
            import long_memory
            for fact in long_memory.learn(text, tasks.current().fact if tasks.current() else None):
                self.tell("learned", {"text": fact})
        except Exception as e:
            print(f"[MEMORY] Learning skipped: {type(e).__name__}")

    # ------------------------------------------------------------ from the robot's windows
    def send(self, text):
        """A typed command, or the answer to a question JARVIS is asking"""
        if own_command(text) == "stop" and (self.busy or self.asking):
            self.cancel()
        elif self.asking:
            self._answers.put(text)
        elif self.voice:
            self.voice.type_in(text)

    def press_to_talk(self):
        import utils
        utils.stop_speaking()
        self.talk.set()

    def release_to_talk(self):
        if self.voice:
            self.voice.finish_phrase()

    def cancel(self, which=""):
        """Stop a task: "all", an agent's name, a task number, or (nothing said) the one talking, else the newest"""
        import control
        import utils
        running, talking = tasks.running(), utils.speaker if utils.SPEAKING else None
        was_talking = utils.SPEAKING
        utils.stop_speaking()
        control.request_cancel() if not running else None
        if which == "all":
            stop = running
        elif which == "others":                      # the agents' work, but not a Short that is half made
            stop = [t for t in running if t.agent != "clipper"]
        elif which:
            stop = [t for t in running if which in (t.agent, t.id)]
        elif self.asking or self._ears:
            stop = [t for t in running if t is self._asker]
        elif was_talking:                            # he was only telling you something: be quiet, keep working
            stop = [talking] if talking in running and not talking.answered and talking.agent != "clipper" else []
        else:
            stop = running[-1:]
        for task in stop:
            tasks.cancel(task)
        return stop

    def _wait(self, answers, seconds, more=lambda: False):
        """The answer, or None after that many quiet seconds. Cancelling the command ends the wait at once."""
        import control
        until = time.monotonic() + seconds
        while time.monotonic() < until or more():
            try:
                return answers.get(timeout=0.05)
            except queue.Empty:
                if control.is_cancelled():
                    raise control.Cancelled from None
        return None

    def _take_floor(self):
        import control
        while not self._floor.acquire(timeout=0.1):
            if control.is_cancelled():
                raise control.Cancelled
        self._asker = tasks.current()

    def _listen_for_task(self):
        """listen() inside a command: the next phrase you say, or type, is its answer"""
        self._take_floor()
        try:
            self._ears = queue.Queue()
            return self._wait(self._ears, 7, self.voice.hearing) or ""
        finally:
            self._ears = None
            self._floor.release()

    def ask(self, prompt=""):
        """Replaces input(): the question appears in the panel, with what was printed before it. A yes/no question is also asked
        aloud, and a clear spoken yes or no counts; anything else has to be typed. Cancel, or no answer, stops the command."""
        import control
        self._take_floor()
        task = self._asker
        details = [d for d in (task.details if task else []) if not re.match(r"\s*(?:\[[A-Z]|[=\-─]{5})", d)]
        if task:
            task.details = []
        question = re.sub(r"^[^\w]+", "", str(prompt)).strip().rstrip(":").strip() or "What should I use?"
        self._answers = queue.Queue()
        self.tell("question", {"text": question, "details": "\n".join(list(dict.fromkeys(details))[-24:])})
        try:
            aloud = re.sub(r"\s*\(?yes/no\)?", "", question)
            if aloud != question and self.voice:
                self._ears = _YesNo(self._answers, self.voice, self.tell)
                self.main.speak(aloud)
            answer = self._wait(self._answers, 240)
        finally:
            self._answers = self._ears = None
            self._floor.release()
            self.tell("answered", {})
        if answer is None:
            self.tell("line", {"text": "I didn't get an answer, so I left it."})
            raise control.Cancelled
        return answer
