"""Figma designs and PowerPoint: who gets which command, and what Claude may touch"""
import json
import types

import pytest

import ai
import control
import designer
import hands
import office

KEY, OTHER = "A" * 22, "B" * 22


@pytest.fixture
def desk(monkeypatch, tmp_path):
    """No browser, no Claude; what would be worked on ends up in the list"""
    monkeypatch.setattr(designer.db, "DB_PATH", str(tmp_path / "t.db"))
    done = []
    monkeypatch.setattr(designer, "work", lambda c, say, design=None: done.append((c, design and design[0])))
    monkeypatch.setattr(designer.webbrowser, "open", lambda url: done.append(url))
    return done


@pytest.mark.parametrize("said", ["design a landing page for a gym in Figma", "Jarvis, can you make me a mockup for a cafe in figma", "draw a login screen in figma", "I want a portfolio page in Figma"])
def test_a_new_design(desk, said):
    designer._keep("Iron Den", KEY)
    assert designer.handle(said, print) and len(desk) == 1 and desk[0][1] is None


@pytest.mark.parametrize("said,name", [("make the heading bigger in my design", "Iron Den"), ("change the green to blue in the figma design", "Iron Den"), ("add a pricing section to the design", "Iron Den"),
                                       ("make the button rounder in the Sunny Cafe figma file", "Sunny Cafe"), ("redesign the footer in figma", "Iron Den")])
def test_changes_go_to_the_right_design(desk, said, name):
    designer._keep("Sunny Cafe", OTHER)
    designer._keep("Iron Den", KEY)
    assert designer.handle(said, print) and desk[0][1] == name


@pytest.mark.parametrize("said", ["open figma", "design a website for my bakery", "what is figma", "draw a cat", "change the design of my website", "start design mode", "add a total row in Excel", "close figma"])
def test_what_is_not_for_figma(desk, said):
    designer._keep("Iron Den", KEY)
    assert not designer.handle(said, print) and not desk


def test_your_own_file_by_its_link_and_opening_the_last_design(desk):
    link = f"https://www.figma.com/design/{KEY}/My-Shop?node-id=1-2"
    assert not designer.handle(f"open {link}", print)
    assert designer.handle(f"make the title red {link}", print) and desk == [("make the title red", "My Shop")]
    designer._keep("My Shop", KEY)
    assert designer.handle("open my design", print) and desk[-1].endswith(KEY)
    said = []
    assert designer.handle("undo that in figma", said.append) and "version history" in said[0]


def test_with_his_design_in_front_the_next_change_needs_no_name(desk, monkeypatch):
    designer._keep("Iron Den", KEY)
    shown = [(1, "Iron Den – Figma - Google Chrome", "chrome")]
    monkeypatch.setattr(hands, "windows", lambda: shown)
    assert designer.handle("make the heading bigger", print) and desk == [("make the heading bigger", "Iron Den")]
    for said in ("make it bigger", "add milk to my shopping list", "make this window smaller", "make it half the screen"):
        assert not designer.handle(said, print), said
    shown[0] = (1, "Somebody's file – Figma", "chrome")
    assert not designer.handle("make the heading bigger", print)


@pytest.mark.parametrize("said,name", [("design a landing page for a gym called Iron Den in Figma", "Iron Den"), ("make a website mockup for a flower shop in figma with pink colours", "Flower Shop"),
                                       ("draw a login screen in figma", "Login Screen"), ("design something in figma", "Design")])
def test_names_of_designs(said, name):
    assert designer._title(said) == name


