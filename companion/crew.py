"""
The crew: one floating file per running task, and the agents (small robots) that "run my agents" brings out.

Files float around JARVIS. When the agents are out, the agent doing a task carries its file instead. The agents are
pictures of the same 3D robot (companion/agents/*.png, drawn by robot.js), so seven of them cost almost nothing.
"""

import math
import os
import random
import time

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from companion import games
from companion.windows import FLOATING, front_window, icon
from tasks import AGENTS

HERE = os.path.dirname(os.path.abspath(__file__))
IDLE, BLINK, LEFT, RIGHT, WORK, WORK2, HAPPY, HAPPY2 = range(8)                     # the first pictures of every strip; games.py names the others
AT_WINDOW = {"scout", "dash", "tube"}                        # they work on your screen, so they go and stand there
MINE = ("JARVIS", "thinks about it", "#ff8fc0")
PICTURE = {"scout": "screen", "dj": "music", "tube": "play", "sage": "search", "clipper": "film", "penny": "mail", "dash": "bolt", "vera": "check"}
TRY = {"scout": "What's on my screen?", "dj": "Play some lofi", "tube": "Search YouTube for drone videos", "sage": "Research electric cars in depth",
       "clipper": "Run today's plan", "penny": "Remind me at 6 to call mum", "dash": "Open Spotify",
       "vera": "Are you sure?"}


class Floating(QWidget):
    """Small, always on top, never takes the keyboard. Clicks on its see-through parts go to whatever is behind."""

    def __init__(self, size):
        super().__init__(None, FLOATING | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setCursor(Qt.PointingHandCursor)
        self.resize(size)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self)


class TaskFile(Floating):
    clicked = Signal(object)

    def __init__(self, task):
        super().__init__(QSize(40, 46))
        self.task, self.at, self.tilt, self.grow, self.leaving, self.percent = task, None, 0.0, 0.0, False, 0
        self.setWindowTitle("JARVIS task")

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(self.width() / 2, self.height() / 2)
        p.rotate(self.tilt)
        p.scale(self.grow, self.grow)
        p.setOpacity(min(1, self.grow))
        colour = QColor(AGENTS.get(self.task["agent"], MINE)[2])
        box, fold = QRectF(-13, -17, 26, 34), 8
        sheet = QPainterPath()
        sheet.moveTo(box.left() + 4, box.top())
        sheet.lineTo(box.right() - fold, box.top())
        sheet.lineTo(box.right(), box.top() + fold)
        sheet.lineTo(box.right(), box.bottom() - 4)
        sheet.quadTo(box.right(), box.bottom(), box.right() - 4, box.bottom())
        sheet.lineTo(box.left() + 4, box.bottom())
        sheet.quadTo(box.left(), box.bottom(), box.left(), box.bottom() - 4)
        sheet.lineTo(box.left(), box.top() + 4)
        sheet.quadTo(box.left(), box.top(), box.left() + 4, box.top())
        p.setPen(Qt.NoPen)
        for spread in (4, 2):
            p.setBrush(QColor(60, 30, 60, 22))
            p.drawPath(sheet.translated(0, spread * .7))
        paper = QLinearGradient(box.topLeft(), box.bottomLeft())
        paper.setColorAt(0, QColor("#ffffff"))
        paper.setColorAt(1, colour.lighter(165 if colour.lightness() < 190 else 120))
        p.setBrush(paper)
        p.setPen(QPen(colour.darker(125), 1.2))
        p.drawPath(sheet)
        p.setPen(Qt.NoPen)
        p.setBrush(colour)
        p.drawPolygon([QPointF(box.right() - fold, box.top()), QPointF(box.right() - fold, box.top() + fold), QPointF(box.right(), box.top() + fold)])
        icon(PICTURE.get(self.task["agent"], "chat"), "#33283f").paint(p, QRect(-8, -10, 16, 16))
        p.setBrush(QColor(51, 40, 63, 40))                        # a moving line: still working
        p.drawRoundedRect(QRectF(-8, 10, 16, 3), 1.5, 1.5)
        if self.task["stopping"]:
            return
        p.setBrush(colour.darker(150))
        if self.percent:                                          # known progress: a bar that fills
            p.drawRoundedRect(QRectF(-8, 10, max(3, 16 * self.percent / 100), 3), 1.5, 1.5)
            return
        where = (time.monotonic() * .8 + self.task["id"] * .3) % 1
        start, end = max(-8, -14 + where * 22), min(8, -8 + where * 22)
        p.drawRoundedRect(QRectF(start, 10, max(0, end - start), 3), 1.5, 1.5)


