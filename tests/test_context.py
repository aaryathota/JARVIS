"""What he remembers and doesn't do unasked. Most sentences here are ones he really got wrong. Nothing opens, types, or uses the network."""
import os
import sys
import time
import types

import pytest

import checker
import clip_plan
import conversation_memory
import desktop_control as pc
import extras
import job_status
import quick_commands as qc
import recent
import tasks
import workflow_manager as flows
from companion import mood as moods
from companion.brain import fix_name, own_command


@pytest.fixture
def did(monkeypatch):
    log = []
    pc._set_index({"Notepad": "np"})
    for module in (recent.webbrowser, pc.webbrowser):
        monkeypatch.setattr(module, "open", lambda url, **k: log.append(("new tab", url)))
    monkeypatch.setattr(recent.os, "startfile", lambda p: log.append(("file", p)), raising=False)
    monkeypatch.setattr(recent.subprocess, "Popen", lambda a: log.append(("program", *a)))
    monkeypatch.setattr(pc, "navigate", lambda tab, url: log.append(("same tab", url)) or True)
    monkeypatch.setattr(pc, "keys", lambda *a, **k: log.append(("keys", a)))
    monkeypatch.setattr(qc, "_top_videos", lambda q: [{"id": "a1", "title": "One", "channel": "C"}, {"id": "b2", "title": "Two", "channel": "C"}])
    return log


@pytest.fixture
def main(monkeypatch):
    monkeypatch.setitem(sys.modules, "log_setup", types.SimpleNamespace(setup_logging=lambda name: None))
    import main
    return main


def say(text, heard=None):
    return qc.handle(text, heard.append if heard is not None else lambda t: None)


# ---------------------------------------------------------------- the same tab
def test_a_search_stays_in_the_youtube_tab_he_opened(did, monkeypatch):
    assert say("can you go to youtube")
    monkeypatch.setattr(pc, "browser_tab", lambda site: 7 if site == "youtube" else None)
    assert say("can you search up the best animated fight")
    assert say("search best animated fight on youtube")
    url = recent.SEARCH["youtube"]
    assert [d for d in did if "results" in d[1]] == [("same tab", url + "the+best+animated+fight"), ("same tab", url + "best+animated+fight")]
    assert say("play the second one") and did[-1] == ("same tab", "https://www.youtube.com/watch?v=b2")


def test_no_site_open_means_google_and_old_context_runs_out(did, monkeypatch):
    say("open youtube")
    monkeypatch.setattr(recent, "_site", ("youtube", time.monotonic() - recent.FRESH - 1))
    assert not say("look up how tall everest is")                                             # the AI just answers
    assert say("search for cheap flights") and did[-1] == ("new tab", recent.SEARCH["google"] + "cheap+flights")


@pytest.mark.parametrize("text", ["search my emails for the invoice", "search the files", "search it up", "find my keys", "play some music", "google maps to dadar"])
def test_not_a_web_search(did, text):
    recent.opened("youtube")
    assert not any("results" in d[1] for d in did) and not say(text)


@pytest.mark.parametrize("title,site,yes", [
    ("(3) lofi - YouTube - Google Chrome", "youtube", True), ("YouTube - Brave", "youtube", True), ("YouTube", "youtube", True),
    ("how to grow on youtube fast - Google Search - Google Chrome", "youtube", False), ("cats - Google Search - Opera", "google", True),
    ("Inbox - Gmail - Google Chrome", "google", False), ("YouTube Studio - Google Chrome", "youtube", False)])
def test_which_site_a_window_shows(title, site, yes):
    assert pc._is_on(title, site) == yes


# ---------------------------------------------------------------- what he made
@pytest.fixture
def made(monkeypatch, tmp_path):
    for age, name in ((90, "TheNailsOnOur"), (10, "CarShop")):
        folder = tmp_path / "made" / name
        folder.mkdir(parents=True)
        page = folder / "index.html"
        page.write_text("<p>" + "x" * 300, encoding="utf-8")
        os.utime(page, (time.time() - age,) * 2)
    monkeypatch.setattr(recent, "MADE", str(tmp_path / "made"))
    monkeypatch.setattr(recent, "REPORTS", str(tmp_path / "reports"))
    return tmp_path / "made"


