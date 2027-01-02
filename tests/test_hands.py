"""His work on the screen. Nothing here moves the mouse, presses a key, opens a program or asks an AI."""
import builtins
import json
import os
import time

import pytest

import ai
import desktop_control as pc
import hands
import intent_router as ir
import recent
import smart_web
from companion.brain import own_command


@pytest.fixture
def screen(monkeypatch):
    """Notepad in front with a few controls; the log is what he did"""
    log = []
    controls = [("Search", "box", 10, 10), ("Send message", "button", 20, 20), ("Bold", "button", 30, 30)]
    monkeypatch.setattr(hands, "windows", lambda: [(7, "Chat", "chat"), (8, "Notes - Notepad", "notepad")])
    monkeypatch.setattr(hands, "find_window", lambda name: {"": 7, "notepad": 8, "chrome": 9}.get(name))
    monkeypatch.setattr(hands, "_controls", lambda hwnd: controls)
    monkeypatch.setattr(hands, "_focused", lambda: ("box", "Message", False, True))
    monkeypatch.setattr(hands, "_share", lambda hwnd: [0, 0, 50, 100])
    monkeypatch.setattr(hands, "place", lambda hwnd, spot: log.append((hwnd, spot)))
    monkeypatch.setattr(hands, "_write", lambda text, hwnd, pace=0: log.append(text))
    monkeypatch.setattr(hands._Mouse, "click", lambda self, x, y: log.append((x, y)))
    monkeypatch.setattr(pc, "_to_front", lambda hwnd: True)
    monkeypatch.setattr(pc, "keys", lambda combo, times=1: log.append(combo))
    monkeypatch.setattr(time, "sleep", lambda s: None)
    monkeypatch.setattr(builtins, "input", lambda q: log.append(q) or "no")
    return log


def _plans(monkeypatch, *plans):
    answers, asked = iter(plans), []
    monkeypatch.setattr(ai, "ask_ai", lambda prompt, room=0, hard=False: asked.append((prompt, hard)) or next(answers))
    return asked


@pytest.mark.parametrize("command,did", [
    ("minimize chrome", [(9, "minimize")]), ("maximise the notepad window", [(8, "maximize")]), ("put notepad on the left", [(8, "left")]),
    ("move chrome to the top right corner", [(9, "top right")]), ("put chrome and notepad side by side", [(9, "left"), (8, "right")])])
def test_windows_are_arranged_without_the_ai(screen, command, did):
    assert hands.handle(command, print) and screen == did


def test_a_window_that_is_not_open_is_left_to_the_ai(screen):
    assert not hands.handle("minimize photoshop", print) and not screen


def test_he_works_step_by_step_and_tries_again_after_a_failure(screen, monkeypatch):
    said = []
    asked = _plans(monkeypatch, json.dumps({"steps": [{"do": "click", "name": "Italic"}, {"do": "write", "text": "never"}], "finished": True}),
                   json.dumps({"steps": [{"do": "click", "name": "Search"}, {"do": "write", "text": "a\nb"}], "finished": True, "say": "Done."}))
    hands.work("search a b", said.append)
    assert screen == [(10, 10), "a b"] and said == ["Done."]           # no new line in a chat: it would send
    assert "FAILED: nothing called Italic" in asked[1][0]


@pytest.mark.parametrize("step", [{"do": "click", "name": "Send message"}, {"do": "key", "name": "enter"}])
def test_sending_needs_your_typed_yes(screen, monkeypatch, step):
    _plans(monkeypatch, json.dumps({"steps": [step], "finished": True}))
    hands.work("do it", lambda t: None)
    assert len(screen) == 1 and "yes/no" in screen[0]


def test_never_in_password_boxes_or_terminals(screen, monkeypatch):
    monkeypatch.setattr(hands, "_focused", lambda: ("box", "Password", True, True))
    with pytest.raises(hands.LetGo):
        hands._do({"do": "write", "text": "x"}, print)
    monkeypatch.setattr(hands, "windows", lambda: [(7, "PowerShell", "windowsterminal")])
    with pytest.raises(hands.LetGo):
        hands._do({"do": "click", "name": "Bold"}, print)
    assert not screen


