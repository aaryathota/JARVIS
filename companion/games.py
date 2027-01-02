"""
What the robots play: fights, tag, hide and seek, races, ball, a pyramid, a dance party and a conga line.

Every game is a generator that goes on by one picture at each `yield`; Stage gives it the time and moves and draws the
agents. A game ends at once when one of its players gets real work, when you say stop, or when a full-screen app opens.
"""

import math
import random
import re

from PySide6.QtCore import QPointF

from tasks import AGENTS

ANGRY, PUNCH, RUN, RUN2, DIZZY, SAD, HIDING, WOW, LOVE = range(8, 17)        # the pictures after crew.py's first eight
IDLE, BLINK, LEFT, RIGHT, WORK, WORK2, HAPPY, HAPPY2 = range(8)
WIDE, HIGH = 70, 84                                                          # an agent's window

_TO = rf"(?: (?:with |against |for )?(?:me|you|us|each other|them|(?:my |your |the )(?:agents?|crew)|{'|'.join(AGENTS)}))?"
PLAY = (rf"(?:play )?(?:a game of )?(?:hide (?:and|n|&|an) ?(?:go )?seek|hide from me){_TO}|play (?:a game of )?(?:tag|catch|chase){_TO}|(?:have )?(?:a )?race{_TO}(?: each other)?|(?:start |have )?(?:a )?(?:fight|pillow fight|battle|wrestle){_TO}(?: each other)?"
        rf"|(?:start |throw |have )?(?:a )?dance (?:party|off)|(?:start to )?dance(?: together| for me|{_TO})|play (?:with (?:a|the) |some )?(?:ball|football|soccer|volleyball|basketball){_TO}"
        r"|(?:make |build |form |do )?(?:a |the )?(?:(?:human|robot) )?pyramid|(?:make |do |start )?(?:a |the )?conga(?: line)?|(?:make|do|form) a train|catch me|follow (?:me|my mouse|the mouse|my cursor|my pointer)|play follow the leader"
        r"|play (?:a game|games|something) together")
_KINDS = [("hide", r"hide|seek"), ("tag", r"\btag\b|\bcatch\b|\bchase"), ("race", r"\brac(?:e|ing)\b"), ("fight", r"fight|battle|wrestl|punch|\bvs\b|versus|irritate|annoy"), ("dance", r"danc|party"),
          ("ball", r"ball|soccer"), ("pyramid", r"pyramid"), ("conga", r"conga|\btrain\b|follow")]
OPENING = {"hide": "I'll count. Everybody hide!", "hide you": "I'll count, and you find them. Click everyone you see!", "tag": "Tag! Run!", "race": "To the other side! Ready?", "fight": "Oh no, not again...",
           "dance": "Dance party!", "ball": "Here comes the ball!", "pyramid": "Everybody on top of each other. What could go wrong?", "conga": "Conga! They follow your mouse."}
INSULTS = [("You took my bolt!", "Your bolt? MY bolt!"), ("You bumped into me!", "You were in the way!"), ("My antenna is nicer.", "Say that again!"), ("I do all the work here!", "Ha! You?"),
           ("Stop copying me!", "You stop copying ME!"), ("You snore.", "Robots don't snore!"), ("That was my spot!", "I don't see your name on it.")]


def wanted(text):
    """(game, names of those who were named, whether you play too)"""
    text = text.lower()
    kind = next((k for k, words in _KINDS if re.search(words, text)), None) or random.choice(["tag", "ball", "race", "dance", "pyramid"])
    return kind, [n for n in AGENTS if re.search(rf"\b{n}\b", text)], bool(re.search(r"\b(?:with|from|against) me\b|\bi(?:'ll| will| want to)? (?:find|seek|look)|catch me", text))


def _far(a, b):
    return math.hypot(a.x() - b.x(), a.y() - b.y())