@pytest.mark.parametrize("text,name", [
    ("open the project you just generated", "CarShop"), ("can you open the website you just created", "CarShop"), ("open the last website", "CarShop"),
    ("can you open the website from generated projects in your folder", "CarShop"), ("open the nails website", "TheNailsOnOur")])
def test_opens_what_he_made(did, made, text, name):
    assert say(text) and did == [("file", str(made / name / "index.html"))]


def test_it_doesnt_run_opens_it_again(did, made):
    say("open the project you just generated")
    heard = []
    assert say("doesn't run check again", heard) and len(did) == 2 and "CarShop" in heard[0]
    assert say("open the report you made", heard) and heard[-1] == "I haven't made a report yet."


def test_a_program_is_shown_but_never_started(did):
    recent.show("setup.exe", r"C:\x\setup.exe")
    assert did == [("program", "explorer.exe", "/select,", r"C:\x\setup.exe")]


# ---------------------------------------------------------------- nothing built unasked
@pytest.mark.parametrize("text,yes", [
    ("for the nails on our website", False), ("can you open the website you just created", False), ("what do you think of my website", False),
    ("how do i build a website", False), ("the project is due tomorrow", False), ("build me a website for my nail salon", True), ("hey jarvis, can you make a website", True),
    ("i want you to create a portfolio site", True), ("i need a website for my shop", True), ("start a new project", True)])
def test_builds_only_on_a_clear_order(main, text, yes):
    assert main.asks_to_build(text) == yes


@pytest.mark.parametrize("text,name", [("build me a website for my nail salon", "NailSalon"), ("make a website called Glow", "Glow"), ("create a website", "MyWebsite")])
def test_website_names(main, text, name):
    assert main.site_name(text) == name


def test_the_router_cannot_build_unasked(main, monkeypatch):
    monkeypatch.setattr(main, "ROUTER_AVAILABLE", True)
    monkeypatch.setattr(main.intent_router, "route", lambda c: dict(intent="website_builder", target=c, confidence=.9, action="", open_browser=True, hard=False, source="ai"))
    main.get_ai_intent("for the nails on our website")
    assert main._route.now["intent"] == "chat" and not main._route.now["open_browser"]


# ---------------------------------------------------------------- remembering the conversation
def test_he_remembers_what_was_said_and_can_do_it_again(main, monkeypatch):
    ran = []
    monkeypatch.setattr(main, "execute", lambda c: (ran.append(c), main.jarvis_events.emit("say", text="Opening YouTube.")))
    main.process_audio("open youtube")
    main.process_audio("do that again")
    assert ran == ["open youtube", "open youtube"]
    assert "User: open youtube\nJARVIS: Opening YouTube." in conversation_memory.just_said()
    monkeypatch.setattr(recent, "last_command", ("run today's plan", "daily_clips"))
    monkeypatch.setattr(main, "speak", lambda t: None)
    main.process_audio("do that again")
    assert len(ran) == 2                                                                      # never uploads twice


def test_old_talk_is_not_context():
    memory = conversation_memory.get_memory()
    memory.add_exchange("open youtube", "Opening it.")
    memory.history[-1]["timestamp"] = "2026-01-01T10:00:00"
    assert conversation_memory.just_said() == ""


# ---------------------------------------------------------------- agents and the robot himself
@pytest.mark.parametrize("text,name", [
    ("run my sub-agents", "agents"), ("stop the agents", "agents_home"), ("stop sub agents", "agents_home"), ("stop the subagents", "agents_home"), ("agents go back", "agents_home"),
    ("tell the agents to go home", "agents_home"), ("stop everything", "stop_all"), ("stop the short", "stop_short"), ("cancel the upload", "stop_short"),
    ("speak out to me", "aloud"), ("are you feeling playful", "feeling"), ("hello jarvis what are you doing", "status"), ("play tag", "play"),
    ("stop the music", None), ("play rock paper scissors", None), ("stop the timer", None)])
