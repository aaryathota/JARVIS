"""The robot's logic, without a window, a microphone or the internet"""
import os
import queue
import threading
import time

import pytest

import control
import db
import file_reader
import job_status
import long_memory
import screen_reader
import skills
import utils
import voice
from companion import brain as brains
from companion import settings
from companion.hotkeys import parse
from companion.mood import SLEEPY_AFTER, Mood, outcome
from companion.services import Problem, Services


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def mood():
    return Mood(Clock())


@pytest.fixture
def memory(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(long_memory, "_ready", False)
    monkeypatch.setattr(long_memory, "_import_old_note", lambda: None)
    return long_memory


# ------------------------------------------------------------------ states
def test_mood_follows_what_jarvis_is_doing(mood):
    assert mood.state() == "idle"
    mood.hear()
    assert mood.state() == "listening"
    mood.command = ""
    assert mood.state() == "thinking"
    mood.command = "research"
    assert mood.state() == "researching"
    mood.command = "youtube_shorts"
    assert mood.state() == "working"
    mood.speaking = True
    assert mood.state() == "speaking"
    mood.asleep = True
    assert mood.state() == "sleeping"


def test_short_states_end_and_he_gets_sleepy(mood):
    mood.flash("happy", 2)
    assert mood.state() == "happy"
    mood.clock.now += 3
    assert mood.state() == "idle"
    mood.clock.now += SLEEPY_AFTER
    assert mood.state() == "sleepy"
    mood.touch()
    assert mood.state() == "idle"


def test_a_running_video_job_shows_as_working(mood):
    mood.job = True
    assert mood.state() == "working"


@pytest.mark.parametrize("intent,replies,crashed,cancelled,expected", [
    ("reminder", ["Reminder set for 6 PM."], False, False, "happy"),
    ("reminder", ["I couldn't set that reminder."], False, False, "error"),
    ("youtube_shorts", ["Error creating Shorts: 403"], False, False, "error"),
    ("chat", ["Paris is the capital of France."], False, False, ""),
    ("chat", ["Most startups failed in their first year."], False, False, ""),
    ("todo", ["Added."], False, True, ""),
    ("todo", [], False, False, ""),
    ("ignore", [], False, False, ""),
    ("chat", ["Sorry, I didn't catch that."], False, False, "confused"),
    ("news", [], True, False, "error"),
])
def test_he_only_celebrates_real_success(intent, replies, crashed, cancelled, expected):
    assert outcome(intent, replies, crashed, cancelled) == expected


# ------------------------------------------------------------------ settings and keys
def test_settings_reject_nonsense(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "FILE", str(tmp_path / "companion.json"))
    (tmp_path / "companion.json").write_text('{"size": 99, "movement": "fly", "listen": "push", "unknown": 1, "energy": "x"}')
    values = settings.load()
    assert (values["size"], values["movement"], values["listen"], values["energy"]) == (1.5, "gentle", "push", 0.8)
    assert "unknown" not in values
    settings.save(values)
    assert settings.load() == values


@pytest.mark.parametrize("combo,ok", [("ctrl+alt+j", True), ("win+shift+f5", True), ("ctrl+alt+space", True),
                                      ("j", False), ("shift+a", False), ("ctrl+", False), ("", False), ("hyper+j", False)])
def test_shortcuts_need_a_modifier(combo, ok):
    assert bool(parse(combo)) is ok


# ------------------------------------------------------------------ memory
def test_memory_remembers_replaces_and_forgets(memory):
    said = []
    assert skills.handle("Jarvis, remember that my exam is on the 14th", said.append)
    assert [m["text"] for m in memory.all_memories()] == ["My exam is on the 14th"]
    memory.remember("My exam is on the 14th.")
    assert len(memory.all_memories()) == 1
    assert "exam" in memory.context("when is my exam")
    assert skills.handle("what do you remember about me", said.append) and "exam" in said[-1]
    assert skills.handle("forget about my exam", said.append)
    assert memory.all_memories() == []


@pytest.mark.parametrize("secret", ["my bank password is hunter2", "the otp is 482913", "my card is 4111 1111 1111 1111",
                                    "my recovery phrase is apple river stone", "my pin is 4821"])
def test_secrets_are_never_stored(memory, secret):
    assert memory.remember(secret) == ""
    memory.log_chat("user", secret)
    assert memory.all_memories() == [] and memory.chat() == []


def test_forget_it_is_not_about_memories(memory):
    memory.remember("My dog is called Bruno")
    assert not skills.handle("forget it", print)
    assert not skills.handle("remember to call mum at 6", print)        # that's a reminder
    assert len(memory.all_memories()) == 1


def test_only_statements_about_the_user_are_learned(memory, monkeypatch):
    import ai
    monkeypatch.setattr(ai, "ask_groq", lambda *a, **k: "The user studies IT")
    assert memory.learn("i study it at college in mumbai") == ["The user studies IT"]
    assert memory.learn("what is my name?") == []
    assert memory.learn("open my downloads folder now") == []
    monkeypatch.setattr(ai, "ask_groq", lambda *a, **k: "NONE")
    assert memory.learn("i think my day was okay") == []


# ------------------------------------------------------------------ screen and files
@pytest.mark.parametrize("command,yes", [
    ("what's on my screen", True), ("read this page", True), ("explain this error", True), ("what is this error", True),
    ("can you see this", True), ("summarise my screen", True), ("lock my screen", False), ("take a screenshot", False),
    ("record my screen", False), ("make it full screen", False), ("explain this error message in python called key error", True),
    ("what is this song", False), ("tell me the news", False)])
def test_screen_questions(command, yes):
    assert screen_reader.wants(command) is yes


def test_private_window_means_no_picture(monkeypatch):
    monkeypatch.setattr(screen_reader, "private_window", lambda: "exodus")
    monkeypatch.setattr(screen_reader, "capture", lambda: pytest.fail("took a picture"))
    assert "private window" in screen_reader.look("what's on my screen")


def test_files(tmp_path, monkeypatch):
    table = tmp_path / "sales.csv"
    table.write_text("city,amount\nMumbai,10\nPune,20\nMumbai,30\n")
    assert file_reader.load(str(table)) == ""
    assert "3 rows, 2 columns" in file_reader.current["text"] and "60" in file_reader.current["text"]
    assert file_reader.wants("what is the total in this file") and not file_reader.wants("what time is it")
    for name in (".env", "credentials.json", "my passwords.txt"):
        (tmp_path / name).write_text("x")
        assert "secrets" in file_reader.load(str(tmp_path / name))
    assert file_reader.current["name"] == "sales.csv"
    assert "can't read" in file_reader.load(str(_write(tmp_path / "a.exe")))


def _write(path):
    path.write_text("x")
    return path


# ------------------------------------------------------------------ microphone
class FakeMicrophone:
    """Silence, one block every 5 ms, until closed"""
    SAMPLE_RATE, SAMPLE_WIDTH, CHUNK = 16000, 2, 1024
    opened = closed = 0

    def __enter__(self):
        FakeMicrophone.opened += 1
        self.stream = self
        return self

    def __exit__(self, *_):
        self.stream.close()

    def read(self, size):
        time.sleep(0.005)
        return bytes(size * 2)

    def close(self):
        FakeMicrophone.closed += 1


@pytest.fixture
def mic(monkeypatch):
    monkeypatch.setattr(voice.sr, "Microphone", FakeMicrophone)
    monkeypatch.setattr(voice.sr, "AudioSource", object)
    monkeypatch.setattr(voice, "typed", queue.Queue())
    monkeypatch.setattr(voice, "MUTED", False)
    monkeypatch.setattr(voice, "LISTENING_ACTIVE", True)
    FakeMicrophone.opened = FakeMicrophone.closed = 0
    return FakeMicrophone


def _later(seconds, work):
    threading.Timer(seconds, work).start()
    return time.monotonic()


def test_typing_closes_the_microphone_at_once(mic):
    began = _later(0.15, lambda: voice.type_in("what's the time"))
    assert voice.listen() == "what's the time"
    assert time.monotonic() - began < 1 and mic.opened == mic.closed == 1


def test_sleep_closes_the_microphone_at_once(mic, monkeypatch):
    asleep = threading.Event()
    monkeypatch.setattr(voice, "should_stop", lambda forced: asleep.is_set())
    began = _later(0.15, asleep.set)
    assert voice.listen() == ""
    assert time.monotonic() - began < 1 and mic.closed == 1


def test_letting_go_of_the_talk_key_ends_the_phrase(mic, monkeypatch):
    monkeypatch.setattr(voice, "MUTED", True)
    assert voice.listen() == "" and mic.opened == 0            # muted: not even opened
    began = _later(0.15, voice.finish_phrase)
    assert voice.listen(push_to_talk=True) == ""
    assert time.monotonic() - began < 1 and mic.opened == mic.closed == 1


# ------------------------------------------------------------------ questions, cancel
@pytest.fixture
def brain(monkeypatch):
    told = []
    b = brains.Brain(lambda kind, data: told.append((kind, data)))
    monkeypatch.setattr(voice, "typed", queue.Queue())
    b.voice, b.told = voice, told
    yield b
    control.clear_cancel()
    brains.jarvis_events._listeners.clear()


def test_questions_take_only_the_typed_answer(brain):
    voice.typed.put("an earlier command")
    brain.details = ["[EMAIL] Subject: x", "SUBJECT: Hello", "Hi Ravi,", "====="]
    _later(0.1, lambda: brain.send("yes"))
    assert brain.ask("→ Send this email? (yes/no): ") == "yes"
    kind, data = brain.told[0]
    assert (kind, data["text"], data["details"]) == ("question", "Send this email? (yes/no)", "SUBJECT: Hello\nHi Ravi,")
    assert voice.typed.get_nowait() == "an earlier command"


def test_cancelling_a_question_stops_the_command(brain):
    def handler():
        try:
            return int(brain.ask("How many clips?") or 2)
        except Exception:
            return 2                                            # the default an old handler would carry on with
    _later(0.1, brain.cancel)
    with pytest.raises(control.Cancelled):
        handler()


def test_stop_word_cancels_instead_of_queueing(brain):
    brain.busy = True
    brain.send("Stop")
    assert control.is_cancelled() and voice.typed.empty()


def test_overheard_talk_is_not_shown_or_saved(brain, memory, monkeypatch):
    class Main:
        speak = staticmethod(print)

        @staticmethod
        def process_audio(text):
            brains.jarvis_events.emit("intent", name="ignore" if "dinner" in text else "chat")
    brain.main, brain.thread = Main, threading.current_thread()
    brain._do("what should we cook for dinner then", spoken=True)
    assert "user" not in [k for k, _ in brain.told] and memory.chat() == []
    brain._do("how tall is everest", spoken=True)
    assert ("user", {"text": "how tall is everest"}) in brain.told and len(memory.chat()) == 1


def test_cancel_stops_a_video_job_before_the_next_clip():
    job_status.start(2)
    assert not job_status.cancelled()
    control.request_cancel()
    assert job_status.cancelled()
    job_status.finish([])
    assert job_status.snapshot()["step"] == "Cancelled" and not job_status.cancelled()
    control.clear_cancel()


def test_lock_of_a_closed_jarvis_does_not_block_the_plan(tmp_path, monkeypatch):
    import daily
    lock = tmp_path / ".daily.lock"
    monkeypatch.setattr(daily, "LOCK_FILE", str(lock))
    lock.write_text("99999999 21:34")
    assert daily._acquire_lock()
    assert not daily._acquire_lock()                            # this running JARVIS holds it now


def test_pages_can_only_call_services():
    services = Services(app=None)
    for name in ("__init__", "_x", "call", "app", "nothing"):
        with pytest.raises(Problem):
            services.call(name, {})
    with pytest.raises(Problem):
        services.open_link("file:///C:/Windows/System32/calc.exe")


def test_spoken_text_has_no_symbols():
    assert utils._for_the_ear("**Done** `now` 🎉 https://x.y/z").split() == ["Done", "now", "the", "link"]
