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
import tasks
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
    assert (values["size"], values["movement"], values["listen"], values["energy"]) == (1.5, "playful", "push", 0.8)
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
    monkeypatch.setattr(ai, "ask_ai", lambda *a, **k: "The user studies IT")
    assert memory.learn("i study it at college in mumbai") == ["The user studies IT"]
    assert memory.learn("what is my name?") == []
    assert memory.learn("open my downloads folder now") == []
    monkeypatch.setattr(ai, "ask_ai", lambda *a, **k: "NONE")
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
    """Blocks of sound every few ms: silence, or what a test puts in `tape`"""
    opened = closed = 0
    tape = []

    def __init__(self, **_):
        pass

    def __enter__(self):
        FakeMicrophone.opened += 1
        self.stream = self
        return self

    def __exit__(self, *_):
        FakeMicrophone.closed += 1

    def read(self, size):
        time.sleep(0.003)
        return FakeMicrophone.tape.pop(0) if FakeMicrophone.tape else bytes(size * 2)


class FakeDetector:
    """Loud means speech"""
    def __call__(self, block, loudness):
        return 1.0 if loudness > 500 else 0.0

    def reset(self):
        pass


LOUD, HUSH = b"\x00\x20" * voice.BLOCK, bytes(voice.BLOCK * 2)


@pytest.fixture
def mic(monkeypatch):
    monkeypatch.setattr(voice.sr, "Microphone", FakeMicrophone)
    monkeypatch.setattr(voice, "_ClearMicrophone", FakeMicrophone)
    monkeypatch.setattr(voice, "_Detector", FakeDetector)
    monkeypatch.setattr(voice, "_ear", voice._Ear())
    monkeypatch.setattr(voice, "transcribe", lambda sound: f"{len(sound) // len(HUSH)} blocks")
    monkeypatch.setattr(voice, "typed", queue.Queue())
    monkeypatch.setattr(voice, "MUTED", False)
    monkeypatch.setattr(voice, "LISTENING_ACTIVE", True)
    FakeMicrophone.opened = FakeMicrophone.closed = 0
    FakeMicrophone.tape = []
    yield FakeMicrophone
    voice.LISTENING_ACTIVE = False                              # ends this test's ear thread
    time.sleep(0.05)


def _until(true, seconds=2):
    limit = time.monotonic() + seconds
    while not true() and time.monotonic() < limit:
        time.sleep(0.01)
    return true()


def _later(seconds, work):
    threading.Timer(seconds, work).start()
    return time.monotonic()


def test_typing_ends_the_wait_at_once(mic):
    began = _later(0.15, lambda: voice.type_in("what's the time"))
    assert voice.listen() == "what's the time"
    assert time.monotonic() - began < 1


def test_sleep_closes_the_microphone_at_once(mic, monkeypatch):
    asleep = threading.Event()
    monkeypatch.setattr(voice, "should_stop", lambda forced: asleep.is_set())
    began = _later(0.15, asleep.set)
    assert voice.listen() == ""
    assert _until(lambda: mic.closed == 1) and time.monotonic() - began < 1


def test_letting_go_of_the_talk_key_ends_the_phrase(mic, monkeypatch):
    monkeypatch.setattr(voice, "MUTED", True)
    assert voice.listen() == "" and mic.opened == 0            # muted: not even opened
    began = _later(0.15, voice.finish_phrase)
    assert voice.listen(push_to_talk=True) == ""
    assert _until(lambda: mic.opened == mic.closed == 1) and time.monotonic() - began < 1


def test_the_first_words_and_the_next_command_are_not_lost(mic):
    """Two commands a second apart: both arrive whole, though the first is still being understood when the second starts"""
    mic.tape = [HUSH] * 30 + [LOUD] * 25 + [HUSH] * 30 + [LOUD] * 40 + [HUSH] * 30
    heard = [voice.listen(), voice.listen()]
    assert [int(h.split()[0]) for h in heard] == [25 + 15 + 9, 40 + 13 + 9]      # speech, a bit before it, a bit after
    assert mic.opened == 1


