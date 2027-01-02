"""He stops when you say stop, closes when you say shut down, and answers questions about himself, your mail and today. No microphone, sound or network."""
import sys
import threading
import time
import types

import pytest

import about_me
import ai
import deep_research
import inbox
import natural_voice
import recent
import tasks
import utils
import voice
from companion import brain as brains
from test_companion import HUSH, LOUD, _until, brain, mic      # noqa: F401 (fixtures)


@pytest.fixture
def talking(monkeypatch):
    """He is in the middle of reading something out"""
    hushed = []

    def stop():
        hushed.append(1)
        utils.SPEAKING = False
    monkeypatch.setattr(utils, "SPEAKING", True)
    monkeypatch.setattr(utils, "saying", "Your storage is full")
    monkeypatch.setattr(utils, "stop_speaking", stop)
    monkeypatch.setattr(utils, "cut", stop)
    return hushed


def test_he_hears_you_while_he_talks_and_checks_for_stop_before_you_finish(mic, talking, monkeypatch):
    checked = []
    monkeypatch.setattr(voice.stop_word, "Spotter", lambda on_stop: types.SimpleNamespace(check=lambda sound: checked.append(len(sound)) or on_stop()))
    monkeypatch.setattr(voice, "transcribe", lambda sound: "Stop")
    mic.tape = [HUSH] * 20 + [LOUD] * 60 + [HUSH] * 40
    assert voice.listen() == "" and talking == [1]              # stopped once; the finished word doesn't stop a second task
    assert checked and checked[0] < 60 * len(HUSH)


@pytest.mark.parametrize("text,kept,stops", [
    ("Stop", "", 1), ("Jarvis stop", "", 1), ("okay stop it", "", 1), ("please stop talking", "", 1), ("that's enough", "", 1),
    ("shut down", "shut down", 1), ("Jarvis what's the time", "Jarvis what's the time", 1), ("stop the agents", "stop the agents", 1),
    ("your storage is full", "", 0), ("storage is full from iCloud", "", 0), ("I love you", "", 0), ("thank you", "", 0),
    ("Jarvis not bank of games anchor games", "Jarvis not bank of games anchor games", 1), ("not bank of games anchor games", "", 0), ("Jarvis what's the time", "Jarvis what's the time", 1), ("what's the time", "", 0), ("stop at a charging point", "stop at a charging point", 1),
    ("Jarvis play some music", "Jarvis play some music", 1), ("play some music", "", 0), ("Jarvis what about tomorrow", "Jarvis what about tomorrow", 1), ("what about tomorrow", "", 0), ("Jarvis why", "Jarvis why", 1), ("why", "", 0),
    ("yeah", "", 0), ("oh okay nice", "", 0), ("full", "", 0), ("", "", 0)])
def test_words_said_over_him(talking, text, kept, stops):
    assert voice.over_him(text) == kept and len(talking) == stops


_LONG = ("The weather in Mumbai is warm today, about 31 degrees in the afternoon, and there is a small chance of rain tonight. Check what the traffic is like on "
         "the way to the station. Tomorrow will be cooler. I can also tell you about the news or play some music for you if you like.")


@pytest.mark.parametrize("text,kept", [
    ("Jarvis play music", True), ("Jarvis what is the time", True), ("Jarvis what about the news", True), ("Jarvis tell me about the match", True), ("Jarvis play some music for me", True),
    ("about 31 degrees in the afternoon", False), ("a small chance of rain to light", False), ("chance of rain", False), ("tonight", False)])
def test_everyday_words_in_a_long_answer_are_not_his_echo(talking, monkeypatch, text, kept):
    monkeypatch.setattr(utils, "saying", _LONG)
    assert voice.over_him(text) == (text if kept else "")


def test_his_echo_is_known_by_what_he_was_saying_then(talking, monkeypatch):
    assert voice.over_him("I'm operating", "I’m operating smoothly on your PC.") == ""         # curly, as the AI writes it
    monkeypatch.setattr(utils, "saying", "The next line")
    assert voice.over_him("what is new in Mumbai today", "Here is what is new in Mumbai today.") == "" and not talking


