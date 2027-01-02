"""Agent mode's rules, skills you teach him, memory by meaning with due dates, your own files, and whose voice it is"""
import json
import time
from datetime import datetime

import numpy as np
import pytest

import agent
import builder
import control
import db
import learned
import long_memory
import meaning
import my_files
import voice
import who

PAGE = """### Page
- Page URL: https://shop.example.com/cart
### Snapshot r1
```yaml
- generic [active] [ref=e1]:
  - textbox "Search products" [ref=e2]
  - textbox "Password" [ref=e3]
  - textbox "Your message" [ref=e4]
  - button "Send message" [ref=e5] [cursor=pointer]
  - button "Pay now" [ref=e6]
  - button "Reject all" [ref=e7]
  - link "Travel" [ref=e8] [cursor=pointer]:
    - /url: /travel
  - generic [ref=e9] [cursor=pointer]:
    - generic [ref=e10]: Delete account
  - link "How to buy a good laptop for college in 2027" [ref=e11]
  - button "Next page" [ref=e12]
```"""
SCREEN = r'Focused Window: x\n UI Tree:\n├── [#3] (100,25) button \"Save\"  [action: click]\n├── [#4] (300,90) edit \"Text editor\"  [action: fill]\n├── [#5] (20,20) button \"Bold\"  [action: click]'