class Agent(Floating):
    clicked = Signal(object)

    def __init__(self, name):
        super().__init__(QSize(70, 84))
        self.name, self.strip = name, QPixmap(os.path.join(HERE, "agents", name + ".png"))
        self.setWindowTitle(AGENTS[name][0])
        self.setAccessibleName(f"{AGENTS[name][0]}, {AGENTS[name][1]}")
        self.pose, self.lift, self.at = IDLE, 0.0, None           # lift: pixels above the ground
        self.happy_until = self.next_blink = self.next_hop = 0
        self.hop = None
        self.spot, self.spot_until, self.next_walk = None, 0, time.monotonic() + random.uniform(8, 25)
        self.title, self.pokes, self.angry_until = AGENTS[name][0], [], 0
        games.Stage.clean(self)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        high = self.strip.height()
        wide = high * 184 // 192
        p.save()
        if self.turn or self.flip:
            p.translate(35, 47)
            p.rotate(self.turn)
            p.scale(-1 if self.flip else 1, 1)
            p.translate(-35, -47)
        p.drawPixmap(QRectF(self.shift[0], 10 - self.lift + self.shift[1], 70, 73), self.strip, QRectF(self.pose * wide, 0, wide, high))
        p.restore()
        if self.mark:
            self._draw_mark(p, time.monotonic())

    def _draw_mark(self, p, now):
        beat = 1 + .12 * math.sin(now * 9)
        if self.mark == "stars":                              # around his head
            p.setPen(Qt.NoPen)
            for n in range(3):
                q = now * 5 + n * 2.1
                p.setBrush(QColor("#ffd24d" if math.sin(q) > -.3 else "#d9a520"))
                p.drawPolygon(_star(QPointF(35 + 27 * math.cos(q), 15 + 6 * math.sin(q)), 5.5, 2.4, 5, q))
        elif self.mark == "it":                               # an arrow over the one who has to catch
            p.setPen(QPen(QColor("#ffffff"), 1.5))
            p.setBrush(QColor("#ff3d6e"))
            y = 2 + 2 * math.sin(now * 8)
            p.drawPolygon([QPointF(27, y), QPointF(43, y), QPointF(35, y + 10)])
        elif self.mark == "angry":                            # the cartoon sign for it
            p.translate(60, 18)
            p.scale(beat, beat)
            p.setPen(QPen(QColor("#ff3348"), 3, Qt.SolidLine, Qt.RoundCap))
            for _ in range(4):
                p.drawArc(QRectF(2, 2, 8, 8), 90 * 16, 90 * 16)
                p.rotate(90)
        else:
            sign, colour = {"heart": ("\u2665", "#ff4f8e"), "note": ("\u266a", "#7a4dff"), "medal": ("1", "#8a5a00")}[self.mark]
            p.translate(59, 15 + 3 * math.sin(now * 4))
            p.scale(beat, beat)
            if self.mark == "medal":
                p.setPen(QPen(QColor("#ffffff"), 1))
                p.setBrush(QColor("#ffd24d"))
                p.drawEllipse(QPointF(0, 0), 9, 9)
            font = QFont("Segoe UI Symbol")
            font.setPixelSize(13 if self.mark == "medal" else 19)
            font.setBold(True)
            path = QPainterPath()
            path.addText(0, 0, font, sign)
            path.translate(-path.boundingRect().center())
            if self.mark != "medal":
                p.strokePath(path, QPen(QColor("#ffffff"), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.fillPath(path, QColor(colour))


def _star(middle, far, near, points, turn=0.0):
    return [QPointF(middle.x() + math.cos(turn + n * math.pi / points) * (near if n % 2 else far), middle.y() + math.sin(turn + n * math.pi / points) * (near if n % 2 else far)) for n in range(points * 2)]


class Effect(Floating):
    """What belongs to a game: words over an agent, POW, the dust of a fight, the ball, the finish, confetti. Clicks go through it."""

    SIZES = {"cloud": (230, 170), "ball": (34, 34), "flag": (30, 66), "confetti": (220, 190)}

    def __init__(self, kind, text=""):
        if kind == "say":
            box = QFontMetrics(self._font(kind)).boundingRect(QRect(0, 0, 190, 200), Qt.TextWordWrap | Qt.AlignCenter, text)
            size = QSize(box.width() + 24, box.height() + 24)
        else:
            size = QSize(*self.SIZES.get(kind, (62 + 11 * len(text), 74)))
        super().__init__(size)
        self.setWindowFlag(Qt.WindowTransparentForInput)
        self.kind, self.text, self.spin, self.age, self.seed = kind, text, 0.0, 0.0, random.random() * 9
        self.where = self.who = None
        self.began = self.until = 0

    @staticmethod
    def _font(kind):
        font = QFont("Segoe UI Variable Text" if kind == "say" else "Segoe UI Black")
        font.setPixelSize(13 if kind == "say" else 17)
        return font

    def follow(self, now):
        self.age = now - self.began
        if self.who:
            x, y = self.who.at.x() + 35 - self.width() / 2, self.who.at.y() - self.who.air - self.height() + 8
            area = self.who.screen().availableGeometry()
            self.move(int(min(max(x, area.left()), area.right() - self.width())), int(max(y, area.top())))
        else:
            self.move(int(self.where.x() - self.width() / 2), int(self.where.y() - self.height() / 2))
        if not self.isVisible():
            self.show()
        if self.kind not in ("say", "flag"):
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        wide, high = self.width(), self.height()
        if self.kind == "say":
            box = QRectF(2, 2, wide - 4, high - 12)
            bubble = QPainterPath()
            bubble.addRoundedRect(box, 10, 10)
            tail = QPainterPath()
            tail.addPolygon([QPointF(wide / 2 - 6, high - 11), QPointF(wide / 2 + 6, high - 11), QPointF(wide / 2, high - 3)])
            p.setPen(QPen(QColor("#33283f"), 1.4))
            p.setBrush(QColor("#ffffff"))
            p.drawPath(bubble.united(tail))
            p.setPen(QColor("#2f2a3c"))
            p.setFont(self._font("say"))
            p.drawText(box, Qt.TextWordWrap | Qt.AlignCenter, self.text)
            return
        p.translate(wide / 2, high / 2)
        if self.kind == "pow":
            grow = min(1, self.age / .09) * (1 + .08 * math.sin(self.age * 40))
            p.rotate(-9 + 4 * math.sin(self.seed))
            p.scale(grow, grow)
            p.setPen(QPen(QColor("#33283f"), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            for colour, size in (("#ff5a4d", 1), ("#ffdf4d", .78)):
                p.setBrush(QColor(colour))
                p.drawPolygon([QPointF(q.x() * (wide / 74) * size, q.y() * size) for q in _star(QPointF(0, 0), 35, 24, 11, self.seed)])
                p.setPen(Qt.NoPen)
            p.setPen(QColor("#2b2136"))
            p.setFont(self._font("pow"))
            p.drawText(QRectF(-wide / 2, -20, wide, 40), Qt.AlignCenter, self.text)
        elif self.kind == "cloud":
            left = self.until - self.began - self.age
            p.setOpacity(max(0, min(1, self.age / .2, left / .3)))
            puffs = [(math.cos(n * .7 + self.age * 1.6) * (58 + 9 * math.sin(self.age * 11 + n * 2)), math.sin(n * .7 + self.age * 1.6) * (34 + 7 * math.sin(self.age * 9 + n)), 25 + 6 * math.sin(self.age * 13 + n * 1.7)) for n in range(9)]
            p.setPen(Qt.NoPen)
            for grow, colour in ((2.4, "#8d8699"), (0, "#f1eef5")):
                p.setBrush(QColor(colour))
                for x, y, r in (*puffs, (0, 0, 46)):
                    p.drawEllipse(QPointF(x, y), r + grow, r + grow)
            p.setPen(QPen(QColor("#b9b2c6"), 2.5, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            for n in range(4):                                # swirls
                q = self.age * 5 + n * 1.6
                p.drawArc(QRectF(math.cos(q) * 40 - 14, math.sin(q) * 20 - 12, 28, 24), int(-q * 57 * 16), 220 * 16)
            for n in range(5):                                # what flies out of it
                q, far = self.seed + n * 1.26 + int(self.age * 3) * 2.4, (self.age * 3 + n * .2) % 1
                if far > .8:
                    continue
                at = QPointF(math.cos(q) * (40 + 66 * far), math.sin(q) * (26 + 48 * far))
                p.setPen(QPen(QColor("#33283f"), 1.2))
                p.setBrush(QColor(("#ffd24d", "#ff5a4d", "#6fb4ff")[n % 3]))
                p.drawPolygon(_star(at, 10 * (1.1 - far), 4.4 * (1.1 - far), 5, q * 3))
        elif self.kind == "ball":
            p.rotate(self.spin)
            p.setPen(Qt.NoPen)
            for n, colour in enumerate(("#ff4f6d", "#ffffff", "#ffd24d", "#ffffff", "#3aa0ff", "#ffffff")):
                p.setBrush(QColor(colour))
                p.drawPie(QRectF(-15, -15, 30, 30), n * 60 * 16, 60 * 16)
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(QPointF(0, 0), 4, 4)
            p.setPen(QPen(QColor(50, 40, 60, 150), 1.2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(0, 0), 15, 15)
        elif self.kind == "flag":
            p.setPen(QPen(QColor("#5a5266"), 3, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(-12, -30), QPointF(-12, 31))
            p.setPen(Qt.NoPen)
            for row in range(4):
                for n in range(4):
                    p.setBrush(QColor("#2b2136" if (row + n) % 2 else "#ffffff"))
                    p.drawRect(QRectF(-10 + n * 6, -30 + row * 6, 6, 6))
        else:                                                 # confetti
            p.setPen(Qt.NoPen)
            p.setOpacity(max(0, min(1, (self.until - self.began - self.age) / .5)))
            dice = random.Random(self.seed)
            for n in range(46):
                q, pace = dice.uniform(-math.pi, 0), dice.uniform(60, 190)
                p.save()
                p.translate(math.cos(q) * pace * self.age, 30 + math.sin(q) * pace * self.age + 95 * self.age ** 2)
                p.rotate(self.age * dice.uniform(-500, 500))
                p.setBrush(QColor(dice.choice(("#ff4f8e", "#ffd24d", "#3aa0ff", "#52d68a", "#a06bff"))))
                p.drawRect(QRectF(-3, -2, 6, 4))
                p.restore()


class Card(QWidget):
    """What the thing under the mouse is doing"""

    def __init__(self):
        super().__init__(None, FLOATING | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.title = self.text = self.foot = ""
        self.colour = QColor(MINE[2])

    def show_for(self, widget, title, text, foot, colour):
        if (title, text, foot) != (self.title, self.text, self.foot):
            self.title, self.text, self.foot, self.colour = title, text, foot, QColor(colour)
            words = QFontMetrics(QFont("Segoe UI Variable Text", 10)).boundingRect(QRect(0, 0, 196, 400), Qt.TextWordWrap, text)
            self.resize(228, words.height() + 68)
            self.update()
        area, box = widget.screen().availableGeometry(), widget.geometry()
        y = box.top() - self.height() + 4
        self.move(min(max(box.center().x() - self.width() // 2, area.left()), area.right() - self.width()), y if y >= area.top() else box.bottom() - 4)
        self.show()
        self.raise_()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(6, 5, -6, -8)
        p.setPen(Qt.NoPen)
        for n in range(5, 0, -1):
            p.setBrush(QColor(70, 35, 60, 9))
            p.drawRoundedRect(box.adjusted(-n, 1 - n, n, n + 1), 14 + n, 14 + n)
        p.setBrush(QColor(255, 253, 254, 250))
        p.setPen(QPen(QColor("#efd6e1"), 1))
        p.drawRoundedRect(box, 14, 14)
        p.setPen(Qt.NoPen)
        p.setBrush(self.colour)
        p.drawEllipse(QPointF(box.left() + 15, box.top() + 17), 4, 4)
        bold = QFont("Segoe UI Variable Text", 9)
        bold.setWeight(QFont.DemiBold)
        p.setFont(bold)
        p.setPen(QColor("#2f2a3c"))
        p.drawText(QRectF(box.left() + 26, box.top() + 7, 180, 20), Qt.AlignVCenter, self.title)
        p.setFont(QFont("Segoe UI Variable Text", 10))
        p.drawText(QRectF(box.left() + 10, box.top() + 29, 196, self.height() - 66), Qt.TextWordWrap, self.text)
        p.setFont(QFont("Segoe UI Variable Text", 8))
        p.setPen(QColor("#645c76"))
        p.drawText(QRectF(box.left() + 10, box.bottom() - 21, 196, 16), Qt.AlignVCenter, self.foot)


def _for(seconds):
    return f"{int(seconds)} seconds" if seconds < 90 else f"{int(seconds // 60)} minutes"


class Crew(QObject):
    """Moves everything. Its timer runs only while there is something on the screen."""

    talk = Signal(str)                                       # an agent was clicked

    def __init__(self, robot, still):
        super().__init__()
        self.robot, self.still = robot, still
        self.files, self.agents, self.tasks, self.steps, self.percent = {}, {}, [], "", 0
        self.hidden = False
        self.host, self.game, self.game_from, self.visitors, self.words = None, None, 0, [], []
        self.playful, self.next_squabble = (lambda: False), time.monotonic() + 300
        self.card = Card()
        self.timer = QTimer(self, interval=16, timerType=Qt.PreciseTimer, timeout=self._tick)      # 60 steps a second
        self.last = time.monotonic()

    @property
    def out(self):
        return any(not a.property("leaving") for a in self.agents.values())

    # ------------------------------------------------------------ what there is to show
    def show_tasks(self, tasks):
        done = {t["agent"] for t in self.tasks} - {t["agent"] for t in tasks}
        for name in done:
            if name in self.agents:
                self.agents[name].happy_until = time.monotonic() + 1.8
        self.tasks = tasks
        self._wake()

    def call_out(self, names=tuple(AGENTS)):
        for number, name in enumerate(names):
            agent = self.agents.get(name) or Agent(name)
            agent.setProperty("leaving", False)
            if name not in self.agents:
                agent.clicked.connect(lambda a: self.talk.emit(a.name))
                start = self.robot.geometry().center()
                agent.at = QPointF(start.x() - 35, start.y() - 30)
                agent.move(agent.at.toPoint())
                agent.born = time.monotonic() + number * .11
                self.agents[name] = agent
        self._wake()

    def send_home(self, names=tuple(AGENTS)):
        for name, agent in self.agents.items():
            if name in names:
                agent.setProperty("leaving", True)
        self._wake()

    # ------------------------------------------------------------ games
    def free(self, names=tuple(AGENTS)):
        busy = {t["agent"] for t in self.tasks}
        return [n for n in names if n not in busy]

    def play(self, kind, names=(), you=False):
        """Start a game; whoever it needs comes out for it, and goes home afterwards. False if too few of them are free."""
        names = self.free(names) or self.free()
        if kind == "fight":
            if len(names) < 2:
                others = [n for n in self.free() if n not in names]
                names += random.sample(others, min(1, len(others)))
            elif len(names) > 2:
                names = random.sample(names, 2)
        elif len(names) < 2:
            names = self.free()
        if len(names) < 2:
            return False
        self.stop_game()
        self.visitors = [n for n in names if n not in self.agents]
        self.call_out(names)
        players = [self.agents[n] for n in names]
        self.game = games.Stage(kind, players, self.robot.screen().availableGeometry(), self.host, Effect, you)
        self.game_from = time.monotonic() + (.9 + .11 * len(self.visitors) if self.visitors else .1)
        self._wake()
        return True

    def stop_game(self):
        """True if there was one"""
        game, self.game = self.game, None
        if game:
            game.end()
            now = time.monotonic()
            for a in game.players:
                a.spot, a.spot_until, a.next_walk, a.next_hop = None, 0, now + random.uniform(20, 50), now + 2
            self.send_home(self.visitors)
        return bool(game)

    def _say(self, agent, text, seconds=1.6):
        now = time.monotonic()
        note = Effect("say", text)
        note.who, note.began, note.until = agent, now, now + seconds
        note.follow(now)
        self.words.append(note)
        self._wake()

    def poke(self, agent):
        """A click on an agent who has nothing to do. Three in a row, and it gets on his nerves."""
        now = time.monotonic()
        if self.game:
            self.game.clicked.append(agent)
            return
        agent.pokes = [t for t in agent.pokes if now - t < 6] + [now]
        if len(agent.pokes) == 1:
            agent.happy_until = now + 1.2
        elif len(agent.pokes) == 2:
            self._say(agent, random.choice(["Hey!", "That tickles!", "What?"]))
        else:
            agent.pokes = []
            self.squabble(agent)

    def squabble(self, agent):
        """He is irritated, and the nearest one has to hear it"""
        now = time.monotonic()
        self.next_squabble, agent.angry_until, agent.happy_until = now + 900, now + 3, 0
        others = [self.agents[n] for n in self.free() if n in self.agents and self.agents[n] is not agent and not self.agents[n].property("leaving")]
        self._say(agent, random.choice(["Stop that!", "Grrr!", "That's enough!"]))
        if others and not self.still():
            near = min(others, key=lambda a: abs(a.at.x() - agent.at.x()))
            self.play("fight", [agent.name, near.name])
            self.game_from = now + 1.3

    def hide_all(self, hide):
        self.hidden = hide
        if hide:
            self.stop_game()
            for note in self.words:
                note.close()
            self.words = []
        for widget in (*self.files.values(), *self.agents.values()):
            widget.setVisible(not hide)
        if hide:
            self.card.hide()
            self.timer.stop()
        else:
            self._wake()

    def windows(self):
        return [*self.files.values(), *self.agents.values(), *self.words, *(self.game.effects if self.game else ()), self.card]

    def _wake(self):
        if not self.hidden and not self.timer.isActive():
            self.last = time.monotonic()
            self.timer.start()

    # ------------------------------------------------------------ one frame
    def _tick(self):
        now = time.monotonic()
        step, self.last = min(.1, now - self.last), now
        self.moving = bool(self.files)
        self._sort_files(now)
        mouse = QCursor.pos()
        area = self.robot.screen().availableGeometry()
        playing = []
        if self.game:
            busy = {t["agent"] for t in self.tasks}
            if self.still() or any(a.name in busy or a.name not in self.agents or a.property("leaving") for a in self.game.players):
                self.stop_game()                             # work comes first
            elif now > self.game_from:
                self.moving = True
                playing = self.game.players if self.game.tick(now, step) else []
                if not playing:
                    self.stop_game()
        for number, (name, agent) in enumerate(list(self.agents.items())):
            if agent in playing:
                if not agent.isVisible():
                    agent.show()
                agent.update()
                agent.move(int(agent.at.x()), int(agent.at.y() - agent.air))
            else:
                self._move_agent(agent, number, area, mouse, now, step)
        for note in self.words[:]:
            if now > note.until or note.who.name not in self.agents:
                self.words.remove(note)
                note.close()
            else:
                note.follow(now)
        loose = [f for f in self.files.values() if self._carrier(f) is None]
        for file in list(self.files.values()):
            self._move_file(file, loose, area, mouse, now, step)
        self._hover(mouse)
        self.timer.setInterval(16 if self.moving else 40)        # 60 steps a second only while something really moves
        if not self.files and not self.agents and not self.tasks and not self.words:
            self.timer.stop()

    def _sort_files(self, now):
        # a task earns a file once it is known to be for JARVIS and isn't over in a blink
        wanted = {t["id"]: t for t in self.tasks if t["intent"] and time.time() - t["began"] > .5}
        for number, task in wanted.items():
            if number not in self.files:
                file = self.files[number] = TaskFile(task)
                middle = self.robot.geometry().center()
                file.at = QPointF(middle.x() - 20, middle.y() - 30)
                file.clicked.connect(lambda _: self.talk.emit(""))
                file.move(file.at.toPoint())
                file.show()
            self.files[number].task, self.files[number].percent = task, self.percent if task["agent"] == "clipper" else 0
        for number, file in self.files.items():
            file.leaving = number not in wanted

    def _carrier(self, file):
        agent = self.agents.get(file.task["agent"])
        return agent if agent and not agent.property("leaving") else None

    def _walk(self, agent, home, area, working, now):
        """Where this agent goes now: to your window while it works there, a stroll or a visit to a friend when it is free, else its own place"""
        if working and agent.name in AT_WINDOW:
            if now > agent.spot_until:
                agent.spot, agent.spot_until = self._on_window(agent, area), now + 2
        elif now > agent.spot_until:
            agent.spot = None
            if now > agent.next_walk and not working:
                agent.next_walk, agent.spot_until = now + random.uniform(18, 50), now + random.uniform(5, 9)
                friends = [a for a in self.agents.values() if a is not agent and not a.property("leaving") and a.at]
                if friends and random.random() < .5:                                       # says hello to one of the others
                    friend = random.choice(friends)
                    if now > self.next_squabble and random.random() < .25 and self.playful():      # once in a while the visit goes wrong
                        self.squabble(agent)
                        return home
                    agent.spot = QPointF(friend.at.x() + (46 if friend.at.x() < area.center().x() else -46), friend.at.y())
                    agent.happy_until = friend.happy_until = now + 3
                else:
                    agent.spot = random.random() < .4 and self._on_window(agent, area) or QPointF(random.randint(area.left(), area.right() - agent.width()), home.y())
        elif working:
            agent.spot = None
        return agent.spot or home

    def _on_window(self, agent, area):
        """Standing on the top edge of the window you are using, if there is room above it"""
        window = front_window(self.robot.screen())
        if not window or window.top() - agent.height() < area.top() or window.width() < 200:
            return None
        return QPointF(min(max(window.left() + random.uniform(.1, .8) * window.width(), area.left()), area.right() - agent.width()), window.top() - agent.height() + 4)

    def _move_agent(self, agent, number, area, mouse, now, step):
        if now < agent.born:
            return
        if not agent.isVisible():
            agent.show()
        home, calm = self.robot.geometry().center(), self.still()
        leaving = agent.property("leaving")
        side = -1 if home.x() > area.center().x() else 1     # they line up on the free side of JARVIS
        gap = min(78, (area.width() - self.robot.width()) // max(1, len(AGENTS)))
        goal = QPointF(home.x() - 35, home.y() - 30) if leaving else QPointF(
            (self.robot.geometry().left() - 74 - number * gap) if side < 0 else (self.robot.geometry().right() + 4 + number * gap),
            area.bottom() - agent.height() + 2)
        if not leaving:
            goal.setX(min(max(goal.x(), area.left()), area.right() - agent.width()))
        working = any(t["agent"] == agent.name for t in self.tasks)
        if not leaving and not calm:
            goal = self._walk(agent, goal, area, working, now)
        way = goal - agent.at
        far = math.hypot(way.x(), way.y())
        pace = min(step * 5, step * (420 if agent.spot else 900) / max(1, far))         # a walk, not a jump across the screen
        agent.at = goal if calm or far < 1 else agent.at + way * min(1, pace)
        self.moving = self.moving or far > 2 or now < agent.happy_until or agent.hop is not None or working
        if leaving and (calm or far < 14):
            agent.close()
            del self.agents[agent.name]
            return
        if now > agent.next_blink:
            agent.next_blink = now + random.uniform(2, 6)
        look = mouse.x() - agent.geometry().center().x()
        if working:
            pose = WORK if int(now * 5) % 2 else WORK2
        elif now < agent.angry_until:
            pose = games.ANGRY
        elif now < agent.happy_until:
            pose = HAPPY if int(now * 6) % 2 else HAPPY2
        elif agent.next_blink - now < .13:
            pose = BLINK
        else:
            look = way.x() * 300 if far > 20 else look                                  # where they are going, else the mouse
            pose = LEFT if look < -260 else RIGHT if look > 260 else IDLE
        if calm:
            pose, lift = (WORK if working else IDLE), 0.0
        else:
            if agent.hop is None and (now > agent.next_hop or now < agent.happy_until):
                agent.next_hop = now + random.uniform(6, 22)
                agent.hop = now
            jump = (now - agent.hop) / .42 if agent.hop else 1
            if jump >= 1:
                agent.hop, jump = None, 1
            lift = 9 * math.sin(jump * math.pi) + 1.4 * (1 + math.sin(now * 2 + number)) + min(10, far / 14)
        mark = "angry" if now < agent.angry_until and not working else ""
        if pose != agent.pose or mark or mark != agent.mark or abs(lift - agent.lift) > .15:
            agent.mark = mark
            agent.pose, agent.lift = pose, lift
            agent.update()
        if agent.pos() != agent.at.toPoint():
            agent.move(agent.at.toPoint())

    def _move_file(self, file, loose, area, mouse, now, step):
        calm = self.still()
        file.grow = min(1, file.grow + step * 6) if not file.leaving else file.grow - step * 7
        if file.leaving and (calm or file.grow <= 0):
            file.close()
            del self.files[file.task["id"]]
            return
        carrier = self._carrier(file)
        if carrier:
            mates = [f for f in self.files.values() if self._carrier(f) is carrier]
            middle = carrier.geometry().center()
            goal = QPointF(middle.x() - 20 + 30 * (mates.index(file) - (len(mates) - 1) / 2), carrier.geometry().top() - 38)
        else:                                                # an arc over his head, leaning to the free side of the screen
            box, number = self.robot.geometry(), loose.index(file)
            lean = 14 if box.center().x() > area.center().x() else -14
            angle = math.radians(90 + lean - (number - (len(loose) - 1) / 2) * min(38, 150 / max(1, len(loose))) * (1 if lean > 0 else -1))
            reach = box.width() * (.5 if len(loose) < 6 else .62) * self.robot.zoom + 20
            centre = QPointF(box.center().x(), box.bottom() - box.height() * .52 * self.robot.zoom)
            goal = QPointF(centre.x() + math.cos(angle) * reach - 20, centre.y() - math.sin(angle) * reach - 23)
        held = file.geometry().contains(mouse)               # keep still under the mouse, so it is easy to read and click
        if not calm and not held:
            goal += QPointF(5 * math.sin(now * 1.1 + file.task["id"] * 2), 5 * math.sin(now * 1.7 + file.task["id"]))
        file.tilt = 0 if calm or held else 7 * math.sin(now * 1.3 + file.task["id"])
        goal = QPointF(min(max(goal.x(), area.left()), area.right() - 40), min(max(goal.y(), area.top()), area.bottom() - 46))
        if not held:
            file.at = goal if calm else file.at + (goal - file.at) * min(1, step * 7)
            file.move(file.at.toPoint())
        file.update()

    def _hover(self, mouse):
        for file in self.files.values():
            if file.geometry().contains(mouse) and not file.leaving:
                name, does, colour = AGENTS.get(file.task["agent"], MINE)
                text = file.task["text"]
                if file.task["note"]:
                    text += "\n" + file.task["note"]
                elif file.task["agent"] == "clipper" and self.steps:
                    text += "\n" + self.steps
                self.card.show_for(file, f"{name} " + ("is stopping" if file.task["stopping"] else does), text[:220],
                                   f"Working for {_for(time.time() - file.task['began'])}. Say “stop” to cancel.", colour)
                return
        for agent in () if self.game else self.agents.values():
            if agent.geometry().adjusted(8, 12, -8, 0).contains(mouse):
                name, does, colour = AGENTS[agent.name]
                mine = [t["note"] or (self.steps if agent.name == "clipper" else "") or t["text"] for t in self.tasks if t["agent"] == agent.name]
                self.card.show_for(agent, f"{name} {does}", "Now: " + mine[-1][:160] if mine else "Nothing to do right now.",
                                   f"Try “{TRY[agent.name]}”", colour)
                return
        self.card.hide()