def test_claude_only_touches_the_file_of_the_job(monkeypatch, tmp_path):
    monkeypatch.setattr(designer.db, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(designer.webbrowser, "open", lambda url: None)
    draw, save = "mcp__figma__use_figma", "mcp__figma__save_file_version"
    rules = designer.Rules(KEY, "Iron Den")
    assert "version" in rules.check(draw, {"fileKey": KEY})                                 # nothing before it is saved
    assert rules.check(save, {"fileKey": OTHER}) and not rules.check(save, {"fileKey": KEY})
    assert not rules.check(draw, {"fileKey": KEY}) and rules.check(draw, {"fileKey": OTHER})
    assert rules.check("mcp__figma__create_new_file", {"editorType": "design"}) and rules.check("mcp__figma__generate_image", {}) and rules.check("Bash", {"command": "x"})
    assert [bool(rules.check(draw, {"fileKey": KEY})) for _ in range(designer.CALLS)] == [False] * (designer.CALLS - 1) + [True]
    new = designer.Rules(name="Cafe")
    assert new.check(draw, {"fileKey": KEY}) and not new.check("mcp__figma__create_new_file", {"editorType": "design"})
    new.saw(f'{{"file_key":"{OTHER}","file_url":"x"}}')
    new.saw(f'{{"file_key":"{KEY}"}}')                                                      # text in the file can't move him to another one
    assert new.key == OTHER and not new.check(draw, {"fileKey": OTHER}) and designer._designs() == [("Cafe", OTHER)]


class Claude:
    def __init__(self, lines):
        self.sent, self.stdin, self.stdout = [], self, iter(json.dumps(line) + "\n" for line in lines)

    def write(self, line):
        self.sent.append(json.loads(line))

    def flush(self):
        pass


def _figma(state):
    return {"type": "control_response", "response": {"request_id": "figma", "response": {"mcpServers": [{"name": "figma", "status": state}]}}}


def test_the_talk_with_claude(monkeypatch):
    control.clear_cancel()
    monkeypatch.setattr(designer.tasks, "step", lambda *a: None)
    ask = lambda n, key: {"type": "control_request", "request_id": n, "request": {"subtype": "can_use_tool", "tool_name": "mcp__figma__use_figma", "input": {"fileKey": key}}}
    rules = designer.Rules(KEY, "x")
    rules.saved = True
    claude = Claude([_figma("pending"), _figma("connected"), ask("a", KEY), ask("b", OTHER), {"type": "result", "result": "Done."}])
    assert designer._talk(claude, rules, "the job") == "Done."
    assert [m["message"]["content"] for m in claude.sent if m["type"] == "user"] == ["the job"]
    assert [m["response"]["response"]["behavior"] for m in claude.sent if m["type"] == "control_response"] == ["allow", "deny"]
    claude = Claude([_figma("needs-auth")])
    assert designer._talk(claude, rules, "the job") is None and "sign in" in ai.problem and not any(m["type"] == "user" for m in claude.sent)
    monkeypatch.setattr(ai, "problem", "")


# ---------------------------------------------------------------- PowerPoint
@pytest.mark.parametrize("said,mine", [
    ("make a presentation about solar power", True), ("create a 6 slide powerpoint on badminton", True), ("add a slide about costs after this one", True), ("make slide 3 shorter", True), ("delete slide 4", True),
    ("i need a pitch deck for my startup", True), ("make a presentation about my app", True), ("change the title on this slide to hello", True), ("move slide 5 to the start", True),
    ("open powerpoint", False), ("add a slideshow to my website", False), ("next slide", False), ("what is a good presentation", False), ("make a presentation in google slides", False)])
def test_slides_go_to_powerpoint(monkeypatch, said, mine):
    done = []
    monkeypatch.setattr(office, "work", lambda c, say, name="": done.append(office._which(c)))
    monkeypatch.setitem(office._last, "undo", None)
    assert office.handle(said, print) == mine and done == (["PowerPoint"] if mine else [])


@pytest.mark.parametrize("said,one", [("add a new slide about costs", True), ("make a slide about dogs", True), ("make a 5 slide presentation", False), ("create a new presentation", False), ("make a slide deck", False),
                                      ("make a slide show about dogs", False)])
def test_one_more_slide_is_not_a_new_presentation(said, one):
    assert bool(office._ONE_SLIDE.search(said)) == one


def test_readable_colours():
    assert office._contrast(0, 0xFFFFFF) == pytest.approx(21) and office._contrast(0xFFFFFF, 0xEEEEEE) < 2


def test_office_words_in_word_and_excel_stay_there():
    assert office._which("write a report in word about my presentation") == "Word" and office._which("make a budget sheet in excel") == "Excel"


def test_undo_goes_back_to_how_it_was_and_keeps_your_own_changes(monkeypatch):
    """PowerPoint counts several steps for one change of his"""
    steps = ["before", "half", "after"]
    bars = types.SimpleNamespace(GetEnabledMso=lambda name: len(steps) > 1, ExecuteMso=lambda name: steps.pop())
    deck = types.SimpleNamespace(Application=types.SimpleNamespace(CommandBars=bars))
    monkeypatch.setattr(office, "_deck_state", lambda d: steps[-1])
    office._undo_deck(deck, "before", "after")
    assert steps == ["before"]
    steps[:] = ["before", "after", "yours"]
    with pytest.raises(ValueError):
        office._undo_deck(deck, "before", "after")
    assert steps[-1] == "yours"