@pytest.mark.parametrize("heard,command", [
    ("Hey Jarvis, what's on my screen?", "Hey Jarvis what's on my screen"), ("Remind me to call mum at 6.30.", "Remind me to call mum at 6:30"),
    ("Open Spotify, and play some lofi!", "Open Spotify and play some lofi"), ("How much is 3.14 times 2?", "How much is 3.14 times 2")])
def test_whisper_text_becomes_a_command(heard, command):
    assert voice._tidy(heard) == command


def test_sounds_that_are_not_words_are_dropped():
    assert all(voice._IMAGINED.fullmatch(t) for t in ("Thank you for watching!", "Ssshh.", "...", "you"))
    assert not any(voice._IMAGINED.fullmatch(t) for t in ("Run my agents.", "You can talk", "Show my calendar"))


# ------------------------------------------------------------------ questions, cancel
@pytest.fixture
def brain(monkeypatch):
    told = []
    b = brains.Brain(lambda kind, data: told.append((kind, data)))
    monkeypatch.setattr(voice, "typed", queue.Queue())
    b.voice, b.told = voice, told
    monkeypatch.setattr(voice, "other_listener", lambda: b._listen_for_task if tasks.current() else None)
    yield b
    for task in tasks.running():
        tasks.cancel(task)
    control.clear_cancel()
    brains.jarvis_events._listeners.clear()
    assert _until(lambda: not tasks._running)


def _command(brain, work, text="do it", intent=""):
    """Run work as a command; returns (task, [its result or the exception that ended it])"""
    result = []

    def run():
        try:
            result.append(work())
        except BaseException as e:
            result.append(e)
    return tasks.start(text, run, intent), result


def test_questions_take_only_a_clear_answer(brain):
    voice.typed.put("an earlier command")
    asked = []
    brain.main = type("Main", (), {"speak": staticmethod(asked.append)})

    def work():
        tasks.current().details = ["[EMAIL] Subject: x", "SUBJECT: Hello", "Hi Ravi,", "====="]
        return brain.ask("→ Send this email? (yes/no): ")
    _, result = _command(brain, work)
    assert _until(lambda: asked) and asked == ["Send this email?"]
    brain._do("yes the train is late", spoken=True)             # overheard: never an answer
    time.sleep(.1)
    assert result == []
    brain._do("Yes, send it.", spoken=True)
    assert _until(lambda: result) and result == ["yes"]
    assert not brain._ears and not brain.asking
    data = next(d for k, d in brain.told if k == "question")
    assert (data["text"], data["details"]) == ("Send this email? (yes/no)", "SUBJECT: Hello\nHi Ravi,")
    assert voice.typed.get_nowait() == "an earlier command"


def test_other_questions_take_only_typed_answers(brain):
    _, result = _command(brain, lambda: brain.ask("Which email address?"))
    assert _until(lambda: brain.asking)
    brain._do("Jarvis someone at example dot com", spoken=True)
    assert result == [] and brain.asking
    brain.send("someone@example.com")
    assert _until(lambda: result) and result == ["someone@example.com"]


def test_cancelling_a_question_stops_the_command(brain):
    def handler():
        try:
            return int(brain.ask("How many clips?") or 2)
        except Exception:
            return 2                                            # the default an old handler would carry on with
    _, result = _command(brain, handler)
    assert _until(lambda: brain.asking)
    brain.send("Stop")
    assert _until(lambda: result) and isinstance(result[0], control.Cancelled)


def test_a_spoken_question_gets_the_next_phrase(brain):
    _, result = _command(brain, voice.listen)
    assert _until(lambda: brain._ears)
    brain._do("at five", spoken=True)
    assert _until(lambda: result) and result == ["at five"]


def _job():
    while not control.is_cancelled():
        time.sleep(0.01)
    return "stopped"


def test_several_tasks_run_at_once_and_stop_one_by_one(brain):
    music, a = _command(brain, _job, "play some lofi", "play_music")
    search, b = _command(brain, _job, "search youtube for cats", "youtube")
    look, c = _command(brain, _job, "research cars", "research")
    assert [t.agent for t in tasks.running()] == ["dj", "tube", "sage"] and brain.busy
    brain.cancel("dj")
    assert _until(lambda: a) and b == c == []
    brain.cancel()                                              # the newest
    assert _until(lambda: c) and b == []
    brain.cancel("all")
    assert _until(lambda: b) and not brain.busy