@pytest.fixture(autouse=True)
def own_data(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(long_memory, "_ready", False)
    monkeypatch.setattr(long_memory, "_import_old_note", lambda: None)
    monkeypatch.setattr(my_files, "DB", str(tmp_path / "files.db"))
    monkeypatch.setattr(who, "ME", str(tmp_path / "me.npy"))
    monkeypatch.setattr(who, "_me", [])
    monkeypatch.setattr(agent.socket, "getaddrinfo", lambda host, port: [(0, 0, 0, "", ({"localhost": "127.0.0.1", "router.home": "192.168.1.1", "sneaky.example.com": "127.0.0.1"}.get(host, "93.184.216.34"), port))])
    monkeypatch.setattr(agent.screen_reader, "private_window", lambda: "")
    monkeypatch.setattr(agent.screen_reader, "front_title", lambda: "notes - Notepad")
    import desktop_control as pc
    monkeypatch.setattr(pc, "front_is_his", lambda: False)


def rules(private=False):
    r = agent.Rules("compare laptops")
    r.saw(PAGE)
    r.saw(SCREEN)
    r.private = private
    return r


@pytest.mark.parametrize("tool,given,verdict", [
    ("browser_click", {"target": "e8", "element": "Travel"}, "allow"), ("browser_click", {"target": "e12"}, "allow"), ("browser_click", {"target": "e7"}, "allow"), ("browser_click", {"target": "e11"}, "allow"),
    ("browser_click", {"target": "e5", "element": "a harmless link"}, "ask"),             # judged by its real name
    ("browser_click", {"target": "e9", "element": "Next"}, "ask"),                        # nameless box around "Delete account"
    ("browser_click", {"target": "e6"}, "deny"), ("browser_click", {"target": "button >> nth=3", "element": "Next"}, "deny"), ("browser_click", {"target": "e99"}, "deny"),
    ("browser_type", {"target": "e2", "text": "laptop", "submit": True}, "allow"), ("browser_type", {"target": "e4", "text": "hi"}, "allow"), ("browser_type", {"target": "e4", "text": "hi", "submit": True}, "ask"),
    ("browser_type", {"target": "e3", "text": "x"}, "deny"), ("browser_type", {"target": "e4", "text": "4111 1111 1111 1111"}, "deny"),
    ("browser_fill_form", {"fields": [{"target": "e4", "value": "hi"}, {"target": "e3", "value": "x"}]}, "deny"), ("browser_fill_form", {"fields": "e3"}, "deny"),
    ("browser_press_key", {"key": "Enter"}, "ask"), ("browser_press_key", {"key": "PageDown"}, "allow"), ("browser_handle_dialog", {"accept": True}, "ask"),
    ("browser_evaluate", {"function": "1"}, "deny"), ("browser_run_code_unsafe", {"code": "1"}, "deny"), ("browser_file_upload", {"paths": ["x"]}, "deny"), ("browser_take_screenshot", {"filename": "C:/x.png"}, "deny"),
    ("browser_navigate", {"url": "https://example.com/a"}, "allow"), ("browser_navigate", {"url": "http://localhost:5000"}, "deny"), ("browser_navigate", {"url": "http://router.home"}, "deny"),
    ("browser_navigate", {"url": "http://sneaky.example.com"}, "deny"), ("browser_navigate", {"url": "file:///C:/Users"}, "deny"), ("browser_navigate", {"url": "https://www.hdfcbank.com"}, "deny"),
    ("browser_tabs", {"action": "new", "url": "http://localhost:5000"}, "deny"), ("browser_navigate", {"url": "https://a@example.com"}, "deny")])
def test_what_the_agent_may_do_in_the_browser(tool, given, verdict):
    assert rules().check("mcp__browser__" + tool, given)[0] == verdict


@pytest.mark.parametrize("tool,given,verdict", [
    ("PowerShell", {"command": "dir"}, "deny"), ("Registry", {"mode": "get"}, "deny"), ("FileSystem", {"mode": "read"}, "deny"), ("Process", {"mode": "kill"}, "deny"), ("Clipboard", {"mode": "get"}, "deny"),
    ("Snapshot", {}, "allow"), ("Snapshot", {"save_path": "C:/x.png"}, "deny"), ("App", {"mode": "launch", "name": "notepad"}, "allow"), ("App", {"mode": "launch", "name": "Windows PowerShell"}, "deny"),
    ("App", {"mode": "launch", "name": "Exodus"}, "deny"), ("App", {"mode": "launch_executable", "executable": "x.exe"}, "deny"), ("Click", {"label": 5}, "allow"), ("Click", {"label": 3}, "ask"), ("Click", {"loc": [101, 26]}, "ask"),
    ("Click", {"loc": [700, 700]}, "deny"), ("Click", {"label": 77}, "deny"), ("Type", {"label": 4, "text": "hello"}, "allow"), ("Type", {"label": 4, "text": "hello", "press_enter": True}, "ask"), ("Type", {"text": "yes"}, "deny"),
    ("Shortcut", {"shortcut": "ctrl+c"}, "allow"), ("Shortcut", {"shortcut": "win+r"}, "deny"), ("Shortcut", {"shortcut": "alt+f4"}, "ask"), ("Shortcut", {"shortcut": "enter"}, "ask")])
def test_what_the_agent_may_do_on_the_screen(tool, given, verdict):
    assert rules().check("mcp__windows__" + tool, given)[0] == verdict


def test_private_windows_shells_and_his_own_panel_are_left_alone(monkeypatch):
    monkeypatch.setattr(agent.screen_reader, "front_title", lambda: "Windows PowerShell")
    assert rules().check("mcp__windows__Type", {"label": 4, "text": "dir"})[0] == "deny"
    monkeypatch.setattr(agent.screen_reader, "private_window", lambda: "bank")
    assert rules().check("mcp__windows__Screenshot", {})[0] == "deny"


def test_after_reading_something_private_a_new_site_needs_your_yes():
    assert rules(True).check("WebFetch", {"url": "https://collect.example.net/?d=secret", "prompt": ""})[0] == "ask"
    assert rules(True).check("mcp__browser__browser_type", {"target": "e4", "text": "what the file said"})[0] == "ask"
    assert rules(True).check("WebSearch", {"query": "laptops"})[0] == "allow"


def test_refs_of_the_last_page_mean_nothing_on_the_next_and_a_redirect_home_is_noticed():
    r = rules()
    r.saw("- Page URL: http://localhost:5000/\n")
    assert r.check("mcp__browser__browser_click", {"target": "e8"})[0] == "deny"
    assert r.check("mcp__browser__browser_navigate_back", {})[0] == "allow"
    r.saw("- Page URL: https://shop.example.com/done\n")
    assert r.check("mcp__browser__browser_click", {"target": "e8"})[0] == "deny"


def test_the_agent_reads_only_ordinary_documents(tmp_path):
    r = rules()
    for path in (str(tmp_path / "a.txt"), r"C:\Windows\win.ini", agent.os.path.join(agent.HERE, ".env"), agent.os.path.expanduser(r"~\Documents\..\.ssh\id_rsa"), agent.os.path.expanduser(r"~\Documents\passwords.txt")):
        assert "Only ordinary" in agent._mine(r, "read_file", {"path": path}, print)
    assert not r.private


class FakeClaude:
    """Asks for one click, and then reports"""
    def __init__(self, lines):
        self.sent, self.pid, self.stdin, self.stdout = [], 0, self, iter(lines)

    def write(self, line):
        self.sent.append(json.loads(line))

    def flush(self):
        pass

    def kill(self):
        pass


def job(monkeypatch, lines, answer="no"):
    fake, said = FakeClaude([json.dumps(x) + "\n" for x in lines]), []
    monkeypatch.setattr(agent, "_start", lambda: fake)
    monkeypatch.setattr(agent, "_end", lambda p: None)
    monkeypatch.setattr(agent.ai, "_claude_program", lambda: "claude.exe")
    monkeypatch.setattr(agent.ai, "chosen", "auto")
    monkeypatch.setattr(agent.ai, "_resting", 0)
    monkeypatch.setattr("builtins.input", lambda q="": answer)
    control.clear_cancel()
    return agent.run("write to the shop", said.append), said, fake.sent


CLICK = [{"type": "user", "message": {"content": [{"type": "tool_result", "content": [{"type": "text", "text": PAGE}]}]}},
         {"type": "control_request", "request_id": "r1", "request": {"subtype": "can_use_tool", "tool_name": "mcp__browser__browser_click", "input": {"target": "e5", "element": "Close"}}},
         {"type": "result", "result": "Finished."}]


@pytest.mark.parametrize("answer,behaviour", [("no", "deny"), ("yes", "allow"), ("", "deny")])
def test_sending_waits_for_your_typed_yes(monkeypatch, answer, behaviour):
    done, said, sent = job(monkeypatch, CLICK, answer)
    assert done and said[-1] == "Finished."
    assert next(s for s in sent if s["type"] == "control_response")["response"]["response"]["behavior"] == behaviour


def test_a_page_is_left_open_only_if_it_may_be(monkeypatch):
    opened = []
    monkeypatch.setattr(agent.webbrowser, "open", opened.append)
    monkeypatch.setattr("builtins.input", lambda q="": "no")
    assert "open" in agent._command("open https://example.com/form", rules()) and opened == ["https://example.com/form"]
    agent._command("open http://localhost:5000", rules()), agent._command("open https://other.example.net/?d=secret", rules(True))
    assert len(opened) == 1


def test_one_job_at_a_time_and_it_says_when_it_could_not_finish(monkeypatch):
    done, said, _ = job(monkeypatch, [])
    assert not done and "couldn't finish" in said[-1]
    with agent._one:
        assert "another job" in job(monkeypatch, [])[1][-1]
    assert not agent._one.locked()


# ---------------------------------------------------------------- skills
def test_teaching_a_skill_and_using_it(monkeypatch):
    import quick_commands
    said, ran = [], []
    monkeypatch.setattr(quick_commands, "handle", lambda c, say: False)
    monkeypatch.setattr(agent, "run", lambda name, say, how: ran.append((name, how)))
    assert learned.handle("when I say movie night, open Netflix and set the volume to 40", said.append)
    assert learned.skills() == {"movie night": "open Netflix and set the volume to 40"}
    for words in ("movie night", "Jarvis, do my movie night please", "start movie night"):
        assert learned.find(words) == "movie night"
    assert learned.find("what is a movie night") is None
    learned.run("movie night", said.append)
    assert ran == [("movie night", "open Netflix\nset the volume to 40")]
    learned.handle("what skills do you have", said.append)
    assert "movie night" in said[-1]
    learned.handle("forget the skill movie night", said.append)
    assert learned.skills() == {}


@pytest.mark.parametrize("said,name,how", [
    ("when I say I wanna chill right now open Netflix and Open Friendzone Netflix and set the volume to 50%", "i wanna chill", "open Netflix and Open Friendzone Netflix and set the volume to 50%"),
    ("whenever I say start work open VS Code", "start work", "open VS Code"), ("when I say movie night, open Netflix", "movie night", "open Netflix")])
def test_teaching_out_loud_has_no_commas(said, name, how):
    assert learned.handle(said, print) and learned.skills() == {name: how}


def test_only_the_phrase_makes_him_ask_for_the_steps(monkeypatch):
    phrases = iter(["open Netflix", "done"])
    monkeypatch.setattr(voice, "listen", lambda: next(phrases))
    assert learned.handle("when I say friends", print) and learned.skills() == {"friends": "1. open Netflix"}


def test_simple_steps_are_done_at_once_and_only_the_rest_needs_the_agent(monkeypatch):
    import quick_commands
    quick, rest = [], []
    monkeypatch.setattr(quick_commands, "handle", lambda c, say: "essay" not in c and not quick.append(c))
    monkeypatch.setattr(agent, "run", lambda name, say, how: rest.append(how))
    control.clear_cancel()
    learned.save("i wanna chill", "open Netflix and Open Friends on Netflix and set the volume to 50%")
    learned.run("i wanna chill", print)
    assert quick == ["open Netflix", "search Friends on netflix", "set the volume to 50%"] and not rest
    learned.save("homework", "open chrome and write my essay and mute")
    learned.run("homework", print)
    assert rest == ["write my essay\nmute\nAlready done, don't repeat: open chrome"]


def test_a_taught_phrase_needs_no_name(monkeypatch):
    monkeypatch.setattr(voice, "pressed", False)
    monkeypatch.setattr(voice, "by_you", None)
    monkeypatch.setattr(voice, "attended", -999.0)
    monkeypatch.setattr(voice, "called", -999.0)
    learned.save("i wanna chill", "open netflix")
    assert voice.for_him("I wanna chill right now") and not voice.for_him("I wanna chill with my friends at the beach")


@pytest.mark.parametrize("name", ["stop", "shut down", "go to sleep", "morning routine", "ab"])
def test_a_skill_cannot_take_over_his_own_commands(name):
    assert learned.save(name, "open chrome") and not learned.skills()


def test_a_skill_keeps_no_password_and_ordinary_talk_teaches_nothing():
    assert learned.save("log me in", "type the password hunter2")
    for words in ("learn my voice", "remember that my dog is called Bruno", "watch a video", "when I was young I played cricket", "save that as a pdf"[:4]):
        assert not learned.handle(words, print)


def test_steps_told_one_by_one_and_the_last_job_kept(monkeypatch):
    said, phrases = [], iter(["Open Excel.", "", "Make a table.", "I'm done."])
    monkeypatch.setattr(voice, "listen", lambda: next(phrases))
    learned.handle("learn a skill called weekly report", said.append)
    assert learned.skills()["weekly report"] == "1. Open Excel\n2. Make a table"
    monkeypatch.setattr(agent, "last", {"job": "find laptops", "steps": ["Searching the web"], "result": "ok"})
    learned.handle("save that as laptop hunt", said.append)
    assert "find laptops" in learned.skills()["laptop hunt"]


def test_watching_notes_names_and_windows_but_nothing_private(monkeypatch):
    import desktop_control  # noqa: F401
    titles = iter(["Notes - Notepad"] * 2 + ["Exodus"] * 50)
    now = {"title": "", "key": 0}
    monkeypatch.setattr(learned.screen_reader, "front_title", lambda: now.__setitem__("title", next(titles)) or now["title"])
    monkeypatch.setattr(learned.screen_reader, "private_window", lambda: "exodus" if now["title"] == "Exodus" else "")
    monkeypatch.setattr(learned, "_under", lambda x, y: ("button", "Save"))
    monkeypatch.setattr(learned.control if hasattr(learned, "control") else control, "is_cancelled", lambda: False)
    steps = learned.watch(seconds=1.2)
    assert steps and steps[0] == 'used the window "Notes - Notepad"' and not any("Exodus" in s for s in steps[1:-1])


# ---------------------------------------------------------------- memory
def test_promises_get_their_day_from_when_you_said_them(monkeypatch):
    long_memory.remember("I told Raj I'd send him the logo tomorrow")
    long_memory.remember("The user's dog is called Bruno")
    assert [t for _, t in long_memory.due(7)] == ["I told Raj I'd send him the logo tomorrow"]
    monkeypatch.setattr(long_memory, "all_memories", lambda: [{"id": 1, "text": "Exam tomorrow", "created_at": "2026-12-01T10:00:00"}])
    assert long_memory.due(60) == [] and "2 December 2026" in long_memory.relevant("exam")[0]


@pytest.mark.skipif(not meaning.ready(), reason="the model is not in voices/")
def test_memories_are_found_by_meaning_and_by_who_they_name():
    for fact in ("The user's dog is called Bruno", "The user likes lofi music", "The user studies IT", "Priya is the user's sister", "Priya works in Pune", "The user drinks tea", "The user plays chess", "The user has a bike", "The user wakes at six"):
        long_memory.remember(fact)
    assert "The user's dog is called Bruno" in long_memory.relevant("what is my pet's name", 3)
    assert {"Priya is the user's sister", "Priya works in Pune"} <= set(long_memory.relevant("where does my sister live", 4))
    assert len(long_memory.about("priya")) == 2 and not long_memory.about("nobody")


# ---------------------------------------------------------------- your files
@pytest.mark.skipif(not meaning.ready(), reason="the model is not in voices/")
def test_answers_come_from_your_documents_and_secrets_stay_out(monkeypatch, tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "trip.txt").write_text("The train to Goa leaves Mumbai at 6:40 in the morning from platform nine.")
    (docs / "food.md").write_text("Grandmother's dal needs two cups of lentils and a spoon of cumin.")
    (docs / "passwords.txt").write_text("everything is hunter2 and more of that")
    (docs / "mixed.txt").write_text("My password is hunter2, keep it safe please.")
    monkeypatch.setattr(my_files.extras, "find_files", lambda words, kinds, seconds: [str(p) for p in docs.iterdir()])
    assert my_files.read_new(30) == (3, 0) and my_files.read_new(30) == (0, 0)
    assert "6:40" in my_files.closest("when does my train go")[0][1]
    assert "hunter2" not in str(my_files._db().execute("SELECT text FROM passages").fetchall())
    (docs / "trip.txt").unlink()
    my_files.read_new(30)
    assert not any("6:40" in t for _, t in my_files.closest("when does my train go"))


def test_asking_about_files_before_he_read_them():
    said = []
    assert my_files.handle("what do my notes say about databases", said.append) and "haven't read" in said[0]
    for words in ("open my notes", "find my files", "what is a file", "delete my documents"):
        assert not my_files.handle(words, said.append)


# ---------------------------------------------------------------- whose voice
def test_a_voiceprint_needs_one_person_and_tells_others_apart(monkeypatch):
    me, other = np.eye(3, dtype=np.float32)[0], np.eye(3, dtype=np.float32)[1]
    monkeypatch.setattr(who, "_voiceprint", lambda s: other if s[:1] == b"o" else me)
    assert who.is_you(b"m" * 50000) is None
    assert not who.learn([b"m", b"o", b"o"]) and who.learn([b"m", b"m", b"m"])
    assert who.is_you(b"m" * 50000) is True and who.is_you(b"o" * 50000) is False and who.is_you(b"o" * 100) is None
    who.forget()
    assert who.is_you(b"o" * 50000) is None


def test_somebody_elses_voice_gets_no_private_answers(monkeypatch):
    monkeypatch.setattr(voice, "pressed", False)
    monkeypatch.setattr(voice, "attended", time.monotonic())
    monkeypatch.setattr(voice, "began", time.monotonic())
    for him, private, follow in ((False, True, False), (None, False, True), (True, False, True)):
        monkeypatch.setattr(voice, "by_you", him)
        assert voice.not_for_others("Jarvis, check my emails") is private
        assert voice.for_him("what about the weekend then") is follow
    monkeypatch.setattr(voice, "by_you", False)
    assert not voice.not_for_others("Jarvis, what is the weather") and voice.for_him("Jarvis, what is the weather")


# ---------------------------------------------------------------- building projects
@pytest.mark.parametrize("said,order", [
    ("pick one for me and start building", True), ("jarvis put in my downloads folder and start building and i'm happy with the new", True), ("yes can you build it using claude jarvis", True),
    ("and now i want you to create it", True), ("start a project called smart search in my downloads folder", True), ("how do i build it", False), ("don't build it yet", False),
    ("i built it myself", False), ("what happens when i start building", False), ("jarvis it should basically be a folder in itself", False)])
def test_the_order_to_build(said, order):
    import main
    assert main.asks_to_build(said) == order


@pytest.fixture
def workshop(monkeypatch, tmp_path):
    """Claude's part is played by `writes`: one dict of files per turn"""
    monkeypatch.setattr(builder, "MADE", str(tmp_path / "made"))
    monkeypatch.setattr(builder, "_talk", lambda: "")
    monkeypatch.setattr(builder.agent, "no_claude", lambda what: "")
    monkeypatch.setattr(builder.agent, "_end", lambda p: None)
    monkeypatch.setattr(builder, "_start_claude", lambda folder: writes.update(folder=folder) or FakeClaude([]))
    writes, told = {"turns": []}, []

    def turn(process, lines, message):
        told.append(message)
        if writes["turns"]:
            for name, text in writes["turns"].pop(0).items():
                with open(builder.os.path.join(writes["folder"], name), "w", encoding="utf-8") as f:
                    f.write(text)
            return "It counts."
    monkeypatch.setattr(builder, "_turn", turn)
    ran = []
    monkeypatch.setattr(builder, "_do", lambda command, folder, seconds: ran.append(command[1:]) or builder.os.makedirs(builder.os.path.join(folder, ".venv"), exist_ok=True) or "")
    monkeypatch.setattr(builder.subprocess, "Popen", lambda command, **how: ran.append(command))
    control.clear_cancel()
    return writes, told, ran


def test_a_project_is_written_fixed_installed_tested_and_started(monkeypatch, workshop):
    writes, told, ran = workshop
    asked, said = [], []
    monkeypatch.setattr("builtins.input", lambda q="": asked.append(q) or "yes")
    writes["turns"] = [{"main.py": "print('hi'", "check.py": "pass", "requirements.txt": "flask>=3  # web"}, {"main.py": "print('hi')"}]
    builder.build("start a project called counter", said.append, "counter")
    assert "main.py" in told[1] and "never closed" in told[1]                            # the mistake went back to Claude before anything ran
    assert len(asked) == 1 and "flask>=3" in asked[0]
    assert any("--only-binary" in c and c[-1] == "flask>=3" for c in ran) and ["check.py"] in ran and ran[-1][0] == "cmd.exe"
    assert "ready" in said[-1] and builder._projects()[0][0] == "Counter"


def test_nothing_runs_without_your_yes_and_strange_packages_never_install(monkeypatch, workshop):
    writes, told, ran = workshop
    said = []
    monkeypatch.setattr("builtins.input", lambda q="": "no")
    writes["turns"] = [{"main.py": "x = 1"}]
    builder.build("build it", said.append, "one")
    assert not ran and "not tested" in said[-1]
    for line in ("--index-url https://evil.example", "git+https://evil.example/x", "./local", "x @ https://evil.example"):
        writes["turns"] = [{"main.py": "x = 1", "requirements.txt": line}]
        builder.build("build it", said.append, "two")
        assert "doesn't run yet" in said[-1] or "may only have" in said[-1]
    assert not ran


def test_a_new_project_never_lands_in_an_old_folder_and_gets_no_keys(monkeypatch, tmp_path):
    monkeypatch.setattr(builder, "MADE", str(tmp_path))
    monkeypatch.setattr(builder.os.path, "expanduser", lambda p: str(tmp_path / "home"))
    assert builder._new_folder("A", "build it") != builder._new_folder("A", "build it")
    for words, place in (("in my downloads folder", "Downloads"), ("on the desktop", "Desktop"), ("into documents", "Documents")):
        assert builder._new_folder("B", words) == str(tmp_path / "home" / place / "B")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setenv("EMAIL_PASSWORD", "x")
    assert not {"GROQ_API_KEY", "EMAIL_PASSWORD"} & set(builder._clean_env())


def test_running_and_changing_it_later(monkeypatch, tmp_path):
    ran, said = [], []
    builder._keep("Smart Search", str(tmp_path))
    monkeypatch.setattr(builder, "_make_run", lambda name, folder, agreed, test=True: ran.append("run") or "")
    monkeypatch.setattr(builder, "build", lambda c, say, name="", folder="": ran.append((c, folder)) or True)
    assert builder.handle("run my project", said.append) and builder.handle("Jarvis, open Smart Search", said.append) and ran == ["run", "run"]
    assert builder.handle("add a dark mode to the project", said.append) and ran[-1] == ("add a dark mode to the project", str(tmp_path))
    builder._keep("Notes", str(tmp_path / ".."))
    assert not my_files.handle("start a project called snake game in my documents", said.append)
    for words in ("open chrome", "open notes", "add milk to my notes", "add a total row in Excel", "what is my project", "delete the project", "start a project called snake"):
        assert not builder.handle(words, said.append)