def test_robot_commands(text, name):
    assert own_command(text) == name


def test_misheard_name():
    assert fix_name("Javistock") == fix_name("Javis stop") == "Jarvis stop" and own_command("Javistock") == "stop"
    assert fix_name("buy some stock") == "buy some stock"


# ---------------------------------------------------------------- progress
@pytest.fixture
def job():
    job_status.start(1, "plan")
    yield
    job_status.finish()


def test_progress_rises_and_is_told(job):
    seen = []
    for name in job_status.STAGES:
        job_status.stage(name)
        seen.append(job_status.snapshot()["percent"])
    job_status.stage("uploading", .9)
    seen.append(job_status.snapshot()["percent"])
    assert seen == sorted(seen) and seen[0] < 5 and 90 < seen[-1] <= 99
    heard = []
    assert extras.handle("How long till the YouTube videos are uploaded", heard.append)
    assert "percent done" in heard[0] and "uploading it to youtube" in heard[0].lower()


def test_progress_without_a_job(monkeypatch):
    monkeypatch.setattr(clip_plan, "today_line", lambda: "not yet")
    heard = []
    for text in ("how's the short going", "is the video uploaded yet", "how long until the short is done", "show the progress", "what happened to the short"):
        assert extras.handle(text, heard.append), text
    assert set(heard) == {"not yet"}
    assert not extras._progress("", "how long is the video about cats on mars", heard.append) and not extras._progress("", "how long till dinner", heard.append)


# ---------------------------------------------------------------- Vera
def test_vera_sends_mistakes_back_once(monkeypatch):
    asked = []
    monkeypatch.setattr(checker, "_problems", lambda *a: ["2+2 is 4"])
    monkeypatch.setattr(checker.ai, "ask_ai", lambda p, *a, **k: asked.append(p) or "It is 4.")
    with_task = tasks.start("sum", lambda: checker.check("2+2?", "It is 5."), "chat") if hasattr(tasks, "start") else None
    assert checker.check("2+2?", "It is 5.") == ("It is 4.", ["2+2 is 4"]) and "2+2 is 4" in asked[0]
    assert with_task is None or with_task.intent != "check" or with_task.note == "Checking it"
    monkeypatch.setattr(checker, "_problems", lambda *a: None)                                # no AI to be reached: it still goes out
    assert checker.check("2+2?", "It is 5.") == ("It is 5.", None)


def test_vera_reads_only_json(monkeypatch):
    monkeypatch.undo()
    for said, found in (('{"mistakes": []}', []), ('Sure! {"mistakes": ["a", " "]}', ["a"]), ("looks good", None), (None, None), ('{"mistakes": "no"}', None)):
        monkeypatch.setattr(checker.ai, "ask_ai", lambda *a, **k: said)
        assert checker._problems("q", "w") == found


def test_vera_finds_broken_work(tmp_path):
    assert checker.broken_code("python", "print('a'") and not checker.broken_code("python", "print('a')") and not checker.broken_code("sql", "select (")
    page = tmp_path / "index.html"
    page.write_text('<link rel="stylesheet" href="style.css"><a href="https://a.b/c.html">x</a>' + " " * 200, encoding="utf-8")
    assert checker.broken_site(str(page)) == "it can't find style.css"
    (tmp_path / "style.css").write_text("a{}")
    assert checker.broken_site(str(page)) == ""


# ---------------------------------------------------------------- workflows
def test_ready_made_workflows(monkeypatch, tmp_path):
    monkeypatch.setattr(flows, "WORKFLOWS_FILE", str(tmp_path / "w.json"))
    w = flows.WorkflowManager()
    for text, name in (("run my morning routine", "morning_routine"), ("start study session", "study_session"), ("Jarvis, time for wind down", "wind_down"),
                       ("run wind down workflow", "wind_down"), ("how do i start a study session", None), ("run", None), ("take a break", "take_a_break")):
        assert w.find(text) == name, text
    del w.workflows["wind_down"]
    w.save_workflows()
    assert "wind_down" not in flows.WorkflowManager().workflows and "study_session" in flows.WorkflowManager().workflows