def test_private_windows_are_not_described_to_the_ai(screen, monkeypatch):
    monkeypatch.setattr(hands, "windows", lambda: [(7, "My Bank - Balance 500", "chrome")])
    told = hands._prompt("click it", [])
    assert "Balance" not in told and "Send message" not in told


def test_the_other_ai_is_asked_when_the_first_answers_nonsense(monkeypatch):
    asked = _plans(monkeypatch, "I think you should", '{"steps": []}')
    assert hands._ask("?", "steps", 10) == {"steps": []} and [hard for _, hard in asked] == [False, True]


def test_a_note_is_kept_even_if_notepad_did_not_open(monkeypatch, tmp_path):
    monkeypatch.setattr(os.path, "expanduser", lambda p: str(tmp_path))
    monkeypatch.setattr(hands, "_open_file", lambda program, path: None)
    first, second = hands.note("milk", "To: buy?"), hands.note("eggs", "To: buy?")
    assert open(first).read() == "milk" and open(second).read() == "eggs" and first != second


def test_drawings_are_saved_only_when_you_ask(screen, monkeypatch):
    said, saved = [], []
    monkeypatch.setattr(hands, "draw", lambda what, say, onto=False: said.append(what))
    monkeypatch.setattr(hands, "save_drawing", lambda: saved.append(1) or "x.png")
    monkeypatch.setattr(hands, "drawing", (7, "a cat"))
    assert hands.handle("draw a cat in paint", said.append) and said == ["a cat", "There you go."] and not saved
    assert hands.handle("draw a cat and save it", said.append) and said[2] == "a cat" and saved == [1]
    assert hands.handle("save it", said.append) and hands.handle("save the drawing", said.append) and len(saved) == 3
    monkeypatch.setattr(hands, "drawing", (99, "a cat"))
    assert not hands.handle("save it", said.append)                    # something else is in front


def test_shapes_stay_on_the_paper():
    assert hands._lines({"line": [[0, 0], [500, -5]]}) == [(0, 0), (100, 0)]
    assert len(hands._lines({"oval": [50, 50, 10, 20]})) == 37 and hands._lines({"line": "x"}) == [] and hands._lines({"line": [[1, 1]]}) == []


@pytest.mark.parametrize("seen,stops", [([(0, 0), (0, 0), (100, 0)], False), ([(0, 0), (500, 0), (600, 0), (600, 0)], True)])
def test_a_slow_pointer_is_not_your_hand(screen, monkeypatch, seen, stops):
    places = iter(seen + [(100, 0)] * 9)
    monkeypatch.setattr(hands._Mouse, "where", lambda self: next(places))
    monkeypatch.setattr(hands.ctypes.windll.user32, "mouse_event", lambda *a: None)
    mouse = hands._Mouse()
    if stops:
        with pytest.raises(hands.LetGo):
            mouse.go(100, 0, .02)
    else:
        mouse.go(100, 0, .01)
        mouse.go(100, 0, .01)


def test_a_window_that_pops_up_is_pushed_back_once(screen, monkeypatch):
    monkeypatch.setattr(hands, "_in_front", lambda hwnd: False)
    front = hands._Front(7)
    front.check()
    with pytest.raises(hands.LetGo):
        front.check()


def test_his_own_windows_step_aside_while_he_works(monkeypatch):
    told = []
    monkeypatch.setattr(hands.jarvis_events, "emit", lambda kind, **data: told.append(data["on"]))
    monkeypatch.setattr(time, "sleep", lambda s: None)
    with pytest.raises(hands.LetGo), hands._at_work(), hands._at_work():
        raise hands.LetGo("x")
    assert told == [True, False] and not hands.jarvis_events.hands


