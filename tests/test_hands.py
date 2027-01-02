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


def test_shapes_stay_on_the_paper():
    assert hands._lines({"line": [[0, 0], [500, -5]]}) == [(0, 0), (100, 0)]
    assert len(hands._lines({"oval": [50, 50, 10, 20]})) == 37 and hands._lines({"line": "x"}) == [] and hands._lines({"line": [[1, 1]]}) == []


def test_the_right_colour_is_picked():
    tools = {"color 1: black": 1, "dark red": 2, "red": 3, "black": 4}
    assert (hands._colour("red", tools), hands._colour("black", tools), hands._colour("pink", tools), hands._colour(None, tools)) == (3, 4, None, None)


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
    monkeypatch.setattr(ai, "_ask_claude", lambda prompt, wait=0: asked.append(wait) or json.dumps(claude) if claude else None)
    return asked


def test_claude_is_asked_when_groq_is_unsure_or_away(monkeypatch):
    clear = {"intent": "weather", "target": "Pune", "confidence": .9}
    for groq in ({"intent": "chat", "confidence": .5}, None):
        assert _router(monkeypatch, groq, clear) is not None and ir.route("pune outside how")["intent"] == "weather"
    asked = _router(monkeypatch, clear, {"intent": "chat", "confidence": 1})
    assert ir.route("weather in pune")["intent"] == "weather" and not asked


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
