"""Bored after five minutes without you; well-behaved as soon as you need him. No windows are opened."""
import time
import types

import pytest

from companion import app, mood
from companion.brain import own_command
from companion.lines import CHATTER, LINES


@pytest.fixture
def robot(monkeypatch):
    monkeypatch.setattr(app.windows, "idle_seconds", lambda: 5)
    monkeypatch.setattr(app.windows, "front_title", lambda: "Untitled")
    did = []
    crew = types.SimpleNamespace(game=None, tasks=[], agents={}, stop_game=lambda: did.append("game over"), send_home=lambda who: did.append(("home", who)))
    me = types.SimpleNamespace(mood=mood.Mood(), settings={"silly": True, "talkative": True}, hushed=False, hidden_for_full_screen=False, _flying=False, tag=0, crew=crew, panel=None,
                               bubble=types.SimpleNamespace(controls=False), _still=lambda: False, visit=0, next_silly=0, silly_guests=[], did=did, _antic=lambda: did.append("antic"))
    me._behave = lambda: app.Companion._behave(me)
    me.mood.active = time.monotonic() - 400
    return me


def test_he_gets_bored_without_you_and_then_waits_a_while(robot):
    app.Companion._silly(robot)
    app.Companion._silly(robot)
    assert robot.did == ["antic"] and robot.mood.state() == "idle" and robot.next_silly > time.monotonic() + 100


@pytest.mark.parametrize("why", ["off", "just used", "do not disturb", "asleep", "full screen", "working", "film", "nobody there"])
def test_when_he_leaves_you_alone(robot, monkeypatch, why):
    if why == "off":
        robot.settings["silly"] = False
    elif why == "just used":
        robot.mood.touch()
    elif why == "do not disturb":
        robot.hushed = True
    elif why == "asleep":
        robot.mood.asleep = True
    elif why == "full screen":
        robot.hidden_for_full_screen = True
    elif why == "working":
        robot.crew.tasks = [{"agent": "sage"}]
    elif why == "film":
        monkeypatch.setattr(app.windows, "front_title", lambda: "A film - Netflix")
    else:
        monkeypatch.setattr(app.windows, "idle_seconds", lambda: 900)
    app.Companion._silly(robot)
    assert robot.did == []


def test_he_stops_when_you_need_him(robot):
    robot.visit, robot.silly_guests = time.monotonic() + 60, ["dj", "penny"]
    robot._behave()
    assert robot.did == ["game over", ("home", ["dj", "penny"])] and not robot.visit
    robot._behave()
    assert len(robot.did) == 2


@pytest.mark.parametrize("said,name", [("Jarvis, stop being silly", "serious"), ("stop being silny", "serious"), ("behave yourself", "serious"), ("be silly again", "silly"), ("distract me", "silly"),
                                       ("act like a kid", "silly"), ("stop", "stop"), ("play tag", "play"), ("tell me a silly joke", None)])
def test_what_you_say(said, name):
    assert own_command(said) == name


def test_bubbles_are_short():
    assert all(len(t) < 90 for kind in LINES if kind.startswith("silly") for t in LINES[kind]) and all(len(t) < 40 for pair in CHATTER for t in pair)