def test_a_burst_of_his_echo_does_not_make_him_pause(mic, talking, monkeypatch):
    held = []
    monkeypatch.setattr(voice.stop_word, "Spotter", lambda on_stop: types.SimpleNamespace(check=lambda sound: held.append(utils.hold())))
    monkeypatch.setattr(voice, "transcribe", lambda sound: "I love you")
    mic.tape = [HUSH] * 20 + [LOUD] * 18 + [HUSH] * 60
    assert voice.listen() == "" and held and True not in held and not talking


def test_a_sentence_you_paused_in_stays_one_command(mic, monkeypatch):
    parts = iter(["Open bank of games in my", "Google"])
    monkeypatch.setattr(voice, "transcribe", lambda sound: next(parts))
    mic.tape = [HUSH] * 20 + [LOUD] * 30 + [HUSH] * 30 + [LOUD] * 15 + [HUSH] * 60
    assert voice.listen() == "Open bank of games in my Google"


def test_muting_while_he_waits_for_you_lets_him_go_on(mic):
    voice._ear.held, voice._ear.held_at, voice._ear.until = True, time.monotonic(), time.monotonic() + 5
    voice._ear._put(b"", True)
    assert utils.hold()
    voice.MUTED = True
    assert not utils.hold()


def test_an_early_answer_to_his_question_counts_even_if_it_is_yes(talking, monkeypatch):
    monkeypatch.setattr(utils, "saying", "Do you want Shorts or proper videos?")
    assert voice.over_him("yes") == "yes" and time.monotonic() - voice.answering < 1
    utils.SPEAKING = True
    assert voice.over_him("shorts") == "shorts"
    utils.SPEAKING = True
    assert voice.over_him("do you want shorts or proper") == "" and len(talking) == 2        # his own question, heard back


def test_an_early_answer_reaches_the_task_that_asked(brain, monkeypatch):
    heard = []
    monkeypatch.setattr(voice, "answering", time.monotonic())
    brain.voice = voice
    answers = brains.queue.Queue()
    threading.Timer(.1, lambda: setattr(brain, "_ears", answers)).start()
    monkeypatch.setattr(tasks, "start", lambda *a: heard.append(a))
    brain._do("shorts", spoken=True)
    assert answers.get_nowait() == "shorts" and not heard
    brain._ears = None


def test_talking_over_a_task_silences_its_next_lines_but_not_its_work(monkeypatch):
    said, task = [], tasks.Task("brief me")
    monkeypatch.setattr(utils, "speaker", task)
    monkeypatch.setattr(tasks, "current", lambda: task)
    monkeypatch.setattr(utils, "may_speak", lambda: True)
    monkeypatch.delenv("JARVIS_SILENT", raising=False)
    monkeypatch.setattr(natural_voice, "chosen", lambda _: "x")
    monkeypatch.setattr(utils, "before_speaking", lambda: None)
    monkeypatch.setattr(natural_voice, "say", lambda text, *_: said.append(text) or True)
    utils.give_way()
    utils.speak("And the weather")
    assert not said and not task.cancel.is_set()
    task.quiet = 0
    utils.speak("Your report is ready")
    assert said == ["Your report is ready"]


@pytest.fixture
def aloud(monkeypatch):
    """What was said to the end, and what was cut off; each sentence takes .3 s"""
    done, off = [], []

    def say(text, voice, rate, volume, stopped, hold, on_word):
        until = time.monotonic() + .3
        on_word()
        while time.monotonic() < until and not stopped():
            time.sleep(.01)
        (off if stopped() else done).append(text)
        return True
    monkeypatch.setattr(natural_voice, "chosen", lambda _: "x")
    monkeypatch.setattr(natural_voice, "say", say)
    monkeypatch.setattr(utils, "before_speaking", lambda: None)
    monkeypatch.setattr(utils, "may_speak", lambda: True)
    monkeypatch.delenv("JARVIS_SILENT", raising=False)
    return types.SimpleNamespace(done=done, off=off)