class Stage:
    """`host` is JARVIS: gesture(name), say(text), fly(QPointF), flying(), spot() of his middle, window() to hide on, mouse()"""

    def __init__(self, kind, players, area, host, effect, you=False):
        self.kind, self.players, self.area, self.host, self.effect, self.you = kind, players, area, host, effect, you
        self.now = self.step = 0.0
        self.effects, self.clicked, self.found = [], [], []
        self.floor = area.bottom() - HIGH + 2
        self.over = False
        for a in players:
            self.clean(a)
        self.play = {"fight": fight, "tag": tag, "hide": hide, "race": race, "dance": dance, "ball": ball, "pyramid": pyramid, "conga": conga}[kind](self)

    @staticmethod
    def clean(a):
        a.flip, a.turn, a.shift, a.mark, a.air, a.lift, a.alpha = False, 0.0, (0, 0), "", 0.0, 0.0, 1.0

    def tick(self, now, step):
        """One picture. False when the game is over."""
        self.now, self.step = now, step
        try:
            next(self.play)
        except StopIteration:
            self.end()
        except Exception as e:
            print(f"[GAME] {self.kind}: {type(e).__name__}: {e}")
            self.end()
        for a in self.players:
            a.at = QPointF(min(max(a.at.x(), self.area.left()), self.area.right() - WIDE), min(max(a.at.y(), self.area.top()), self.floor))
        for e in self.effects[:]:
            if e.until and now > e.until:
                self.drop(e)
            else:
                e.follow(now)
        return not self.over

    def end(self):
        self.over = True
        for a in self.players:
            self.clean(a)
        for e in self.effects[:]:
            self.drop(e)

    # ---------------------------------------------------------------- what the games are made of
    def add(self, kind, at=None, seconds=0, text="", who=None):
        e = self.effect(kind, text)
        e.where, e.who, e.began, e.until = at, who, self.now, self.now + seconds if seconds else 0
        e.follow(self.now)
        self.effects.append(e)
        return e

    def drop(self, e):
        if e in self.effects:
            self.effects.remove(e)
            e.close()

    def say(self, a, text, seconds=1.7):
        for e in self.effects[:]:
            if e.who is a and e.kind == "say":
                self.drop(e)
        self.add("say", None, seconds, text, a)

    def walk(self, a, to, speed):
        """One step towards `to`, running. True when there."""
        way, far = to - a.at, _far(a.at, to)
        go = speed * self.step
        if far <= max(go, 1):
            a.at, a.air, a.pose = QPointF(to), 0.0, IDLE
            return True
        a.at += way * (go / far)
        if abs(way.x()) > 4:
            a.flip = way.x() < 0
        a.pose, a.air = (RUN if int(self.now * 9) % 2 else RUN2), 7 * abs(math.sin(self.now * 14))
        return False

    def to(self, goals, speed=520, seconds=6):
        """All of them run to their places"""
        end, left = self.now + seconds, dict(goals)
        while left and self.now < end:
            for a in list(left):
                if self.walk(a, left[a], speed):
                    del left[a]
            yield
        for a, place in goals.items():
            a.at, a.air, a.pose, a.flip = QPointF(place), 0.0, IDLE, False

    def wait(self, seconds, each=None):
        began = self.now
        while self.now < began + seconds:
            if each:
                each((self.now - began) / seconds)
            yield
        if each:
            each(1.0)

    def throw(self, flights, seconds=.7, spin=0):
        """{agent: (to, height)}: through the air"""
        starts = {a: QPointF(a.at) for a in flights}

        def fly(p):
            for a, (to, high) in flights.items():
                a.at = starts[a] + (to - starts[a]) * p
                a.air, a.turn = high * math.sin(p * math.pi), spin * p * (1 if to.x() > starts[a].x() else -1)
        yield from self.wait(seconds, fly)
        for a in flights:
            a.air, a.turn = 0.0, 0.0

    def cheer(self, *who, mark=""):
        for a in who:
            a.pose, a.flip, a.mark = (HAPPY if int(self.now * 6 + id(a) % 3) % 2 else HAPPY2), False, mark
            a.air = 12 * abs(math.sin(self.now * 7 + id(a) % 7))

    def row(self, who, gap=78):
        """Places next to each other in the middle of the floor"""
        gap = min(gap, (self.area.width() - WIDE) / max(1, len(who) - 1))
        left = self.area.center().x() - WIDE / 2 - gap * (len(who) - 1) / 2
        return {a: QPointF(left + n * gap, self.floor) for n, a in enumerate(who)}


