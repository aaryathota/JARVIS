"""
Which state the robot shows. Every state comes from something JARVIS is really doing; nothing here is on a script.
Pure Python (no window needed), so it can be tested.
"""

import re
import time

RESEARCHING = {"research", "news", "screen", "reading", "open_website", "weather", "directions", "restaurant", "maps",
               "check_email", "events_summary", "memory_recall", "check", "find_file", "clipboard", "briefing"}
WORKING = {"office", "design", "daily_clips", "youtube_shorts", "clip_live", "instagram_reels", "website_builder", "project_starter", "send_email",
           "media", "workflow", "system", "developer", "channel_management", "make_suggestions"}
# Commands that DO something, so finishing one is worth a smile (answering a question isn't)
DOES = WORKING - {"system", "developer", "make_suggestions"} | {"reminder", "todo", "calendar", "alerts", "expense", "memory_save",
                                                               "play_music"}
_FAILED = re.compile(r"\b(?:could ?n[o']?t|can(?:no|')t|failed|error|went wrong|didn't (?:open|work|send)|not available|unable)\b", re.I)
_LOST = re.compile(r"\b(?:didn't (?:catch|understand|get that)|don't understand|not sure what you|say (?:that|it) again|rephrase)\b", re.I)

SLEEPY_AFTER = 6 * 60

# how he feels when nothing is going on, and what he does then (gestures of robot.js)
FEELINGS = {
    "playful": ["dance", "jump", "spin", "peekaboo", "hum", "wink", "flip"], "content": ["stretch", "hum", "peek", "wave", "wink", "sneeze"],
    "proud": ["proud", "dance", "wink", "flip"], "loved": ["love", "shy", "giggle"], "dizzy": ["dizzy"], "sulky": ["sulk", "shake", "angry"],
    "bored": ["sigh", "peekaboo", "sulk", "peek", "juggle"], "curious": ["peek", "read", "juggle"], "drowsy": ["yawn", "stretch", "sigh"],
}
BORED_AFTER = 150


def outcome(intent, replies, crashed=False, cancelled=False):
    """How a command ended: happy, error, confused or '' (nothing to show)"""
    said = " ".join(replies)
    if crashed:
        return "error"
    if cancelled or intent == "ignore":
        return ""
    if _LOST.search(said):
        return "confused"
    if intent in DOES | {"", "system", "quick"} and _FAILED.search(said):
        return "error"
    return "happy" if intent in DOES and said else ""


class Mood:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.asleep = self.dragging = self.speaking = self.question = self.talk_key = self.job = self.hovering = False
        self.command = None                 # None, or the intent of the running command ("" until it is known)
        self.active = clock()
        self._flash = ("", 0)               # a short-lived state: happy, error, confused, notification, curious
        self._hearing = 0
        self.restless = False               # bored enough to play around instead of dozing off
        self._feeling = ("", 0)

    def touch(self):
        self.active = self.clock()

    def hear(self):
        """A voice, not just background noise, is reaching the microphone"""
        self._hearing = self.clock() + 1.0
        self.touch()

    def flash(self, state, seconds):
        self._flash = (state, self.clock() + seconds)
        self.touch()

    def feel(self, name, seconds=240):
        self._feeling = (name, self.clock() + seconds)

    def feeling(self, hour=None):
        """From what really happened: being petted, shaken, a job done, how long you've been away, the time of day"""
        name, until = self._feeling
        if name and self.clock() < until:
            return name
        hour = time.localtime().tm_hour if hour is None else hour
        quiet = self.clock() - self.active
        if hour >= 23 or hour < 6:
            return "drowsy"
        if quiet > BORED_AFTER:
            return "bored"
        return ("playful", "content", "curious")[int(self.clock() // 300) % 3]

    def state(self):
        now = self.clock()
        flash = self._flash[0] if now < self._flash[1] else ""
        if self.asleep:
            return "sleeping"
        if self.dragging:
            return "dragged"
        if self.speaking:
            return "speaking"
        if flash in ("error", "confused"):
            return flash
        if self.question:
            return "curious"
        if self.talk_key:
            return "listening"
        if self.command is not None:
            return ("researching" if self.command in RESEARCHING else "working" if self.command in WORKING else "thinking")
        if now < self._hearing:
            return "listening"
        if flash:
            return flash
        if self.job:
            return "working"
        if self.hovering:
            return "curious"
        return "sleepy" if now - self.active > SLEEPY_AFTER and not self.restless else "idle"
