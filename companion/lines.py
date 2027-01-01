"""Things the robot says in his small bubble. Short, and only when something really happened."""

import random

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
_last = {}


def line(kind):
    options = [text for text in LINES[kind] if text != _last.get(kind)] or LINES[kind]
    _last[kind] = random.choice(options)
    return _last[kind]