# -------------------------------------------------------------------- the games
def fight(s):
    a, b = s.players[:2]
    x = min(max((a.at.x() + b.at.x()) / 2, s.area.left() + 190), s.area.right() - 260)
    if a.at.x() > b.at.x():
        a, b = b, a
    yield from s.to({a: QPointF(x - 46, s.floor), b: QPointF(x + 46, s.floor)}, 620)
    for who in (a, b):
        who.pose, who.mark = ANGRY, "angry"
    b.flip = True
    shout, back = random.choice(INSULTS)

    def shake(_):
        for who, side in ((a, 1), (b, -1)):
            who.turn = side * (4 + 2 * math.sin(s.now * 34))
    s.say(a, shout, 1.8)
    yield from s.wait(1.6, shake)
    s.say(b, back, 1.8)
    yield from s.wait(1.6, shake)
    for who, other, side, noise in ((a, b, 1, "BONK!"), (b, a, -1, "POW!"), (a, b, 1, "CLANG!")):
        start, hurt = QPointF(who.at), QPointF(other.at)
        who.pose = PUNCH
        s.add("pow", QPointF(other.at.x() + WIDE / 2, other.at.y() + 18), .55, noise)

        def hit(p):
            who.at = start + QPointF(side * 26 * math.sin(p * math.pi), 0)
            other.at, other.turn = hurt + QPointF(side * 16 * math.sin(p * math.pi), 0), side * 20 * math.sin(p * math.pi)
        yield from s.wait(.42, hit)
        who.pose = ANGRY
    middle = QPointF(x + WIDE / 2, s.floor + 40)
    s.add("cloud", middle, 2.8)

    def brawl(p):                                            # in the cloud: an arm, a leg, a face now and then
        for who, side in ((a, -1), (b, 1)):
            q = s.now * 9 + side
            who.at = QPointF(x + side * 30 * math.sin(q), s.floor - 14 * abs(math.cos(q * .7)))
            who.turn, who.flip = 50 * math.sin(q * 1.3), side * math.sin(q) > 0
            who.pose = (PUNCH, DIZZY, WOW, ANGRY)[int(s.now * 7 + side) % 4]
    yield from s.wait(2.7, brawl)
    winner, loser = random.sample((a, b), 2)
    side = -1 if loser is a else 1
    for who in (a, b):
        who.mark, who.flip = "", False
    loser.pose, winner.pose = DIZZY, WOW
    yield from s.throw({loser: (QPointF(x + side * 150, s.floor), 90), winner: (QPointF(x - side * 90, s.floor), 50)}, .75, 360)
    loser.pose, loser.mark = DIZZY, "stars"
    s.say(winner, "I win!", 1.6)

    def after(p):
        s.cheer(winner)
        loser.turn = 9 * math.sin(s.now * 5)
    yield from s.wait(2, after)
    winner.air, loser.turn = 0, 0
    s.say(loser, "Ow. My circuits...", 1.5)
    loser.pose, loser.mark, winner.pose = SAD, "", IDLE
    yield from s.wait(1.5)
    yield from s.to({winner: loser.at + QPointF(-side * 62, 0)}, 260)
    s.say(winner, random.choice(["Sorry. Friends?", "Sorry. Are you okay?", "You can have the bolt."]), 1.7)
    yield from s.wait(1.4)
    s.say(loser, random.choice(["Friends!", "Okay. Friends.", "Fine. But I'm still right."]), 2)
    for who in (a, b):
        who.pose, who.mark = LOVE, "heart"
    yield from s.wait(2.2)


