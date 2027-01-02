"""What went wrong in the log of 2 January 2027"""
import pytest

import designer
import hands
import learned
import long_memory
import office
import quick_commands
import skills
import voice


@pytest.fixture
def memory(monkeypatch, tmp_path):
    import db
    for place in (db, long_memory):
        if hasattr(place, "DB_PATH"):
            monkeypatch.setattr(place, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(long_memory, "_ready", False)
    monkeypatch.setattr(long_memory, "_import_old_note", lambda: None)
    said = []
    return said


@pytest.mark.parametrize("said,what", [
    ("hey jarvis i want to full ui design map of our car website on my paint or microsoft word", "full ui design map of our car website"),
    ("i want you to sketch me 3 frames of a car website inspos on paint or microsoft word", "3 frames of a car website inspos"),
    ("design a landing page for a gym in Microsoft Paint", "a landing page for a gym"), ("Jarvis, draw a cat on Paint please", "a cat")])
def test_paint_means_paint(monkeypatch, said, what):
    drawn = []
    monkeypatch.setattr(hands, "_draw_for", lambda say, what, **k: drawn.append(what) or True)
    assert hands.said_app(said, print) and drawn == [what]


def test_a_design_in_word_is_made_in_word_and_other_orders_are_left_alone(monkeypatch):
    made = []
    monkeypatch.setattr(office, "work", lambda c, say: made.append(c))
    monkeypatch.setattr(hands, "_draw_for", lambda *a, **k: made.append("drawn"))
    assert hands.said_app("design a menu for my cafe in word", print) and len(made) == 1
    for said in ("find 5 laptops and put them in excel", "make a budget in excel", "what can I do in paint", "open paint", "fill the sky with blue in paint", "design a login screen in figma", "build me a website"):
        assert not hands.said_app(said, print), said
    assert len(made) == 1


def test_another_design_is_never_changed_by_a_new_wish(monkeypatch):
    done = []
    monkeypatch.setattr(designer, "_designs", lambda: [("Sidecourt", "A" * 22)])
    monkeypatch.setattr(designer, "work", lambda c, say, design=None: done.append(design and design[0]))
    for said in ("i want a full ui design map of our car website", "make it more colourful", "give Sidecourt a darker footer"):
        designer.order(said, print)
    assert done == [None, "Sidecourt", "Sidecourt"]


@pytest.mark.parametrize("said,name,how", [
    ("whenever I tell you I want to chill I want you to open Netflix and friends within Netflix and set the volume at 50%", "i want to chill", "open Netflix and friends within Netflix and set the volume at 50%"),
    ("if I say I'm eating lunch right now and I want something fun to watch open YouTube", "im eating lunch right now and i want something fun to watch", "open YouTube")])
def test_he_really_learns_it(memory, said, name, how):
    assert learned.handle(said, memory.append) and learned.skills() == {name: how}
    assert learned.find("jarvis i wanna chill" if "chill" in name else "I'm eating lunch") == name
    assert learned.find("i want to") is None


def test_forget_that_takes_back_the_newest_and_never_pretends(memory):
    assert skills._memory("", "forget that", memory.append) and "nothing to forget" in memory[-1]
    assert not skills._memory("", "delete that", memory.append)
    learned.handle("when I say movie night, open Netflix", memory.append)
    assert skills._memory("", "actually forget that delete that", memory.append) and not learned.skills() and "Forgotten" in memory[-1]
    long_memory.remember("I am a scientist")
    assert skills._memory("", "forget that", memory.append) and not long_memory.all_memories()


@pytest.mark.parametrize("said,what", [("open friends on netflix", "friends"), ("open netflix and friends within netflix", "friends"), ("open netflix and play stranger things", "stranger things"),
                                       ("open netflix and spotify", None), ("open netflix", None)])
def test_a_show_on_netflix_is_searched_and_clicked(monkeypatch, said, what):
    asked = []
    monkeypatch.setattr(quick_commands.recent, "search", lambda q, site: asked.append((q, site)))
    monkeypatch.setattr(hands, "open_result", lambda q, site: asked.append("clicked") or True)
    monkeypatch.setattr(quick_commands.pc, "open_things", lambda name: [name])
    assert quick_commands.handle(said, print) and asked == ([(what, "netflix"), "clicked"] if what else [])


def test_the_show_itself_is_clicked(monkeypatch):
    clicked = []
    monkeypatch.setattr(hands, "find_window", lambda name: 7)
    monkeypatch.setattr(hands, "windows", lambda: [(7, "Netflix - Google Chrome", "chrome")])
    monkeypatch.setattr(hands, "_controls", lambda w: [("Friends", "box", 1, 1), ("Friends of Eddie", "link", 2, 2), ("Friends", "link", 3, 4)])
    monkeypatch.setattr(hands, "_Mouse", lambda: type("M", (), {"click": lambda self, *at: clicked.append(at)})())
    assert hands.open_result("friends", "netflix", 1) and clicked == [(3, 4)]


def test_his_name_as_it_was_heard():
    assert voice._tidy("Davis Click on Friends").startswith("Jarvis") and voice._tidy("Davis is my friend").startswith("Davis")
    assert voice.clear_order("Click on Friends")