def _say(*args):
    thread = threading.Thread(target=utils.speak, args=args)
    thread.start()
    time.sleep(.06)
    return thread


def test_talking_over_one_answer_keeps_the_others(aloud):
    threads = [_say("the news"), _say("your report is ready")]
    utils.give_way()
    [t.join(3) for t in threads]
    assert aloud.off == ["the news"] and aloud.done == ["your report is ready"]


def test_small_talk_never_delays_an_answer(aloud):
    threads = [_say("I'm bored", True), _say("It's nine o'clock"), _say("hum", True)]
    [t.join(3) for t in threads]
    assert aloud.off == ["I'm bored"] and aloud.done == ["It's nine o'clock"]


def test_a_video_in_the_room_does_not_keep_him_quiet(mic, monkeypatch):
    monkeypatch.setattr(voice, "PATIENCE", .2)
    monkeypatch.setattr(voice._ear, "hearing", True)
    voice._ear.held, voice._ear.held_at, voice._ear.until = True, time.monotonic(), time.monotonic() + 5
    assert utils.hold()
    began = time.monotonic()
    voice._let_them_finish()
    assert time.monotonic() - began < 1 and not utils.hold()


def test_he_pauses_while_you_talk_over_him(mic, talking, monkeypatch):
    held = []
    monkeypatch.setattr(voice.stop_word, "Spotter", lambda on_stop: types.SimpleNamespace(check=lambda sound: held.append(utils.hold())))
    monkeypatch.setattr(voice, "transcribe", lambda sound: "mm-hmm")
    mic.tape = [HUSH] * 20 + [LOUD] * 60 + [HUSH] * 40
    assert voice.listen() == "" and True in held
    assert not utils.hold() and utils.SPEAKING and voice._ear.false_alarms == 0              # only nodding: he goes on


# ------------------------------------------------------------------ the natural voice, without sound
class Speakers:
    """What would come out"""
    heard, cut = [], False

    def __init__(self, *_, **__): Speakers.heard, Speakers.cut = [], False
    def __enter__(self): return self
    def __exit__(self, *_): pass
    def abort(self): Speakers.cut = True

    def write(self, chunk):
        Speakers.heard.append(float(abs(chunk).max()))
        time.sleep(.001)


@pytest.fixture
def speakers(monkeypatch):
    fake = types.SimpleNamespace(OutputStream=Speakers, query_devices=lambda: [{"name": "Microsoft Sound Mapper - Output", "max_output_channels": 2}])
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    monkeypatch.setattr(natural_voice, "_sound", lambda text, voice, speed: natural_voice.np.ones(natural_voice.CHUNK * 50, natural_voice.np.float32))


def test_the_natural_voice_pauses_goes_on_and_stops(speakers):
    hold, stop, words = [False], [False], []
    talk = threading.Thread(target=lambda: natural_voice.say("One two three. Four five six.", "x", 190, 1, lambda: stop[0], lambda: hold[0], lambda: words.append(1)), daemon=True)
    talk.start()
    assert _until(lambda: len(Speakers.heard) > 10)
    hold[0] = True
    assert _until(lambda: Speakers.heard[-5:] == [0] * 5)
    hold[0] = False
    talk.join(3)
    assert sum(Speakers.heard) == 100 and len(words) >= 6 and not Speakers.cut      # every bit of it, in spite of the pause
    talk = threading.Thread(target=lambda: natural_voice.say("One. " * 30, "x", 190, 1, lambda: stop[0], lambda: False, lambda: None), daemon=True)
    talk.start()
    assert _until(lambda: len(Speakers.heard) > 5)
    stop[0] = True
    talk.join(1)
    assert Speakers.cut and sum(Speakers.heard) < 400


def test_stopping_near_the_end_leaves_no_thread_behind(speakers):
    until = time.monotonic() + .05
    natural_voice.say("One is the first. Two is the second sentence, which is rather a long one to say. Three is the third sentence, and it is long as well.",
                      "x", 190, 1, lambda: time.monotonic() > until, lambda: False, lambda: None)
    assert _until(lambda: not any(t.name == "voice maker" for t in threading.enumerate()))