def tag(s):
    it, safe, pause = random.choice(s.players), None, s.now + 1.2
    speed = {a: QPointF() for a in s.players}
    end, catches = s.now + 34, 0
    it.mark = "it"
    s.say(it, "I'm it!")
    while s.now < end and catches < 7:
        for a in s.players:
            push = QPointF()
            if a is it:
                prey = min((p for p in s.players if p is not it and p is not safe), key=lambda p: _far(p.at, it.at), default=safe)
                if s.now > pause:
                    push = (prey.at - a.at) * (1 / max(1, _far(prey.at, a.at)))
                    if _far(prey.at, a.at) < 44:
                        s.add("pow", QPointF(prey.at.x() + WIDE / 2, prey.at.y() + 20), .5, "TAG!")
                        it.mark, prey.mark, safe, it, pause = "", "it", it, prey, s.now + 1.1
                        catches += 1
                        s.say(it, random.choice(["Hey!", "Not fair!", "Now run!", "I tripped!", "Oh come on!"]), 1.1)
                        break
                top = 430
            else:
                far = _far(a.at, it.at)
                if far < 420:
                    push += (a.at - it.at) * (1.5 / max(20, far))
                for lo, hi, x in ((s.area.left(), s.area.right() - WIDE, True), (s.area.top() + 20, s.floor, False)):      # not into a corner
                    at = a.at.x() if x else a.at.y()
                    wall = max(0, 1 - (at - lo) / 150) - max(0, 1 - (hi - at) / 150)
                    push += QPointF(wall * 1.7, 0) if x else QPointF(0, wall * 1.7)
                for other in s.players:
                    if other is not a and other is not it and _far(a.at, other.at) < 90:
                        push += (a.at - other.at) * (.5 / max(20, _far(a.at, other.at)))
                turn = s.now * .9 + id(a) % 9
                push += QPointF(math.cos(turn), math.sin(turn * 1.3)) * .35
                top = 330
            speed[a] += (push * top - speed[a]) * min(1, s.step * 5)
            pace = math.hypot(speed[a].x(), speed[a].y())
            if pace > top:
                speed[a] *= top / pace
            a.at += speed[a] * s.step
            if a is it and s.now <= pause:
                a.pose, a.air = WOW, 0
            elif pace > 60:
                a.pose, a.flip, a.air = (RUN if int(s.now * 9) % 2 else RUN2), speed[a].x() < 0, 5 * abs(math.sin(s.now * 14))
            else:
                a.pose, a.flip, a.air = HAPPY, False, 0
        yield
    for a in s.players:
        a.mark = ""
    s.say(it, "Again! I want to win!", 2.2)
    it.pose, it.air = SAD, 0
    yield from s.wait(2.2, lambda p: s.cheer(*(a for a in s.players if a is not it)))


def _places(s):
    """Where somebody can hide: (place, how the picture is moved inside its window, so an edge cuts it off)"""
    area, window = s.area, s.host.window()
    spots = [(QPointF(area.left(), area.top() + area.height() * y), (-44, 0)) for y in (.22, .55)] + [(QPointF(area.right() - WIDE, area.top() + area.height() * y), (44, 0)) for y in (.35, .7)] \
        + [(QPointF(area.left() + area.width() * x, s.floor), (0, 46)) for x in (.1, .34, .6, .86)]
    random.shuffle(spots)
    if window and window.top() - HIGH > area.top() and window.width() > 300:                                                      # only the eyes above your window
        spots = [(QPointF(window.left() + window.width() * x, window.top() - HIGH), (0, 42)) for x in random.sample((.15, .45, .75), 2)] + spots
    return spots