def test_a_background_job_keeps_its_task_and_its_own_stop_switch(brain):
    stopped = []
    task, result = _command(brain, lambda: tasks.thread(lambda: stopped.append(_job())), "run today's plan", "daily_clips")
    assert _until(lambda: result) and task in tasks.running()
    control.clear_cancel()                                      # what every new command does
    tasks.cancel(task)
    assert _until(lambda: stopped == ["stopped"])


def test_quieting_a_reminder_does_not_stop_the_work(brain, monkeypatch):
    task, result = _command(brain, _job, "research cars", "research")
    monkeypatch.setattr(utils, "SPEAKING", True)                # a reminder is being read out
    assert brain.cancel() == [] and not task.cancel.is_set()
    monkeypatch.setattr(utils, "speaker", task)                 # now it is the task's own answer
    assert brain.cancel() == [task]


@pytest.mark.parametrize("text,name", [
    ("Run my agents", "agents"), ("hey Jarvis run my agent", "agents"), ("show me my agents", "agents"), ("Send my agents home", "agents_home"),
    ("stop jarvis", "stop"), ("Jarvis stop", "stop"), ("stop the DJ", "stop_agent"), ("stop all tasks", "stop_all"), ("come here", "come"),
    ("what are my agents doing", "status"), ("stop the music", None), ("play some music", None), ("run today's plan", None), ("cancel my reminder", None)])
def test_commands_about_the_robot(text, name):
    assert brains.own_command(text) == name


def test_overheard_talk_is_not_shown_or_saved(brain, memory):
    class Main:
        speak = staticmethod(print)

        @staticmethod
        def process_audio(text):
            brains.jarvis_events.emit("intent", name="ignore" if "dinner" in text else "chat")
    brain.main = Main
    brain._do("what should we cook for dinner then", spoken=True)          # no name: he does nothing
    assert not tasks._running
    brain._do("jarvis what should we cook for dinner then", spoken=True)
    assert _until(lambda: not tasks._running)
    assert "user" not in [k for k, _ in brain.told] and memory.chat() == []
    brain._do("jarvis how tall is everest", spoken=True)
    assert _until(lambda: not tasks._running)
    assert ("user", {"text": "jarvis how tall is everest"}) in brain.told and len(memory.chat()) == 1


def test_cancel_stops_a_video_job_before_the_next_clip():
    job_status.start(2)
    assert not job_status.cancelled()
    job_status.cancel()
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


def test_reading_the_screen_leaves_other_windows_calls_alone():
    """Declaring GetMonitorInfoW for screen_reader once broke the full-screen check, every second, until he was restarted"""
    import ctypes
    from companion import windows
    assert screen_reader._user32 is not windows.user32 and windows.user32 is not ctypes.windll.user32
    picture, title = screen_reader.capture()
    assert picture.width > 100 and windows.full_screen_app() in (True, False)


def test_only_the_window_thread_touches_qt():
    """Emitting Qt signals from several threads crashed him (c0000005 in Qt6Core.dll)"""
    from pathlib import Path
    for name in ("brain", "services", "hotkeys"):
        assert ".emit(" not in Path(brains.__file__).with_name(name + ".py").read_text(encoding="utf-8")


def test_open_pages_do_not_take_each_others_answers():
    """Panel and control centre both counted from 1 on one shared reply line, so the chat could come up empty"""
    from pathlib import Path
    page = Path(brains.__file__).parent / "web" / "ui.js"
    assert "number = Math.floor(Math.random() * 1e9)" in page.read_text(encoding="utf-8")


def test_qt_never_holds_another_threads_event():
    """QTimer.singleShot(0, done.set) crashed him at "what's on my screen": the waiting thread dropped `done` while Qt used it"""
    from pathlib import Path
    for file in Path(brains.__file__).parent.glob("*.py"):
        assert not [line for line in file.read_text(encoding="utf-8").splitlines() if "singleShot(" in line and ".set)" in line]


