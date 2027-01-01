"""
Keyword intent fallback - used only when the AI intent router is unavailable.

Rules are checked IN ORDER and match whole words/phrases (regex word boundaries), so:
  * "upload reels from the latest video"  -> instagram_reels   (not news, because clips come first)
  * "send clips to insta"                 -> instagram_reels   (not email)
  * "close the tab"                       -> open_website      (not shutdown; only exact phrases stop JARVIS)
Called by: main.get_smart_intent()
"""

import re

# Phrases that shut JARVIS down. Must be the WHOLE command (after removing politeness words).
STOP_PHRASES = {"stop", "exit", "quit", "shutdown", "shut down", "goodbye", "bye", "bye jarvis",
                "stop jarvis", "exit jarvis", "quit jarvis", "shut down jarvis", "goodbye jarvis"}


def _has(text, words):
    return any(re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", text) for w in words)


def _strip(text, words):
    for w in sorted(words, key=len, reverse=True):
        text = re.sub(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# (intent, trigger words/phrases, target mode)
#   target mode: "command" = whole original command, "lower" = lowercased command,
#                "" = empty, or a callable(cmd_lower) -> target
RULES = [
    # --- content automation first: these commands often contain words like "latest"/"send"/"upload"
    ("daily_clips", ["run daily clips", "daily clips", "daily batch", "daily workflow", "youtube workflow",
                     "shorts workflow", "upload workflow", "start upload videos", "start uploading videos",
                     "start uploading", "start uploads", "start the uploads", "start upload",
                     # 30-day clipping plan
                     "today's plan", "todays plan", "run the plan", "start the plan", "daily plan",
                     "continue the plan", "continue today's plan", "continue the short", "continue plan", "resume the plan", "resume today's plan", "resume the short",
                     "restart the plan", "restart the short", "redo the short", "finish the short", "finish the plan", "make today's short", "make todays short",
                     "30 day plan", "30-day plan", "thirty day plan", "clipping plan", "plan workflow"], "command"),
    ("channel_management", ["add channel", "remove channel", "enable channel", "disable channel"], "command"),
    ("youtube_shorts", ["shorts", "youtube shorts", "make clips", "create clips", "clip this",
                        "clip a video", "proper video", "proper videos"], "command"),
    ("instagram_reels", ["instagram", "insta", "reel", "reels"], "command"),
    # --- communication / time
    ("check_email", ["check email", "check my email", "check emails", "check my emails", "read my emails", "inbox",
                     "unread"], ""),
    ("send_email", ["send email", "send an email", "send a mail", "email", "mail"], ""),
    ("reminder", ["reminder", "remind me", "remind", "alarm"], ""),
    ("news", ["news", "headlines"],
     lambda c: _strip(c, ["latest", "news", "headlines", "about", "on", "the", "show", "me", "read"]) or "general"),
    ("weather", ["weather", "temperature", "climate"],
     lambda c: _strip(c, ["weather", "temperature", "climate", "for", "in", "what's", "what", "is", "the", "today"])),
    ("play_music", ["play", "music", "spotify", "song"], ""),
    ("suggestions", ["suggest", "ideas", "how to", "tips", "best way", "what should", "guide me", "show me how"],
     lambda c: _strip(c, ["suggest", "ideas", "how to", "tips", "best way", "what should", "guide me", "show me how"])),
    ("website_builder", ["build website", "create website", "web app", "generate website", "app builder"], "lower"),
    ("make_suggestions", ["make", "create", "build", "design", "craft"],
     lambda c: _strip(c, ["make", "create", "build", "design", "craft", "can you help me", "how do i"])),
    ("memory_recall", ["recall", "what did i", "do you remember"], ""),
    ("memory_save", ["remember", "save this", "note this", "take a note"], "command"),
    ("restaurant", ["restaurant", "hungry", "lunch", "dinner", "food", "eat"],
     lambda c: next((x for x in ["indian", "chinese", "italian", "mexican", "thai", "japanese", "korean"]
                     if x in c), "")),
    ("directions", ["directions", "route to", "navigate", "go to"],
     lambda c: _strip(c, ["directions to", "directions", "route to", "navigate to", "navigate", "go to"])),
    ("project_starter", ["start project", "new project", "begin project", "project starter", "start a project"],
     lambda c: _strip(c, ["start", "new", "begin", "a", "project", "starter"])),
    ("maps", ["earth", "satellite", "maps"], ""),
    ("todo", ["todo", "to do", "task", "tasks"], "lower"),
    ("calendar", ["calendar", "schedule", "event", "meeting"], "lower"),
    ("expense", ["expense", "spending", "budget", "spent", "log expense"], "lower"),
    ("entertainment", ["joke", "trivia", "riddle", "game", "meditation"], "lower"),
    ("system_stats", ["system stats", "cpu usage", "memory usage", "disk usage", "what are my stats"], "lower"),
    ("system", ["screenshot", "screen record", "system info", "disk space", "backup", "processes"], "lower"),
    ("media", ["download", "convert", "qr code", "audio"], "lower"),
    ("developer", ["code", "programming", "api test", "debug", "format code", "git", "explain code"], "lower"),
    ("aiml", ["sentiment", "analyze", "spam", "translate", "image recognition", "this picture", "this image", "on my screen"], "lower"),
    ("communication", ["sms", "whatsapp", "call", "message", "text"], "lower"),
    ("workflow", ["workflow", "workflows", "macro", "command chain", "save commands"], "lower"),
    ("events_summary", ["what happened", "event summary", "while i was away", "what did i miss"], "lower"),
    ("alerts", ["set alert", "create alert", "new alert", "alert me"], "lower"),
    ("dashboard", ["dashboard", "show me stats"], "lower"),
    ("open_website", ["open", "website", "browser", "visit", "close"], ""),
    ("decision", ["should i", "advise", "advice"], "command"),
]


def is_stop_command(command):
    c = re.sub(r"\b(please|now|jarvis,?)\b", " ", (command or "").lower())
    c = re.sub(r"[^a-z ]", "", re.sub(r"\s+", " ", c)).strip()
    return c in STOP_PHRASES or (command or "").lower().strip() in STOP_PHRASES


_NUMBER_WORDS = {"one": 1, "a": 1, "single": 1, "two": 2, "to": 2, "too": 2, "couple": 2, "three": 3,
                 "four": 4, "for": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def video_count(command, maximum=10):
    """Number of videos asked for in a command, or None.
    'start today's youtube workflow with 3 videos' -> 3, '... with five shorts' -> 5."""
    c = (command or "").lower()
    m = re.search(r"\b(\d{1,2})\s*(?:videos?|shorts?|clips?|uploads?)\b", c) or \
        re.search(r"\bwith\s+(\d{1,2})\b", c)
    if not m:
        m = re.search(r"\b(" + "|".join(_NUMBER_WORDS) + r")\s+(?:videos?|shorts?|clips?|uploads?)\b", c)
        if m:
            return max(1, min(_NUMBER_WORDS[m.group(1)], maximum))
        return None
    return max(1, min(int(m.group(1)), maximum))


def detect(command):
    """Return {"intent", "target", "confidence"} using ordered whole-word keyword rules."""
    original = (command or "").strip()
    c = original.lower()
    if is_stop_command(original):
        return {"intent": "stop_system", "target": "", "confidence": 1.0}
    for intent, words, mode in RULES:
        if _has(c, words):
            if callable(mode):
                target = mode(c)
            elif mode == "command":
                target = original
            elif mode == "lower":
                target = c
            else:
                target = ""
            return {"intent": intent, "target": target, "confidence": 1.0}
    return {"intent": "unknown", "target": "", "confidence": 0.0}