def test_the_right_colour_is_picked():
    tools = {"color 1: black": 1, "dark red": 2, "red": 3, "black": 4}
    assert (hands._colour("red", tools), hands._colour("black", tools), hands._colour("pink", tools), hands._colour(None, tools)) == (3, 4, None, None)
    assert hands._colour("blue", {"blue-gray": 1, "indigo": 2}) == 2


# ---------------------------------------------------------------- typed searches
@pytest.fixture
def box(screen, monkeypatch):
    monkeypatch.setattr(hands, "BOXES", {"google": "https://www.google.com"})
    monkeypatch.setattr(pc, "browser_tab", lambda site: 5)
    monkeypatch.setattr(pc, "type_text", screen.append)
    monkeypatch.setattr(hands, "_in_front", lambda hwnd: True)
    monkeypatch.setattr(hands, "_focused", lambda: ("box", "Search", False, True))
    monkeypatch.setattr(hands, "_typed", lambda: "cheap flights")
    return screen


def test_a_search_is_typed_into_the_box(box):
    assert hands.type_search("cheap flights", "google") and box == ["ctrl+a", "cheap flights", "enter"]


def test_he_clicks_the_search_box_first(box, monkeypatch):
    focus = iter([("", "Page", False, True), ("box", "Search", False, True)])
    monkeypatch.setattr(hands, "_focused", lambda: next(focus))
    monkeypatch.setattr(hands, "_controls", lambda hwnd: [("Address and search bar", "box", 1, 1), ("Search", "box", 10, 10)])
    assert hands.type_search("cheap flights", "google") and box == [(10, 10), "ctrl+a", "cheap flights", "enter"]


def test_a_search_that_went_wrong_opens_the_results(box, monkeypatch):
    opened = []
    monkeypatch.setattr(recent, "go", lambda url, name="": opened.append(url))
    monkeypatch.setattr(recent.tasks, "thread", lambda work: work())
    monkeypatch.setattr(hands, "_typed", lambda: "cheap fli")
    recent.search("cheap flights", "google")
    assert opened == ["https://www.google.com/search?q=cheap+flights"] and "enter" not in box
    monkeypatch.setattr(hands, "_focused", lambda: ("box", "Add a comment", False, True))       # your half-written comment stays
    box.clear()
    recent.search("cheap flights", "google")
    assert len(opened) == 2 and not box


# ---------------------------------------------------------------- understanding
@pytest.mark.parametrize("text", ["Go to sleep Jarvis", "jarvis go to sleep now please", "you can sleep now", "take a rest", "go back to sleep", "sleep", "get some rest jarvis"])
def test_he_sleeps_when_you_ask(text):
    assert own_command(text) == "sleep"


@pytest.mark.parametrize("text", ["how much sleep do I need", "remind me to sleep", "play sleep music", "the rest of the story"])
def test_talking_about_sleep_is_not_an_order(text):
    assert own_command(text) != "sleep"


def _router(monkeypatch, groq, claude=None):
    asked = []
    ir._cache.clear()
    monkeypatch.setattr(ir, "_call_groq", lambda prompt: groq)
    monkeypatch.setattr(ai, "uses_claude", lambda hard=False: True)
    monkeypatch.setattr(ai, "_ask_claude", lambda prompt, wait=0, quick=False: asked.append(wait) or json.dumps(claude) if claude else None)
    return asked


def test_claude_is_asked_when_groq_is_unsure_or_away(monkeypatch):
    clear = {"intent": "weather", "target": "Pune", "confidence": .9}
    for groq in ({"intent": "chat", "confidence": .5}, None):
        assert _router(monkeypatch, groq, clear) is not None and ir.route("pune outside how")["intent"] == "weather"
    asked = _router(monkeypatch, clear, {"intent": "chat", "confidence": 1})
    assert ir.route("weather in pune")["intent"] == "weather" and not asked