def hide(s):
    spots, hidden = _places(s), {}
    players = random.sample(s.players, len(s.players))
    for a in players[:-1] if len(players) > 2 else players:
        hidden[a] = spots.pop(0)
    if len(players) > 2:                                     # one is bad at this
        hidden[players[-1]] = (QPointF(s.area.center().x() + random.randint(-90, 0), s.floor), (0, 0))
    s.host.gesture("count")
    began, left, spoken = s.now, dict(hidden), 6
    while s.now < began + 5.2 or left and s.now < began + 8:
        number = max(1, 5 - int(s.now - began))
        if number < spoken:
            spoken = number
            s.host.bubble(f"{number}...")
        for a in list(left):
            place, shift = left[a]
            if s.walk(a, place, 560):
                a.shift, a.flip, a.pose = shift, False, IDLE if shift != (0, 0) else HIDING
                del left[a]
        yield
    for a, (place, shift) in hidden.items():
        a.at, a.shift, a.pose, a.air, a.flip = QPointF(place), shift, IDLE if shift != (0, 0) else HIDING, 0.0, False
    s.host.bubble("Ready or not, here I come!" if not s.you else "Ready! Find them and click them.")
    began, s.clicked = s.now, []

    def blink():
        for a in hidden:
            if a not in s.found and a.shift != (0, 0):
                a.pose = BLINK if (s.now + id(a) % 5) % 3 < .14 else LEFT if (s.now * .4 + id(a) % 7) % 2 < .6 else RIGHT if (s.now * .4 + id(a) % 7) % 2 > 1.5 else IDLE

    def caught(a):
        place, shift = hidden[a]
        a.shift, a.pose = (0, 0), WOW
        s.found.append(a)
        s.say(a, random.choice(["You got me!", "How did you see me?", "Aww!", "I sneezed, didn't I?", "My antenna!"]) if shift != (0, 0) else "But my eyes were closed!", 1.6)
    if s.you:
        while len(s.found) < len(hidden) and s.now < began + 60:
            for a in s.clicked:
                if a in hidden and a not in s.found:
                    caught(a)
            s.clicked = []
            blink()
            s.found and s.cheer(*s.found)
            yield
        seconds = int(s.now - began)
        if len(s.found) == len(hidden):
            s.host.say(f"You found all {len(hidden)} in {seconds} seconds!")
        else:
            s.host.say(f"Time's up! {len(hidden) - len(s.found)} of them are still hiding.")
    else:
        order = sorted(hidden, key=lambda a: (hidden[a][1] != (0, 0), random.random()))      # the one who stands in the open goes first
        for n, a in enumerate(order[:-1]):
            s.host.fly(a.at + QPointF(WIDE / 2, HIGH / 2))
            until = s.now + 3
            yield
            while s.host.flying() and s.now < until:
                blink()
                s.found and s.cheer(*s.found)
                yield
            s.host.bubble(random.choice([f"Found you, {a.title}!", f"There you are, {a.title}!", f"I see you, {a.title}!"]))
            caught(a)
            yield from s.wait(.9, lambda p: (blink(), s.cheer(*s.found)))
        last = order[-1]
        s.host.bubble(f"Where is {last.title}? I give up!")
        yield from s.wait(1.6, lambda p: (blink(), s.cheer(*s.found)))
        s.found.append(last)
        last.shift = (0, 0)
        s.say(last, "I'm the best hider!", 2)
    for a in hidden:
        a.shift = (0, 0)
    yield from s.wait(2.2, lambda p: s.cheer(*hidden))