@pytest.mark.parametrize("said,command", [
    ("Sage research electric cars", "research electric cars"), ("hey Jarvis tell Sage to research ui design", "research ui design"),
    ("Penny, remind me at 6", "remind me at 6"), ("dash cam prices", "dash cam prices"), ("tube stations near me", "tube stations near me")])
def test_an_agents_name_is_not_part_of_the_command(said, command):
    assert tasks.for_agent(said) == command


@pytest.mark.parametrize("said,topic", [
    ("conduct a deep research on electric cars", ("electric cars", "")), ("research ui design in depth and show it in paint", ("ui design", "paint")),
    ("do research on solar panels in notepad", ("solar panels", "notepad")), ("my research paper is due", None), ("research papers", None)])
def test_research_requests(monkeypatch, said, topic):
    asked = []
    monkeypatch.setattr(skills, "research", lambda t, say, show_in="": asked.append((t, show_in)))
    assert skills._research(said, print) is (topic is not None) and asked == ([topic] if topic else [])


@pytest.fixture
def claude(monkeypatch):
    """Stands in for Claude Code: reply(...) sets what it prints; `asked` holds each call"""
    import json
    import types
    import ai

    class Fake:
        asked, lines = [], []

        def reply(self, text="Hi from Claude", limits=None, **more):
            self.lines = [{"type": "rate_limit_event", "rate_limit_info": limits or {"status": "allowed"}}, {"type": "result", "result": text, "is_error": False, **more}]

        def run(self, command, **how):
            self.asked.append((command, how))
            return types.SimpleNamespace(stdout="\n".join(map(json.dumps, self.lines)), stderr="")
    fake = Fake()
    fake.asked = []
    fake.reply()
    monkeypatch.setattr(ai.subprocess, "run", fake.run)
    monkeypatch.setattr(ai, "_claude_program", lambda: "claude.exe")
    monkeypatch.setattr(ai, "_ask_groq", lambda *a, **k: "from groq")
    for name, value in (("chosen", "claude"), ("problem", ""), ("_resting", 0)):
        monkeypatch.setattr(ai, name, value)
    return fake


@pytest.mark.parametrize("reply,problem", [
    ({"text": "", "stop_reason": "refusal"}, "declined"), ({"text": "Please run /login", "is_error": True}, "signed in"),
    ({"text": "boom", "is_error": True, "api_error_status": 500}, "a problem")])
def test_groq_steps_in_for_claude(claude, reply, problem):
    import ai
    assert ai.ask_ai("hello") == "Hi from Claude" and ai.problem == ""
    claude.reply(**reply)
    assert ai.ask_ai("hello") == "from groq" and problem in ai.problem


def test_a_used_up_plan_is_not_asked_again_until_it_resets(claude, monkeypatch):
    import ai
    claude.reply("You've hit your limit", {"status": "rejected", "resetsAt": time.time() + 3600}, is_error=True, api_error_status=429)
    assert [ai.ask_ai("hello"), ai.ask_ai("again")] == ["from groq"] * 2 and len(claude.asked) == 1 and "used up until" in ai.problem
    monkeypatch.setattr(ai, "_resting", time.time() - 1)
    claude.reply()
    assert ai.ask_ai("hello") == "Hi from Claude"


def test_claude_can_only_answer_and_uses_the_plan(claude, monkeypatch):
    """No tools, no settings or servers of yours, no API key: a text it reads can't make it do anything or cost money"""
    import ai
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("CLAUDECODE", "1")
    ai.ask_ai("hello")
    command, how = claude.asked[0]
    assert command[command.index("--tools") + 1] == "" and command[command.index("--setting-sources") + 1] == ""
    assert "--safe-mode" in command and "--strict-mcp-config" in command and "hello" not in command
    assert not [k for k in how["env"] if k.upper().startswith(("ANTHROPIC", "CLAUDE"))]