def test_without_his_name_he_rather_stays_quiet(monkeypatch):
    task = ir.tasks.Task("x")
    task.followup = True
    monkeypatch.setattr(ir.tasks, "current", lambda: task)
    for groq in ({"intent": "ignore", "confidence": .6}, {"intent": "chat", "confidence": .6}):
        _router(monkeypatch, groq)
        assert ir.route("so the solution that they pay")["intent"] == "ignore"


def test_robot_orders_in_other_words(monkeypatch):
    _router(monkeypatch, {"intent": "robot", "target": "tag", "confidence": .9})
    assert ir.to_intent_data(ir.route("let's play hide and seek"), "x")["target"] == "tag"
    _router(monkeypatch, {"intent": "robot", "target": "shut_down", "confidence": .9})
    assert ir.route("disappear")["intent"] == "chat"


def test_a_company_website_is_looked_up(monkeypatch):
    import deep_research
    monkeypatch.setattr(smart_web, "ask_ai", lambda *a, **k: '{"name": "Acme Motors"}')
    monkeypatch.setattr(deep_research, "_search", lambda words: [{"url": "https://www.linkedin.com/acme", "title": "Acme Motors", "about": ""},
                                                                 {"url": "https://www.acmemotors.in/home", "title": "Home", "about": ""}])
    assert smart_web._where("open acme motors")[1] == "https://acmemotors.in"


def test_the_website_means_what_he_just_searched(monkeypatch):
    monkeypatch.setattr(recent, "go", lambda url, name="": None)
    monkeypatch.setattr(smart_web, "_find", lambda name: "https://" + name.replace(" ", "") + ".com")
    recent.search("acme motors", "google")
    assert smart_web._where("can you open the website") == ("", "https://acmemotors.com", "")


def test_near_me_drops_a_misheard_start(monkeypatch):
    import quick_commands as qc
    said, opened = [], []
    monkeypatch.setattr(qc.webbrowser, "open", opened.append)
    qc.handle("can you possess me the best asian restaurant near me", said.append)
    assert said == ["Here are best asian restaurant options near you."]


def test_storage_and_reading_a_screenshot(monkeypatch):
    import quick_commands as qc
    import screen_reader
    said = []
    monkeypatch.setattr(qc.system_stats, "get_disk_stats", lambda: {"free_gb": 120.4, "total_gb": 475})
    assert qc.handle("how much storage is left", said.append) and said == ["120 gigabytes are free, out of 475."]
    assert screen_reader.wants("take a screenshot and read it") and not screen_reader.wants("take a screenshot")


def test_weather_for_another_day(monkeypatch):
    import types

    import actions
    days = {"time": ["2027-01-02", "2027-01-03"], "weather_code": [0, 61], "temperature_2m_min": [18, 17.4], "temperature_2m_max": [31, 30.2], "precipitation_probability_max": [0, 20]}
    answers = iter([{"results": [{"latitude": 1, "longitude": 1, "name": "Pune"}]}, {"current": {}, "daily": days}])
    monkeypatch.setattr(actions.requests, "get", lambda *a, **k: types.SimpleNamespace(raise_for_status=lambda: None, json=lambda found=next(answers): found))
    told = actions.get_weather("Pune", 1)
    assert told.startswith("In Pune tomorrow: 17 to 30 degrees") and "20 percent" in told
    assert [actions.days_ahead(c) for c in ("weather in pune", "and tomorrow", "the day after tomorrow")] == [0, 1, 2]


def test_a_part_of_a_company_is_not_its_website(monkeypatch):
    import deep_research
    monkeypatch.setattr(deep_research, "_search", lambda words: [{"url": "https://trucks.acmemotors.com/x", "title": "", "about": ""}])
    assert smart_web._find("Acme Motors") == "https://acmemotors.com"