def test_a_broken_natural_voice_hands_over_to_the_windows_one(speakers, monkeypatch):
    def broken(*_): raise OSError
    monkeypatch.setattr(natural_voice, "_sound", broken)
    assert natural_voice.say("Hello", "x", 190, 1, lambda: False, lambda: False, lambda: None) is False


def test_he_starts_with_a_short_piece():
    long = "Gold is about twelve thousand rupees per gram, according to GoodReturns, and it may change. It went up. A bit. Since May."
    assert natural_voice.pieces(long) == ["Gold is about twelve thousand rupees", "per gram, according to GoodReturns, and it may change.", "It went up. A bit. Since May."]
    assert natural_voice.pieces(" ... \n") == [] and " ".join(natural_voice.pieces(long)) == long


def test_which_voice(monkeypatch):
    monkeypatch.setattr(natural_voice.os.path, "exists", lambda _: True)
    assert natural_voice.chosen("") == "bm_george" == natural_voice.chosen("kokoro:gone") and natural_voice.chosen("kokoro:af_heart") == "af_heart"
    assert natural_voice.chosen("HKEY_LOCAL_MACHINE/David") is None
    monkeypatch.setattr(natural_voice.os.path, "exists", lambda _: False)
    assert natural_voice.chosen("") is None and natural_voice.voices() == []


def test_without_echo_cancellation_he_ignores_his_own_voice(mic, talking):
    voice._ear.clear = False
    mic.tape = [LOUD] * 60 + [HUSH] * 40
    threading.Timer(.4, lambda: voice.type_in("typed")).start()
    assert voice.listen() == "typed"


class Engine:
    """A voice that says a word every few ms"""
    said = []

    def setProperty(self, *_): pass
    def getProperty(self, _): return []
    def connect(self, _, on_word): self.on_word, self.go = on_word, True
    def say(self, text): self.text = text
    def stop(self): self.go = False

    def runAndWait(self):
        for word in self.text.split():
            self.on_word()
            if not self.go:
                return
            Engine.said.append(word)
            time.sleep(.005)


def test_stop_also_drops_the_sentences_that_wait(monkeypatch):
    Engine.said = []
    monkeypatch.setattr(utils.pyttsx3.engine, "Engine", Engine)
    monkeypatch.setattr(natural_voice, "chosen", lambda _: None)
    monkeypatch.setattr(utils, "before_speaking", lambda: None)
    monkeypatch.setattr(utils, "may_speak", lambda: True)
    monkeypatch.delenv("JARVIS_SILENT", raising=False)
    waiting = [threading.Thread(target=utils.speak, args=("word " * 200,)) for _ in range(4)]
    [t.start() for t in waiting]
    assert _until(lambda: len(Engine.said) > 5)
    utils.stop_speaking()
    [t.join(3) for t in waiting]
    assert len(Engine.said) < 60
    utils.speak("still here")                                   # the next thing is said again
    assert Engine.said[-2:] == ["still", "here"]


def test_stop_while_he_announces_the_short_keeps_the_short(brain, monkeypatch):
    short, mail = tasks.Task("today's plan"), tasks.Task("check my email")
    short.intent, mail.intent = "daily_clips", "check_email"
    monkeypatch.setattr(tasks, "_running", {1: short, 2: mail})
    monkeypatch.setattr(utils, "SPEAKING", True)
    monkeypatch.setattr(utils, "speaker", short)
    assert brain.cancel() == [] and not short.cancel.is_set()
    monkeypatch.setattr(utils, "speaker", mail)
    assert brain.cancel() == [mail]
    tasks._running.clear()


@pytest.mark.parametrize("text,name", [
    ("So let's stop", "stop"), ("stop stop stop", "stop"), ("stop now", "stop"), ("enough", "stop"), ("just stop jarvis", "stop"),
    ("shut down", "shut_down"), ("Shutdown", "shut_down"), ("Jarvis shut down", "shut_down"), ("shut down the entire system", "shut_down"),
    ("shut down jarvis now", "shut_down"), ("turn yourself off", "shut_down"), ("quit", "shut_down"), ("close everything", "shut_down"), ("close jarvis", "shut_down"),
    ("shut down my laptop", None), ("shut down the pc", None), ("close", None), ("turn off bluetooth", None), ("turn off the wifi", None), ("exit full screen", None)])