# ---------------------------------------------------------------- everyday helpers
def test_files_are_found_by_name(tmp_path, monkeypatch, did):
    for name in ("Physics Notes.pdf", "physics lab.docx", "~$physics.docx", "other.pdf"):
        (tmp_path / name).write_text("x")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "physics.pdf").write_text("x")
    assert [os.path.basename(p) for p in extras.find_files("physics", (".pdf",), [str(tmp_path)])] == ["Physics Notes.pdf"]
    import sending
    monkeypatch.setattr(sending, "_everything", lambda *a: [(str(tmp_path / n), False) for n in ("Physics Notes.pdf", "physics lab.docx", "other.pdf")])
    heard, asked = [], []
    monkeypatch.setattr("builtins.input", lambda q: asked.append(q) or ("no" if len(asked) == 1 else "yes"))
    assert extras.handle("find my physics pdf", heard.append) and asked == [] and did == [("file", str(tmp_path / "Physics Notes.pdf"))]      # only one fits
    assert extras.handle("find my physics file", heard.append) and len(asked) == 2 and len(did) == 2
    for text in ("find a good restaurant", "find the meaning of life"):
        assert not extras._files("", text, heard.append), text


def test_copied_secrets_stay_here(monkeypatch):
    import ai
    monkeypatch.setattr(ai, "ask_ai", lambda *a, **k: pytest.fail("sent to an AI"))
    monkeypatch.setattr(extras.clipboard, "text", lambda: "my password is hunter2")
    heard = []
    assert extras.handle("summarize what i copied", heard.append) and "password" in heard[0]


def test_typing_goes_to_your_window_only(monkeypatch):
    typed = []
    monkeypatch.setattr(pc, "type_text", typed.append)
    monkeypatch.setattr(pc, "front_is_his", lambda: False)
    assert extras.handle("type Hello Ravi, see you at 5", lambda t: None) and typed == ["Hello Ravi, see you at 5"]
    monkeypatch.setattr(pc, "front_is_his", lambda: True)
    assert extras.handle("type this", lambda t: None) is True and len(typed) == 1
    assert not extras._type("type of cheese", "", lambda t: None)


def test_focus_time(monkeypatch):
    started = []
    monkeypatch.setattr(extras.tasks, "thread", lambda work: started.append(work))
    heard = []
    assert extras.handle("focus for 50 minutes on studying", heard.append) and "50 minutes of focus on studying" in heard[0] and started
    assert extras.handle("how long is left", heard.append) and "50 min" in heard[1]
    assert extras.handle("stop focus", heard.append) and extras.focus["until"] == 0
    assert not extras.handle("how do i focus better", heard.append)


def test_games():
    heard = []
    assert extras.handle("flip a coin", heard.append) and heard[-1] in ("Heads!", "Tails!")
    assert extras.handle("let's play rock paper scissors", heard.append) and extras.handle("rock", heard.append)
    extras._offered[0] = -1000
    assert not extras.handle("paper", heard.append)


# ---------------------------------------------------------------- feelings
def test_feelings_follow_what_happens():
    now = [1000.0]
    mood = moods.Mood(clock=lambda: now[0])
    mood.feel("loved", 60)
    assert mood.feeling(hour=14) == "loved"
    now[0] += 61
    assert mood.feeling(hour=14) in ("playful", "content", "curious") and mood.feeling(hour=2) == "drowsy"
    now[0] += moods.BORED_AFTER
    assert mood.feeling(hour=14) == "bored"


def test_every_feeling_has_a_face_gestures_and_words():
    from companion.lines import LINES
    with open(os.path.join(os.path.dirname(recent.__file__), "companion", "web", "robot.js"), encoding="utf-8") as f:
        code = f.read()
    for name, gestures in moods.FEELINGS.items():
        assert f"\n  {name}: (" in code.split("const FEELINGS")[1].split("const STATES")[0], name
        assert LINES["feel_" + name] and all(f"\n  {g}: [" in code or f"\nGESTURES.{g} = [" in code for g in gestures), name
