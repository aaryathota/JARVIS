"""The robot's settings, kept in companion.json next to main.py (not in git)."""

import json
import os

FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "companion.json")

DEFAULTS = {
    "welcomed": False,             # first-run card shown
    "ai": "auto",                  # auto | groq | claude
    "listen": "always",            # always | push
    "size": 1.0,                   # 0.7 - 1.5
    "movement": "playful",         # still | gentle | playful
    "energy": 0.8,                 # animation intensity, 0 - 1
    "talkative": True,             # small speech bubbles of his own
    "notice": True,                # comment when you've been watching, studying or coding for long
    "silly": True,                 # play around when you haven't needed him for a while
    "quiet": False,                # do not disturb
    "hide_fullscreen": True,
    "voice_on": True,
    "voice_id": "",
    "voice_rate": 220,
    "voice_volume": 1.0,
    "learn": True,                 # pick up lasting facts from conversation
    "private_windows": None,       # None = the list in screen_reader.py
    "key_toggle": "ctrl+alt+j",
    "key_talk": "ctrl+alt+space",
    "key_panel": "ctrl+alt+h",
    "place": None,                 # {"screen": name, "x": 0-1, "y": 0-1}
}
LIMITS = {"size": (0.7, 1.5), "energy": (0, 1), "voice_rate": (120, 320), "voice_volume": (0, 1)}
CHOICES = {"ai": ("auto", "groq", "claude"), "listen": ("always", "push"), "movement": ("still", "gentle", "playful")}


def load():
    try:
        with open(FILE, encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        saved = {}
    values = dict(DEFAULTS)
    for key, value in saved.items() if isinstance(saved, dict) else ():
        if key in DEFAULTS and (fixed := clean(key, value)) is not None:
            values[key] = fixed
    return values


def clean(key, value):
    """A safe version of the value, or None if it makes no sense"""
    if key in LIMITS:
        low, high = LIMITS[key]
        if not isinstance(value, (int, float)):
            return None
        value = min(high, max(low, value))
        return int(value) if isinstance(DEFAULTS[key], int) else round(float(value), 3)
    if key in CHOICES:
        return value if value in CHOICES[key] else None
    if isinstance(DEFAULTS[key], bool):
        return bool(value)
    if key == "private_windows":
        return [str(w).strip().lower() for w in value if str(w).strip()][:60] if isinstance(value, list) else None
    if key == "place":
        return value if isinstance(value, dict) else None
    return str(value)[:200]


def save(values):
    temp = FILE + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(values, f, indent=2)
    os.replace(temp, FILE)