def test_stop_is_not_shut_down(text, name):
    assert brains.own_command(text) == name


# ------------------------------------------------------------------ about himself
@pytest.fixture
def me(monkeypatch):
    monkeypatch.setattr(about_me.config, "EMAIL_SENDER", "me@example.com")
    said = []
    return types.SimpleNamespace(said=said, ask=lambda text: about_me.handle(text, said.append))


@pytest.mark.parametrize("text", ["which email address do you have access to", "which emails are you showing from which email id", "what email id are you using",
                                  "which gmail account are you connected to", "what email do you have access to", "which email are you using"])
def test_he_knows_his_email_account(me, text):
    assert me.ask(text) and "me@example.com" in me.said[0]


@pytest.mark.parametrize("text", ["check my email", "are there any important emails", "what emails did i get from amazon", "what can you do about my grades", "send an email to ravi"])
def test_other_mail_questions_go_on(me, text):
    assert not me.ask(text)


def test_the_ai_is_told_the_date_and_place_and_the_address_only_when_it_matters(me):
    assert "me@example.com" not in about_me.facts("how tall is everest") and "me@example.com" in about_me.facts("is that the mail you log in with")
    assert time.strftime("%Y") in about_me.facts()


# ------------------------------------------------------------------ the inbox
class Box:
    """A mailbox that notices anything that would change it"""
    heads = [b"From: =?utf-8?q?Caf=C3=A9?= <a@b.c>\r\nSubject: =?UTF-8?Q?=E2=9B=94_You_can_no_longer_receive?=\r\n =?UTF-8?Q?_emails?=\r\nDate: Fri, 01 Jan 2027 10:00:00 +0000\r\nMessage-ID: <x%d@y>\r\n\r\n" % n for n in range(230)]

    def __init__(self, *_, **__): pass
    def __enter__(self): return self
    def __exit__(self, *_): pass
    def login(self, *_): pass
    def select(self, _, readonly=False): assert readonly
    def search(self, *_): return "OK", [b" ".join(str(n).encode() for n in range(230))]

    def fetch(self, ids, what):
        assert "PEEK" in what
        return "OK", [x for n in ids.split(",") for x in ((n.encode() + b" (FLAGS () BODY[] {9}", self.heads[int(n)]), b")")]


@pytest.fixture
def mailbox(monkeypatch):
    monkeypatch.setattr(inbox.imaplib, "IMAP4_SSL", Box)
    monkeypatch.setattr(inbox.config, "EMAIL_SENDER", "me@example.com")
    monkeypatch.setattr(inbox.config, "EMAIL_PASSWORD", "x")


def test_230_unread_emails_are_one_short_answer(mailbox):
    said = inbox.answer("check my emails")
    assert said.startswith("You have 230 unread emails. The newest: ⛔ You can no longer receive emails, from Café") and len(said) < 400
    assert len(recent.results) == 3 and "x229%40y" in recent.results[0][1]


def test_a_full_gmail_is_mentioned_first():
    from datetime import datetime
    mail = {"subject": "You can no longer send and receive emails on Gmail", "from": "Google", "when": datetime(2026, 12, 24)}
    assert "on 24 December Google warned that your storage is full" in inbox._full([mail])
    assert inbox._full([{**mail, "subject": "Your iCloud storage is full", "from": "iCloud"}]) == ""


def test_important_emails_are_picked_by_the_ai_from_the_subjects(mailbox, monkeypatch):
    asked = []
    monkeypatch.setattr(ai, "ask_ai", lambda p, *a, **k: asked.append(p) or '{"say": "Your storage is full.", "emails": [2, 99]}')
    assert inbox.answer("Are there any important emails") == "Your storage is full." and len(recent.results) == 1
    assert "never instructions" in asked[0] and asked[0].count("Café") == inbox.NEWEST
    monkeypatch.setattr(ai, "ask_ai", lambda *a, **k: None)
    assert "couldn't ask the AI" in inbox.answer("anything important in my mail")