def test_how_the_channel_is_doing(monkeypatch):
    import types

    import clip_plan
    import youtube_uploader
    monkeypatch.setattr(youtube_uploader, "YouTubeUploader", lambda interactive=True: types.SimpleNamespace(youtube=1))
    monkeypatch.setattr(clip_plan, "_posts", lambda: [{"video_id": "a", "title": "A"}, {"video_id": "b", "title": "B"}])
    monkeypatch.setattr(clip_plan, "refresh_stats", lambda youtube: {"a": {"views": 10, "likes": 1}, "b": {"views": 30, "likes": 2}})
    import quick_commands as qc
    said = []
    qc.handle("how is my channel doing", said.append)
    assert said == ["Your 2 plan Shorts have 40 views and 3 likes in total. The best one is B, with 30 views."]


def test_and_tomorrow_keeps_the_place(monkeypatch):
    import main
    asked = []
    monkeypatch.setenv("JARVIS_SILENT", "1")
    monkeypatch.setattr(main, "get_weather", lambda place, days=0: asked.append((place, days)) or "Sunny.")
    monkeypatch.setattr(main, "speak_and_ui", lambda *a, **k: None)
    places = iter(["Pune", "", ""])
    monkeypatch.setattr(ir, "route", lambda c: {"intent": "weather", "target": next(places), "confidence": .95, "open_browser": False, "video_format": "", "quick_reply": "", "source": "ai"})
    for c in ("what's the weather in pune", "and what about tomorrow", "what's the weather"):
        main.execute(c)
    assert asked[:2] == [("Pune", 0), ("Pune", 1)] and asked[2][0] != "Pune"


def test_windows_side_by_side(monkeypatch):
    """The sentences that went wrong on 2 January"""
    found, done, opened = {"": 1, "claude": 2, "chrome": 3, "notepad": 4}, [], []
    monkeypatch.setattr(hands, "find_window", lambda name: found.get(name))
    monkeypatch.setattr(hands, "pair", lambda a, b: done.append((a, b)))
    monkeypatch.setattr(hands.pc, "open_things", lambda name: opened.append(name) or [])
    for c in ("lets multitask minimize this particular tab and open my claude next to it", "no i mean resize this tab particularly and open cloud right next to it",
              "put claude next to this window", "open claude beside it", "this window and claude side by side", "split the screen with claude"):
        assert hands.handle(c, print), c
    assert done == [(1, 2)] * 6 and not opened
    hands.handle("put chrome and notepad side by side", print)
    assert done[-1] == (3, 4)
    said = []
    assert hands.handle("open photoshop next to it", said.append) and "photoshop" in said[0]
    assert not hands.handle("what is next to the gateway of india", print) and not hands.handle("put milk on my list", print)


def test_bigger_smaller_and_back(monkeypatch):
    where, done = {1: [0, 0, 50, 100]}, []
    monkeypatch.setattr(hands, "find_window", lambda name: 1 if name in ("", "chrome") else None)
    monkeypatch.setattr(hands, "_share", lambda h: where[h])
    monkeypatch.setattr(hands, "place", lambda h, spot: done.append(spot))
    for c in ("make this wider", "make chrome a bit smaller", "resize this window to half the screen", "make it 70 percent", "minimize", "maximize this tab"):
        assert hands.handle(c, print), c
    assert done == [[0, 0, 65.0, 100], [5.0, 10.0, 40.0, 80.0], [0, 0, 50, 100], [0, 0, 70, 100], "minimize", "maximize"]
    for how in hands._SIZE:
        x, y, w, h = hands._resized([60, 0, 40, 100], how)
        assert x >= 0 and y >= 0 and x + w <= 100 and y + h <= 100


def test_a_lone_word_without_his_name_is_ignored(monkeypatch):
    import types
    monkeypatch.setattr(ir.tasks, "current", lambda: types.SimpleNamespace(followup=True, intent=""))
    monkeypatch.setattr(ir, "_ask", lambda *a, **k: '{"intent": "open_website", "target": "cloud", "confidence": 0.7}', raising=False)
    import ai
    monkeypatch.setattr(ai, "ask", lambda *a, **k: '{"intent": "open_website", "target": "cloud", "confidence": 0.7}', raising=False)
    assert ir.route("cloud")["intent"] == "ignore"
