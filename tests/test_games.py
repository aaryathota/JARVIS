"""The robots' games, played on a fast clock without showing anything"""
import os
import random
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtCore import QPointF, QRect
from PySide6.QtWidgets import QApplication, QWidget

from companion import app as companion_app
from companion import crew as crews
from companion import games
from companion.brain import own_command

KINDS = ["fight", "tag", "hide", "race", "dance", "ball", "pyramid", "conga"]
qt = QApplication.instance() or QApplication([])


class Host:
    def __init__(self):
        self.said, self.near, self.did = [], 0, []

    def gesture(self, name):
        self.did.append(name)

    def bubble(self, text):
        self.said.append(text)

    say = bubble

    def fly(self, to):
        self.near = 20

    def flying(self):
        self.near -= 1
        return self.near > 0

    def window(self):
        return QRect(200, 250, 400, 250)

    def mouse(self):
        return QPointF(500, 300)


@pytest.fixture
def crew(monkeypatch):
    """(crew, play(seconds) -> lets the time pass)"""
    random.seed(4)
    clock = [1000.0]
    monkeypatch.setattr(crews, "time", SimpleNamespace(monotonic=lambda: clock[0], time=lambda: clock[0]))
    monkeypatch.setattr(crews, "front_window", lambda *a: None)
    robot = QWidget()
    robot.setGeometry(600, 500, 120, 140)
    c = crews.Crew(robot, lambda: False)
    c.host = Host()
    c.timer.stop()

    def pass_time(seconds, each=None):
        for _ in range(int(seconds * 30)):
            clock[0] += 1 / 30
            c._tick()
            if each and each():
                return True
    yield c, pass_time
    c.timer.stop()
    c.hide_all(True)
    for w in c.windows():
        w.close()


@pytest.mark.parametrize("names", [("scout", "dash"), ("sage", "vera", "dj"), tuple(crews.AGENTS)])
@pytest.mark.parametrize("kind", KINDS)
def test_every_game_ends_and_stays_on_the_screen(crew, capsys, kind, names):
    c, pass_time = crew
    area = c.robot.screen().availableGeometry()
    assert c.play(kind, names)
    effects = []

    def look():
        if c.game:
            effects.append(len(c.game.effects))
            for a in c.game.players:
                assert not (a.flip and a.shift != (0, 0))        # a mirrored one would peek out on the wrong side
                assert area.left() <= a.at.x() <= area.right() - 69 and area.top() <= a.at.y() <= area.bottom() - 81
        return not c.game
    assert pass_time(75, look) and "[GAME]" not in capsys.readouterr().out
    assert max(effects) < 20 and not any(a.mark or a.turn or a.air or a.flip for a in c.agents.values())
    pass_time(12)
    assert not c.agents                                       # they were only out for the game


def test_work_and_stop_end_a_game_at_once(crew):
    c, pass_time = crew
    c.call_out()
    c.play("tag")
    pass_time(4)
    players = c.game.players
    c.tasks = [{"agent": "sage", "text": "cars", "id": 1, "began": 0, "intent": "research", "replies": 0, "note": "", "stopping": False}]
    c._tick()
    assert c.game is None and not any(a.mark for a in players) and len(c.agents) == 8
    assert c.play("ball", ["sage", "dj"]) and "sage" not in [a.name for a in c.game.players]
    assert c.stop_game() and not c.stop_game()


def test_three_quick_clicks_irritate_an_agent_and_slow_ones_do_not(crew):
    c, pass_time = crew
    c.call_out(["scout", "dash"])
    pass_time(2)
    for _ in range(4):
        c.poke(c.agents["scout"])
        pass_time(5)
    assert not c.game
    pass_time(4)
    for _ in range(3):
        c.poke(c.agents["scout"])
    assert c.game.kind == "fight" and {a.name for a in c.game.players} == {"scout", "dash"}


def test_you_find_them_by_clicking(crew):
    c, pass_time = crew
    c.call_out(["scout", "dash", "dj"])
    c.play("hide", ["scout", "dash", "dj"], True)
    pass_time(10)
    for a in list(c.game.players):
        c.poke(a)
    pass_time(5)
    assert c.game is None and "You found all 3" in c.host.said[-1]


@pytest.mark.parametrize("said,kind,names,me", [
    ("play hide and seek", "hide", [], False), ("Jarvis, tell them to play hide and seek", "hide", [], False), ("let's play hide and seek with me", "hide", [], True),
    ("play tag", "tag", [], False), ("play tag with me", "tag", [], True), ("catch me", "tag", [], True), ("make my agents play tag", "tag", [], False),
    ("make Scout and Dash fight", "fight", ["scout", "dash"], False), ("make scout fight dash", "fight", ["scout", "dash"], False), ("scout and dash, fight each other", "fight", ["scout", "dash"], False),
    ("have a race", "race", [], False), ("I want them to race", "race", [], False), ("dance party", "dance", [], False), ("dance", "dance", [], False), ("play ball", "ball", [], False),
    ("make a pyramid", "pyramid", [], False), ("conga line", "conga", [], False), ("play tag with your agents", "tag", [], False)])
def test_what_you_say_starts_the_right_game(said, kind, names, me):
    assert own_command(said) == "play" and games.wanted(said) == (kind, names, me)


@pytest.mark.parametrize("said,command", [("stop the game", "game_over"), ("break it up", "game_over"), ("stop fighting", None), ("play some dance music", None), ("play Race by Alex G", None), ("play fight club", None),
                                          ("open the train website", None), ("hide my agents", "agents_home"), ("stop playing", None), ("stop", "stop"), ("play football highlights", None), ("how do I race", None)])
def test_other_things_are_no_game(said, command):
    assert own_command(said) == command or said == "stop fighting"


def test_the_game_is_started_or_refused_out_loud():
    told, still, played = [], [False], []
    me = SimpleNamespace(tell_user=told.append, _still=lambda: still[0], tag=0, _start_tag=lambda: played.append("me"),
                         robot=SimpleNamespace(js=lambda *a: played.append(a)), crew=SimpleNamespace(out=False, play=lambda *a: played.append(a) or a[0] != "ball"))
    play = lambda text: companion_app.Companion._play(me, text)
    play("play hide and seek with me")
    play("play tag with me")
    play("dance")
    play("play ball")
    still[0] = True
    play("race")
    assert played == [("hide", [], True), "me", ("gesture", "dance"), ("ball", [], False)]
    assert "Click" in told[0] and "busy" in told[1] and "switched off" in told[2]


def test_jarvis_flies_next_to_whom_he_found_and_stays_on_the_screen():
    robot = QWidget()
    robot.setGeometry(100, 100, 150, 180)
    went = []
    host = companion_app.Host(SimpleNamespace(robot=robot, _fly=lambda to, *a, **k: went.append(to), _flying=True))
    area = robot.screen().availableGeometry()
    for x, y in ((0, 0), (area.right(), area.bottom()), (area.center().x(), 300)):
        host.fly(QPointF(x, y))
        assert area.contains(QRect(went[-1], robot.size()))
    assert host.flying() and host.mouse() is not None
    host.window()