def test_auto_gives_claude_the_hard_ones(claude, monkeypatch):
    import ai
    monkeypatch.setattr(ai, "chosen", "auto")
    monkeypatch.setattr(ai, "get_context_for_query", lambda q: "we talked about python code")
    assert ai.ask_ai_text("how tall is everest") == "from groq"
    for hard in ("write python code to sort a list", "compare an iphone and a pixel", "explain fully how vaccines work"):
        assert ai.ask_ai_text(hard) == "Hi from Claude"
    assert ai.ask_ai_text("how should i split my week", hard=True) == "Hi from Claude"               # the router said so
    assert ai.ask_ai("translate hello") == "from groq" and ai.ask_ai("x", hard=True, model="openai/gpt-oss-20b") == "from groq"
    monkeypatch.setattr(ai, "_ask_groq", lambda *a, **k: None)
    assert ai.ask_ai("hello") == "Hi from Claude"                                                   # Groq's free limit is used up
    monkeypatch.setattr(ai, "chosen", "groq")
    assert ai.ask_ai("x", hard=True) is None


@pytest.mark.parametrize("said,name", [("use Claude", "claude"), ("switch to groq", "groq"), ("use auto mode", "auto"), ("use both", "auto")])
def test_switching_the_ai(claude, tmp_path, monkeypatch, said, name):
    import ai
    monkeypatch.setattr(settings, "FILE", str(tmp_path / "companion.json"))
    assert skills.handle(said, lambda t: None) and ai.chosen == settings.load()["ai"] == name


def test_written_code_is_saved_and_shown_not_run(tmp_path, monkeypatch):
    import developer_tools as dev
    import intent_router
    opened = []
    monkeypatch.setattr(dev, "CODE", str(tmp_path))
    monkeypatch.setattr(dev.subprocess, "Popen", opened.append)
    monkeypatch.setattr(dev, "ask_ai", lambda *a, **k: "It reverses text.\n```python\nprint('ab'[::-1])\n```")
    assert dev.developer_tools.write_code("write a python function to reverse text") == "It reverses text. It's open in Notepad."
    assert opened[0][0] == "notepad.exe" and opened[0][1].endswith(".py") and open(opened[0][1]).read() == "print('ab'[::-1])\n"
    for said, intent in (("write a python program to add numbers", "developer"), ("write me a function that sorts names", "developer"),
                         ("write an email to ravi", None), ("make a class timetable", None), ("create a youtube short", None),
                         ("write me a script for a reel", None), ("make a qr code", "media"), ("write a python script", "developer")):
        assert intent_router._certain(said) == intent, said


def test_scout_only_looks_at_the_research_page(monkeypatch):
    import deep_research as team
    monkeypatch.setattr(team.webbrowser, "open", lambda url: None)
    monkeypatch.setattr(screen_reader, "full_screen", lambda: False)
    monkeypatch.setattr(screen_reader, "private_window", lambda: "")
    monkeypatch.setattr(tasks, "pause", lambda s: None)
    titles = iter(["Ten usability heuristics - Chrome"])
    monkeypatch.setattr(screen_reader, "front_title", lambda: next(titles))
    monkeypatch.setattr(screen_reader, "capture", lambda only_window: ("picture", "WhatsApp"))
    monkeypatch.setattr(team.ai, "ask_picture", lambda *a: pytest.fail("he looked at another window"))
    assert team.scout({"title": "Ten Usability Heuristics", "url": "https://x.y"}, "ui design") == ""


def test_a_stopped_task_goes_no_further(brain):
    going = threading.Event()

    def work():
        going.wait(2)
        tasks.step("research", "never shown")
    task = tasks.start("research cars", work, "research")
    task.cancel.set(), going.set()
    time.sleep(.2)
    assert task.note == "" and task not in tasks.running()


def test_the_picture_survives_whatever_the_ai_sends(tmp_path, monkeypatch):
    import deep_research as team
    monkeypatch.setattr(team.ai, "ask_ai", lambda *a: '{"title": 5, "cards": ["x", {"heading": null, "points": ["' + "long words " * 40 + '", 3]}], "colours": ["red", "#ff8800"], "steps": "no"}')
    board = team._board("ui design", "report")
    assert board["colours"] == ["#ff8800"] and len(board["cards"]) == 1 and board["steps"] == []
    assert os.path.getsize(team.draw(board, str(tmp_path / "a.png"))) > 1000
