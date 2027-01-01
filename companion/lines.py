"""Things the robot says in his small bubble. Short, and only when something really happened."""

import random
import re

LINES = {
    "wake": ["Hey! I'm back. What are we doing today?", "Good nap. What's first?", "I'm up! What do you need?"],
    "morning": ["Good morning! What's the plan?"],
    "evening": ["Good evening. What are we working on?"],
    "sleep": ["Okay, resting. Call me if you need me.", "Mic's off. Nap time."],
    "click": ["Hmm? Need something?", "I'm here. What's up?", "Yes?"],
    "pet": ["Hehe, that tickles.", "Okay, okay. I'm awake.", "You again? I like it."],
    "drop": ["Nice spot.", "I can see everything from here.", "Cosy."],
    "researching": ["Ooh, interesting. Let's investigate.", "Let me look into that."],
    "working": ["On it.", "Leave this one to me."],
    "done": ["Done! That was easy.", "All finished."],
    "unclear": ["I missed that. One more time?", "Say that again?"],
    "file": ["Ooh, a file. Let me read it."],
}
# what he says when he comes to look at what you're doing, by words in the window's title
WATCHING = [
    (r"visual studio|code|\.py|\.js|github|pycharm", ["Ooh, code. Does it work?", "Need a second pair of eyes?"]),
    (r"youtube|netflix|prime video|twitch", ["What are we watching?", "Scoot over, I want to see too."]),
    (r"spotify|music", ["Good tune?", "Turn it up!"]),
    (r"word|docs|notion|powerpoint|slides", ["Writing something good?", "You've got this."]),
    (r"excel|sheets", ["So many little boxes."]),
]
ANYTHING = ["What are we doing?", "Looks interesting.", "Just having a look around."]
_last = {}


def about(title):
    return random.choice(next((lines for words, lines in WATCHING if re.search(words, title, re.I)), ANYTHING))


def line(kind):
    options = [text for text in LINES[kind] if text != _last.get(kind)] or LINES[kind]
    _last[kind] = random.choice(options)
    return _last[kind]