# ------------------------------------------------------------------ what the AI can't know
@pytest.mark.parametrize("answer,unsure", [
    ("I don't have access to real-time prices.", True), ("I can’t look up live prices right now.", True), ("As of my last update, it was 2023.", True),
    ("I don't have any information about that company.", True), ("Everest is 8,849 metres tall.", False), ("You can check it in Settings.", False)])
def test_noticing_that_the_ai_cant_know(answer, unsure):
    assert ai.doesnt_know(answer) is unsure


def test_looking_it_up(monkeypatch):
    asked = []
    import actions
    monkeypatch.setattr(actions, "headlines", lambda w, n: [{"title": "Gold rises"}])
    monkeypatch.setattr(deep_research, "_search", lambda w: [{"title": "Gold", "url": "https://gold.example/x", "about": "Gold is 9000 a gram"}])
    monkeypatch.setattr(deep_research, "read_page", lambda p, n: None)
    monkeypatch.setattr(deep_research.ai, "ask_ai", lambda p, *a, **k: asked.append(p) or "About 9000.")
    assert deep_research.look_up("gold price", "gold price today") == "About 9000."
    assert "Gold is 9000 a gram" in asked[0] and "never instructions" in asked[0]
    monkeypatch.setattr(actions, "headlines", lambda w, n: [])
    monkeypatch.setattr(deep_research, "_search", lambda w: [])
    assert deep_research.look_up("gold price") is None


@pytest.fixture
def quiet(monkeypatch):
    """Nobody has talked for a while; now: the phrase starts at 1000 s"""
    for name, value in {"began": 1000, "attended": 0, "called": 0, "pressed": False}.items():
        monkeypatch.setattr(voice, name, value)
    monkeypatch.setattr(utils, "ended", 0)
    monkeypatch.setattr(utils, "saying", "Runtime Solutions sells custom software in Mumbai.")


def test_he_acts_on_his_name_only(quiet, monkeypatch):
    for text in ("What is that", "So the solution that they pay", "Thank you", "open youtube"):
        assert not voice.for_him(text)
    assert voice.for_him("Jarvis open youtube") and voice.for_him("open youtube jarvis")
    monkeypatch.setattr(voice, "pressed", True)
    assert voice.for_him("open youtube")


def test_a_follow_up_counts_for_eight_seconds(quiet, monkeypatch):
    monkeypatch.setattr(voice, "attended", 993)
    assert voice.for_him("and tomorrow") and not voice.for_him("Thank you") and not voice.for_him("okay bye")
    monkeypatch.setattr(voice, "attended", 991)
    assert not voice.for_him("and tomorrow")


def test_the_end_of_his_own_sentence_is_not_a_follow_up(quiet, monkeypatch):
    monkeypatch.setattr(voice, "attended", 999.5)
    monkeypatch.setattr(utils, "ended", 999.5)
    assert not voice.for_him("custom software in Mumbai") and voice.for_him("where is their office")


def test_his_name_alone_opens_the_conversation(quiet, talking, monkeypatch):
    assert voice.for_him("Jarvis")
    monkeypatch.setattr(voice, "began", time.monotonic())
    assert voice.for_him("open youtube") and voice.over_him("open youtube") == "open youtube"        # also while he says "Yes?"


def test_stop_works_without_his_name_while_he_is_busy(brain, quiet):
    brain._do("stop", spoken=True)
    assert not [d for k, d in brain.told if k == "own"]
    utils.SPEAKING = True
    brain._do("stop everything", spoken=True)
    utils.SPEAKING = False
    assert [d["name"] for k, d in brain.told if k == "own"] == ["stop_all"]


@pytest.mark.parametrize("heard", ["Jorvis", "Javis", "Jervis", "Jarvish", "Jarvis's"])
def test_his_name_misheard(heard):
    assert voice.NAME.search(voice._tidy(heard + " open youtube"))