def race(s):
    lanes = {a: n for n, a in enumerate(s.players)}
    start, finish, slant = s.area.left() + 10, s.area.right() - 150, 24      # a slanting start and finish: everybody is seen, and runs as far
    yield from s.to({a: QPointF(start + n * slant, s.floor - 12 * (len(lanes) - 1 - n)) for a, n in lanes.items()}, 900)
    flag = s.add("flag", QPointF(finish + 90, s.floor + HIGH - 62))
    for word in ("Ready...", "Set...", "GO!"):
        s.host.bubble(word)
        yield from s.wait(.8)
    pace, change, down, order = {a: 330.0 for a in lanes}, 0, {}, []
    stumbles, when = random.choice(s.players), s.now + random.uniform(1, 2.2)
    end = s.now + 20
    while len(order) < len(lanes) and s.now < end:
        if s.now > change:
            change = s.now + .6
            pace = {a: random.uniform(250, 430) for a in lanes}
        if stumbles and s.now > when and stumbles not in order:
            down[stumbles] = s.now + 1.1
            s.say(stumbles, "Whoops!", 1)
            stumbles = None
        for a, n in lanes.items():
            if a in order:
                s.cheer(a, mark="medal" if a is order[0] else "")
            elif s.now < down.get(a, 0):
                a.pose, a.turn, a.air, a.mark = DIZZY, 70, 0, "stars"
            else:
                a.turn, a.mark = 0.0, ""
                if s.walk(a, QPointF(finish + 60 - (len(lanes) - 1 - n) * slant, a.at.y()), pace[a]):
                    order.append(a)
                    if len(order) == 1:
                        s.add("confetti", QPointF(a.at.x() + 35, a.at.y() + 10), 1.6)
                        s.host.say(f"{a.title} wins!")
        yield
    s.drop(flag)
    yield from s.wait(1.6, lambda p: s.cheer(*order[:1], mark="medal"))


def dance(s):
    places = s.row(s.players)
    yield from s.to(places, 700)
    s.host.gesture("dance")
    moves, again = 0, s.now + 3

    def party(p):
        nonlocal moves, again
        if s.now > again:
            again, moves = s.now + 3, moves + 1
            s.host.gesture(random.choice(("dance", "spin", "jump", "flip")))
        for n, a in enumerate(s.players):
            beat = s.now * 7
            a.pose, a.mark = (HAPPY if int(beat / math.pi + n) % 2 else HAPPY2), "note" if (n + moves) % 3 == 0 else ""
            if moves % 4 == 0:                               # a wave through the row
                a.air, a.turn = 34 * max(0, math.sin(beat - n * .7)), 0
            elif moves % 4 == 1:                             # swaying
                a.air, a.turn = 5 * abs(math.sin(beat)), 17 * math.sin(beat / 2)
            elif moves % 4 == 2:                             # somersaults, one after the other
                q = min(1, max(0, (s.now - again + 3) * 1.2 - n * .22))
                a.air, a.turn = 62 * math.sin(q * math.pi), 360 * q
            else:                                            # two by two
                a.air, a.turn = 16 * abs(math.sin(beat + n % 2 * math.pi / 2)), 0
                a.at = places[a] + QPointF((12 if n % 2 else -12) * math.sin(beat / 2), 0)
    yield from s.wait(12, party)


def ball(s):
    places = s.row(s.players, 120)
    yield from s.to(places, 700)
    has = s.players[0]
    it = s.add("ball", QPointF(has.at.x() + 35, has.at.y()))
    for n in range(12):
        to = random.choice([a for a in s.players if a is not has])
        start, goal = QPointF(has.at.x() + 35, has.at.y()), QPointF(to.at.x() + 35, to.at.y() + 4)
        high, miss = random.uniform(120, 260), n == 11 or n > 3 and random.random() < .2
        has.pose, has.flip = PUNCH if n else HAPPY, goal.x() < start.x()

        def fly(p):
            it.where = start + (goal - start) * p + QPointF(0, -high * math.sin(p * math.pi))
            it.spin = p * 540
            for a in s.players:
                if a is not has:
                    a.pose, a.flip = LEFT if it.where.x() < a.at.x() else RIGHT, False
            to.pose = WOW if p > .55 else to.pose
            to.air = 16 * max(0, p - .7) / .3 if not miss else 0
        yield from s.wait(.95, fly)
        to.air = 0
        if miss:
            s.add("pow", QPointF(goal.x(), goal.y() + 12), .6, "BOINK!")
            to.pose, to.mark = DIZZY, "stars"
            s.say(to, random.choice(["Ow!", "My eye!", "I wasn't ready!"]), 1.3)
            off = goal + QPointF(random.choice((-60, 60)), 0)

            def bounce(p):
                it.where = goal + (off - goal) * p + QPointF(0, HIGH * .7 * p - 60 * abs(math.sin(p * math.pi * 2)) * (1 - p))
                to.turn = 12 * math.sin(s.now * 6)
            yield from s.wait(1.5, bounce)
            to.turn, to.mark = 0, ""
        has = to
    s.drop(it)
    yield from s.wait(1.6, lambda p: s.cheer(*s.players))


