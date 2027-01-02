"""What he says when you've been watching, studying or coding for long"""
import pytest

from companion import habits

DAY = 1_800_000_000


def spend(h, title, minutes, start, titles=(), **more):
    found = []
    for s in range(0, int(minutes * 60), 5):
        if hit := h.look(title, titles, now=start + s, hour=more.pop("hour", 15), **more):
            found.append((s // 60, hit[1]))
    return found, start + minutes * 60


@pytest.mark.parametrize("title,kind", [
    ("funny cats - YouTube - Google Chrome", "video"), ("DBMS lecture 4 - YouTube - Google Chrome", "study"), ("unit 3.pdf - Chrome", "study"),
    ("main.py - JARVIS - Visual Studio Code", "code"), ("(2) Instagram", "social"), ("Untitled - Notepad", ""), ("WhatsApp", "")])
def test_kinds(title, kind):
    assert habits.kind_of(title) == kind


def test_youtube_for_an_hour():
    h = habits.Habits()
    found, _ = spend(h, "cats - YouTube", 65, DAY)
    assert [round(m, -1) for m, _ in found] == [30, 60] and "30 minutes of videos" in found[0][1] and "1 hour" in found[1][1]
    assert h.told("how long have i been on youtube").startswith("1 hour and 5 minutes")


def test_youtube_open_while_studying():
    found, _ = spend(habits.Habits(), "DBMS notes.pdf - Chrome", 70, DAY, titles=["DBMS notes.pdf - Chrome", "cats - YouTube"])
    assert any("YouTube has been open for" in words and "studying" in words for _, words in found)
    assert len(found) == 2                                                  # the study break and this, never a stream of them


def test_break_after_studying_and_a_short_look_elsewhere():
    h = habits.Habits()
    _, now = spend(h, "exam prep", 30, DAY)
    _, now = spend(h, "Untitled - Notepad", 2, now)
    found, now = spend(h, "cats - YouTube", 15, now)
    assert len(found) == 1 and "30 minutes of studying" in found[0][1]


def test_quiet_when_you_are_away_or_he_may_not_speak():
    assert spend(habits.Habits(), "exam prep", 120, DAY, idle=600)[0] == []
    h = habits.Habits()
    found, now = spend(h, "cats - YouTube", 40, DAY, may=False)              # full screen: he says it afterwards
    assert found == [] and "40 minutes" in spend(h, "cats - YouTube", 1, now)[0][0][1]


def test_he_starts_again_after_a_pause():
    h = habits.Habits()
    _, now = spend(h, "cats - YouTube", 35, DAY)
    found, _ = spend(h, "cats - YouTube", 29, now + 3600)
    assert found == []
