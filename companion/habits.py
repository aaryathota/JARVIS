"""
What you've been doing for a long time, from the titles of your windows. It stays in memory on this PC: titles are never
saved, sent anywhere or given to an AI, and windows on the private list aren't counted. Pure Python, so it can be tested.
"""

import re
import time

KINDS = [                       # the first one that fits: a lecture on YouTube is studying
    ("study", r"lecture|tutorial|full course|coursera|udemy|khan ?academy|nptel|unacademy|physics wallah|gate smashers|syllabus|\bexam|assignment|"
              r"question paper|lab manual|\bviva\b|leetcode|hackerrank|geeksforgeeks|w3schools|\bstudy|\bchapter \d|\bunit \d|\.pdf\b"),
    ("video", r"youtube|netflix|prime video|hotstar|twitch"),
    ("social", r"instagram|facebook|reddit|tiktok|/ x\b"),
    ("code", r"visual studio|pycharm|github|\.py\b|\.js\b|\.html\b"),
    ("writing", r"\bword\b|google docs|notion|powerpoint|google slides|google sheets|excel"),
]
NAMES = {"study": "studying", "video": "watching videos", "social": "on social media", "code": "coding", "writing": "working on documents"}
MARKS = {"study": (50, 100, 150), "video": (30, 60, 120, 180), "social": (20, 45, 90), "code": (60, 120, 180)}      # minutes in one go
LONG = {"video": 3600}          # nobody touches the mouse during a film
AWAY, BREAK, GAP = 240, 300, 8 * 60


def kind_of(title):
    return next((kind for kind, words in KINDS if re.search(words, title, re.I)), "")


def spell(seconds):
    minutes = max(1, round(seconds / 60))
    hours, rest = divmod(minutes, 60)
    parts = [f"{hours} hour{'s' if hours > 1 else ''}" if hours else "", f"{rest} minute{'s' if rest != 1 else ''}" if rest else ""]
    return " and ".join(p for p in parts if p)


class Habits:
    def __init__(self):
        self.day, self.total, self.run, self.seen, self.said = None, {}, {}, {}, {}
        self.last = self.quiet_until = self.open_since = 0
        self.open_told = self.drift_told = False

    def look(self, front, titles=(), idle=0, may=True, now=None, hour=None):
        """Call it every few seconds with the title in front and all titles. Returns (gesture, words) when something is worth saying."""
        now = time.time() if now is None else now
        clock = time.localtime(now)
        hour = clock.tm_hour if hour is None else hour
        if self.day != clock.tm_yday:
            self.day, self.total = clock.tm_yday, {}
        step, self.last = min(15, max(0, now - self.last)), now
        if any("youtube" in t.lower() for t in titles):
            self.open_since = self.open_since or now
        else:
            self.open_since, self.open_told = 0, False
        kind = kind_of(front)
        if not kind or idle > LONG.get(kind, AWAY):
            return None
        for other in [k for k, t in self.seen.items() if now - t > BREAK]:         # you stopped doing that
            del self.seen[other]
            if other != "study" or now - self.last_study > 3600:
                self.run.pop(other, None)
            self.said.pop(other, None)
        if kind == "study":
            self.last_study, self.drift_told = now, False
        self.seen[kind] = now
        self.total[kind] = self.total.get(kind, 0) + step
        self.run[kind] = self.run.get(kind, 0) + step
        if not may or now < self.quiet_until:
            return None
        found = self._remark(kind, now, hour)
        if found:
            self.quiet_until = now + GAP
        return found

    last_study = 0

    def _remark(self, kind, now, hour):
        spent, studied = self.run[kind], self.run.get("study", 0)
        if kind in ("video", "social") and studied > 20 * 60 and spent > 10 * 60 and not self.drift_told:
            self.drift_told = True
            return "peek", f"{spell(studied)} of studying, then {spell(spent)} of break. Shall we go back to it?"
        if kind != "video" and self.open_since and now - self.open_since > 3600 and spent > 20 * 60 and not self.open_told:
            self.open_told = True
            return "peek", f"YouTube has been open for {spell(now - self.open_since)} while you're {NAMES[kind]}. Say “Jarvis, close YouTube” if you're done with it."
        mark = max((m for m in MARKS.get(kind, ()) if spent >= m * 60), default=0)
        if mark <= self.said.get(kind, 0):
            return None
        self.said[kind] = mark
        long = spell(spent)
        if kind == "video":
            if hour < 5:
                return "yawn", f"{long} of videos, and it's the middle of the night. One more, then bed?"
            return ("peek", f"{long} of videos already. Is it a good one?") if mark < 60 else ("sigh", f"That's {long} of videos now. Time to stretch your legs?")
        if kind == "social":
            return "peek", f"You've been scrolling for {long}. Found anything good?"
        if kind == "study":
            return "proud", f"{long} of studying. I'm impressed! Take five minutes and drink some water."
        return "stretch", f"{long} of coding. Stand up for a minute, the bugs will wait."

    def told(self, words):
        """The answer to "how long have I been on YouTube", "how long did I study today", "what have I been doing today" """
        kind = next((k for k, w in (("study", "stud"), ("video", "youtube|video|watch|netflix"), ("social", "instagram|reddit|social|scroll"),
                                    ("code", "cod|program")) if re.search(w, words)), "")
        if kind:
            spent, now = self.total.get(kind, 0), self.run.get(kind, 0)
            if spent < 60:
                return f"I haven't seen you {NAMES[kind]} today. I only count while I'm open."
            return f"{spell(spent)} {NAMES[kind]} today" + (f", {spell(now)} of it in one go." if 60 < now < spent - 60 else ".")
        parts = [f"{spell(s)} {NAMES[k]}" for k, s in sorted(self.total.items(), key=lambda x: -x[1]) if s >= 60]
        return "Since I've been open today: " + ", ".join(parts) + "." if parts else "I haven't been watching long enough to say."


today = Habits()