def pyramid(s):
    left, sizes = s.players[:], [1]
    while sum(sizes) + len(sizes) + 1 <= len(left):          # 1 on top, 2 under that ...
        sizes.append(len(sizes) + 1)
    if len(left) == 2:
        sizes = [1, 1]
    for n in range(1, len(left) - sum(sizes) + 1):           # ... and who is left over makes the lowest rows wider
        sizes[-n] += 1
    rows = [[left.pop() for _ in range(size)] for size in sizes]
    x, floors = s.area.center().x() - WIDE / 2, len(rows)
    yield from s.to(s.row(s.players, 90), 700)
    place = {}
    for level, row in enumerate(reversed(rows)):
        for n, a in enumerate(row):
            place[a] = QPointF(x + (n - (len(row) - 1) / 2) * 62, s.floor - level * 62)
        for a in row:
            a.pose = WOW
        yield from s.throw({a: (place[a], 70) for a in row}, .6)
        for a in row:
            a.pose = WORK
    top = rows[0][0]
    s.say(top, "Ta-da!", 2)
    s.host.gesture("proud")

    def sway(p):
        for level, row in enumerate(reversed(rows)):
            for a in row:
                a.at = place[a] + QPointF(level * 5 * (1 + 3 * p) * math.sin(s.now * (3 + 4 * p)), 0)
                a.pose = HAPPY if a is top and p < .6 else WOW if p > .6 else WORK
    yield from s.wait(3, sway)
    bottom = rows[-1][0]
    s.say(bottom, "I have to sneeze...", 1.2)
    yield from s.wait(1.1, lambda p: sway(1))
    s.add("pow", QPointF(bottom.at.x() + 35, bottom.at.y() + 20), .7, "ACHOO!")
    for a in s.players:
        a.pose = WOW
    yield from s.throw({a: (QPointF(x + (n - (len(s.players) - 1) / 2) * 96, s.floor), random.uniform(60, 130)) for n, a in enumerate(random.sample(s.players, len(s.players)))}, .8, 360)
    for a in s.players:
        a.pose, a.mark = DIZZY, "stars"

    def groan(p):
        for a in s.players:
            a.turn = 8 * math.sin(s.now * 5 + id(a) % 5)
    s.host.gesture("giggle")
    yield from s.wait(2.2, groan)


def conga(s):
    end, trail = s.now + 22, [QPointF(s.players[0].at)]
    while s.now < end:
        head = s.host.mouse() + QPointF(-WIDE / 2, 24)
        if _far(head, trail[0]) > 6:
            way = head - trail[0]
            trail.insert(0, trail[0] + way * min(1, 620 * s.step / _far(head, trail[0])))
            del trail[2000:]
        behind, n = 0.0, 0                                   # everyone walks the same way, 64 pixels behind the one in front
        for a in s.players:
            want = 64 * s.players.index(a)
            while n + 1 < len(trail) and behind < want:
                behind += _far(trail[n], trail[n + 1])
                n += 1
            goal, still = trail[n], _far(a.at, trail[n]) < 3
            if behind < want:                                # the line is still short: at rest next to each other
                goal = trail[n] + QPointF(-(want - behind) if trail[n].x() > s.area.center().x() else want - behind, 0)
                still = _far(a.at, goal) < 3
            s.walk(a, goal, 900)
            if still:
                a.pose, a.air = (HAPPY if int(s.now * 5 + want) % 2 else HAPPY2), 8 * abs(math.sin(s.now * 7 + want))
            a.turn = 9 * math.sin(s.now * 8 + want)
            a.mark = "note" if s.players.index(a) % 3 == int(s.now) % 3 else ""
        yield
