"""
Everyday helpers: how far the Short is, files on this PC, the text you copied, typing for you, your day in one answer, focus time,
small games, and "are you sure?". handle() returns True when it dealt with the command; skills.py calls it before the AI router.
"""

import os
import random
import re
import time

import checker
import clipboard
import desktop_control as pc
import jarvis_events
import long_memory
import recent
import tasks


def handle(c, say):
    """c: the command without "hey jarvis", in the capitals you used"""
    low = re.sub(r"[^\w\s]", "", c.lower()).strip()
    return any(feature(c, low, say) for feature in (_progress, _sure, _focus, _brief, _copied, _type, _files, _play))


def _intent(name):
    jarvis_events.emit("intent", name=name)


# ---------------------------------------------------------------- the Short that is being made
_VIDEO = r"(?:(?:todays?|the|my|our|your|youtube|plan) )*(?:shorts?|videos?|uploads?|uploading|clips?|plans?)(?: shorts?)?"


def _progress(_, low, say):
    if not re.fullmatch(rf"(?:how (?:long|much)\b(?=.*\b(?:till|until|til|before|left|longer|more|remaining|take|takes)\b).*\b{_VIDEO}\b.*"
                        rf"|(?:whats |what is |show(?: me)? |tell me )?(?:the )?(?:progress|status)(?: (?:of|on|for) {_VIDEO})?"
                        rf"|(?:hows|how is|how are|whats happening with|what happened (?:to|with)) {_VIDEO}(?: (?:going|doing|coming(?: along)?))?"
                        rf"|(?:is|are|did|have|has) (?:you )?(?:uploaded? |finish(?:ed)? |upload )?{_VIDEO}(?: (?:is|are|get|been))*(?: (?:done|ready|uploaded?|finished|up|live|out|posted))?(?: yet| now)?"
                        rf"|when (?:will|is|does|do) {_VIDEO} (?:be |get |go |going )*(?:done|ready|uploaded|finished|up|live|out|public|posted))", low):
        return False
    _intent("progress")
    import clip_plan
    import job_status
    say(job_status.describe() or clip_plan.today_line())
    return True


def _sure(_, low, say):
    if not re.fullmatch(r"are you (?:sure|certain)(?: about (?:that|this|it)| (?:that )?you (?:did|made|got) .*)?|(?:check|verify) (?:(?:the |all )?(?:others?|everyones?|their|agents?|my|your|the) )+(?:last )?(?:work|job|answer)s?(?: .*)?|(?:double |re)?check (?:that|this|it|your (?:last )?answer)(?: again)?(?: for mistakes)?"
                        r"|verify (?:that|this|it|your answer)|is (?:that|this) (?:true|right|correct)|(?:are|were) you right", low):
        return False
    _intent("check")
    checker.last_answer(say)
    return True


# ---------------------------------------------------------------- focus time
focus = {"until": 0, "on": ""}


def _focus(_, low, say):
    if re.fullmatch(r"how (?:long|much (?:time|longer))(?: is)?(?: left)?(?: (?:in|of|on) (?:my )?(?:focus|session|timer).*)?|(?:stop|end|cancel) (?:the |my )?focus(?: (?:time|session|mode))?", low):
        left = focus["until"] - time.time()
        if left <= 0:
            return False
        if low.startswith("how"):
            say(f"About {max(1, round(left / 60))} min of focus left.")
        else:
            focus["until"] = 0
            jarvis_events.emit("focus", on=False)
            say("Focus time is over early. That still counts.")
        return True
    m = re.fullmatch(r"(?:(?:start|begin|set|do) )?(?:an? |the |my )?(?:(\d{1,3}) ?(?:minutes?|mins?) )?(?:(?:of|for) )?(?:help me )?(?:focus|pomodoro|deep work)(?: (?:time|session|mode|timer))?"
                     r"(?: (?:for|of) (?:(\d{1,3}) ?(?:minutes?|mins?)|(an hour)|(half an hour)))?(?: (?:on|for|to) (.+))?", low)
    if not m:
        return False
    minutes = min(180, max(1, int(m[1] or m[2] or (60 if m[3] else 30 if m[4] else 25))))
    _intent("focus")
    what = f" on {m[5]}" if m[5] else ""
    focus.update(until=time.time() + minutes * 60, on=m[5] or "")
    say(f"{minutes} minute{'s' if minutes > 1 else ''} of focus{what}. I'll keep quiet until then.")
    mine = focus["until"]

    def wait():
        jarvis_events.emit("focus", on=True)
        try:
            while (left := mine - time.time()) > 0 and focus["until"] == mine:
                if tasks.current():
                    tasks.current().note = f"{max(1, round(left / 60))} minutes left"
                    tasks.changed()
                tasks.pause(min(left, 15))
        finally:
            finished = focus["until"] == mine and time.time() >= mine
            if focus["until"] == mine:
                focus["until"] = 0
            if not focus["until"]:
                jarvis_events.emit("focus", on=False)
        if finished:
            say(f"Time! Your focus{what} is done. Take a five minute break.")
    tasks.thread(wait)
    return True


# ---------------------------------------------------------------- your day in one answer
def _brief(_, low, say):
    if not re.fullmatch(r"(?:give me )?(?:a |my |the )?(?:daily |morning )?brief(?:ing)?(?: me)?(?: on my day)?(?: please)?|(?:whats|what is|hows|how is|how does) my day(?: look(?:ing)?)?(?: like)?|catch me up", low):
        return False
    _intent("briefing")
    from datetime import datetime

    import clip_plan
    import job_status
    from actions import get_weather, headlines
    from calendar_manager import calendar_manager
    from todo_manager import todo_manager
    now = datetime.now()
    parts = [f"It's {now:%A}, {now.day} {now:%B}."]
    for part in (get_weather, lambda: _today(calendar_manager, now), lambda: _todo(todo_manager),
                 lambda: "Don't forget: " + "; ".join(f"{day}, {text}" for day, text in due) if (due := long_memory.due(3)) else "", lambda: job_status.describe() or clip_plan.today_line(), lambda: "In the news: " + "; ".join(h["title"] for h in headlines(count=2)) + "."):
        try:
            parts.append(part())
        except Exception as e:                              # one missing part must not stop the rest
            print(f"[BRIEFING] Skipped a part: {type(e).__name__}: {e}")
    say(" ".join(p.strip().rstrip(".") + "." for p in parts if p and p.strip() != "In the news: ."))
    return True


def _today(calendar, now):
    found = [(when, e) for when, e in calendar.upcoming(1) if when.date() == now.date()]
    return "Today: " + ", ".join(f"{e['title']} at {when.strftime('%I:%M %p').lstrip('0')}" for when, e in found[:5]) if found else "Nothing on your calendar today."


def _todo(manager):
    todo = [t["task"] for t in manager.todos["tasks"]]
    return f"{len(todo)} thing{'s' if len(todo) > 1 else ''} to do: {', '.join(todo[:3])}" if todo else "Your to-do list is empty."


# ---------------------------------------------------------------- the text you copied
_COPIED = r"(?:the |this |my )?(?:(?:text |thing |stuff |paragraph |message )?(?:that )?(?:i|ive|i have|i just) (?:just )?copied|copied (?:text|message|thing)|clipboard)"
_JOBS = [(r"summari[sz]e|sum up|shorten", "Summarise this in two or three short sentences", False),
         (r"explain|simplify", "Explain this simply in at most four short sentences", False),
         (r"translate", "Translate this", False),
         (r"rewrite|improve|fix|correct|proof ?read|polish|make", "Rewrite this as asked. Keep its meaning, language and length. Reply with only the new text", True),
         (r"reply to|answer|respond to", "Write a short, natural reply to this message, as the user. Reply with only the message", True),
         (r"read(?: out| me)?|whats in|what is in|what is|whats", "", False)]


def _copied(c, low, say):
    job = next((j for j in _JOBS if re.match(rf"(?:{j[0]})\b.*\b{_COPIED}", low)), None)
    if not job or re.search(r"\bcode\b", low):
        return False
    _intent("clipboard")
    text = clipboard.text()
    if not text:
        say("There's no text in your clipboard. Copy it first, then ask again.")
    elif long_memory._SECRET.search(text):
        say("That looks like a password or a code, so I won't read it or send it to an AI.")
    elif not job[1]:
        say(text[:600])
    else:
        import ai
        answer = ai.ask_ai(f"The user said: \"{c}\". {job[1]}. No Markdown.\n\n{text[:6000]}", 900)
        if not answer:
            say("I couldn't reach the AI just now. Try again in a minute.")
        elif job[2]:
            clipboard.set_text(answer.strip())
            say(f"{answer.strip()[:400]} ... It's in your clipboard, ready to paste.")
        else:
            say(answer.strip())
    return True


def _type(c, _, say):
    m = re.fullmatch(r"(?:type|dictate)(?: (?:out|this|the following|in))?[:,]? (?!of\b|a\b|an\b)(.+)", c, re.I | re.S)
    if not m:
        return False
    import desktop_control as pc
    _intent("typing")
    if pc.front_is_his():
        say("Click where you want the text first, then tell me out loud what to type.")
    else:
        pc.type_text(m[1])
        recent.did(f"typed: {m[1][:80]}")
    return True


# ---------------------------------------------------------------- files on this PC
_ENDINGS = {"pdf": (".pdf",), "document": (".docx", ".doc", ".pdf", ".txt", ".odt", ".md"), "doc": (".docx", ".doc"), "presentation": (".pptx", ".ppt", ".pdf"),
            "ppt": (".pptx", ".ppt"), "spreadsheet": (".xlsx", ".xls", ".csv"), "excel": (".xlsx", ".xls", ".csv"),
            "photo": (".jpg", ".jpeg", ".png", ".webp", ".heic"), "picture": (".jpg", ".jpeg", ".png", ".webp", ".heic")}
_KIND = "|".join(_ENDINGS) + "|file"
_SKIP = {"node_modules", "__pycache__", "venv", "site-packages", "dist", "build"}


def find_files(words="", endings=(), places=None, seconds=4):
    """Files in Desktop, Documents and Downloads whose name has all the words, newest first. Looks for a few seconds at most."""
    home, until, found = os.path.expanduser("~"), time.monotonic() + seconds, []
    roots = places or [os.path.join(base, name) for base in {home, os.getenv("OneDrive", home)} for name in ("Desktop", "Documents", "Downloads")]
    want = re.findall(r"\w+", words.lower())
    for root in roots:
        for folder, inside, names in os.walk(root):
            if time.monotonic() > until:
                break
            inside[:] = [d for d in inside if d.lower() not in _SKIP and not d.startswith((".", "$"))]
            for name in names:
                low = name.lower()
                if (not endings or low.endswith(endings)) and all(w in low for w in want) and not low.startswith(("~$", ".")) and low != "desktop.ini":
                    path = os.path.join(folder, name)
                    try:
                        found.append((os.path.getmtime(path), path))
                    except OSError:
                        pass
    return [path for _, path in sorted(found, reverse=True)]


def _recycle(path):
    from win32com.shell import shell
    shell.SHFileOperation((0, 3, path, None, 0x40 | 0x10 | 0x4 | 0x400))          # delete, but undoable and without Windows' own questions


def _show_it(name, place, endings, folder, say):
    """Open the file or folder you mean; if it could be several, ask about one after the other"""
    import hands
    import sending
    try:
        path = sending.choose(name, place, say, endings, folder, sure_if_one=True)
    except hands.LetGo as e:
        if str(e):
            say(str(e))
        return
    recent.show(os.path.basename(path), path)
    say(f"Opening {os.path.basename(path)}.")


def _files(c, low, say):
    if m := re.fullmatch(r"(open|show|find|delete|remove)(?: me)? (?:my |the )?(?:last|latest|newest|most recent|recent) (?:thing i )?downloads?(?:ed)?(?: file)?", low):
        _intent("find_file")
        folder = os.path.join(os.path.expanduser("~"), "Downloads")
        here = [e.path for e in os.scandir(folder) if e.is_file() and not e.name.endswith((".ini", ".crdownload", ".tmp", ".part"))]
        found = sorted(here, key=os.path.getmtime, reverse=True)
    else:
        import sending
        named = re.fullmatch(r"(?:open|show|find|locate|where is|search for|look for)(?: me)?(?: my| the| a)? ([\w ()-]+\.(?:html?|css|js|py|pdf|docx?|xlsx?|pptx?|txt|md|csv|json|zip|svg|png|jpe?g|mp[34]))(?: (?:in|from|inside) (?:my |the )?(.+?)(?: folder)?)?",
                             re.sub(r"^(?:(?:hey|ok|okay|jarvis|please|can you|could you)[, ]+)+", "", c.lower().replace(" dot ", ".")).strip(" ?!."))
        if named:
            _intent("find_file")
            _show_it(named[1], named[2] or "", (), False, say)
            return True
        if (m := re.fullmatch(r"(?:open|show|find|go to|take me to)(?: me)?(?: my| the)? (.+?) folder(?: (?:in|inside|under|from) (?:my |the )?(.+?)(?: folder)?)?", low)) and m[1] not in ("this", "that", "a", "the", "new", *pc.FOLDERS):
            _intent("find_file")
            _show_it(m[1], m[2] or "", (), True, say)
            return True
        m = (re.fullmatch(rf"(open|find|locate|where is|wheres|search for|look for)(?: me)?(?: my| the| a)? (?P<kind>{_KIND})s? (?:called |named |about )?(?P<name>.+)", low)
             or re.fullmatch(rf"(open|find|locate|where is|wheres|search for|look for)(?: me)?(?: my| the| a)? (?P<name>.+?) (?P<kind>{_KIND})s?", low)
             or re.fullmatch(r"(open|find|locate|where is|wheres|search for|look for)(?: me)? my (?P<name>resume|cv|(?:.+ )?assignment|(?:.+ )?notes)(?P<kind>)", low))
        if not m or m["name"] in ("this", "that", "a", "the", "new"):
            return False
        _intent("find_file")
        name, place = m["name"], sending._PLACE.search(m["name"] + " folder" if re.search(r" (?:from|in|inside) ", m["name"]) else "")
        _show_it(name[:place.start()] if place else name, place and (place[1] or place[2]) or "", _ENDINGS.get(m["kind"], ()), False, say)
        return True
    if not found:
        say("I couldn't find that in your Desktop, Documents or Downloads.")
        return True
    if m[1] in ("delete", "remove"):
        import hands
        age = (time.time() - os.path.getmtime(found[0])) / 3600
        when = "less than an hour ago" if age < 1 else f"{age:.0f} hours ago" if age < 48 else f"{age / 24:.0f} days ago"
        if hands._allowed(f"Your newest download is {os.path.basename(found[0])}, from {when}. Move it to the Recycle Bin?"):
            _recycle(found[0])
            say("I couldn't delete it. It may be open." if os.path.exists(found[0]) else "It's in the Recycle Bin.")
        else:
            say("Okay, I left it.")
        return True
    recent.show(os.path.basename(found[0]), found[0])
    say(f"Opening {os.path.basename(found[0])}.")
    return True


# ---------------------------------------------------------------- small games
_offered = [0.0]
_BEATS = {"rock": "scissors", "paper": "rock", "scissors": "paper"}


def _play(_, low, say):
    if re.fullmatch(r"(?:flip|toss) (?:a |the )?coin|heads or tails", low):
        say(random.choice(["Heads!", "Tails!"]))
    elif m := re.fullmatch(r"(?:roll|throw) (?:a |the |some )?(?:(two|2) )?(?:dice|die)", low):
        say(" and ".join(str(random.randint(1, 6)) for _ in range(2 if m[1] else 1)) + "!")
    elif m := re.fullmatch(r"(?:pick|choose|give me) a (?:random )?number(?: (?:between|from) (\d+) (?:and|to) (\d+))?", low):
        low_end, high_end = sorted((int(m[1] or 1), int(m[2] or 10)))
        say(f"{random.randint(low_end, high_end)}.")
    elif re.fullmatch(r"(?:lets )?(?:play )?rock paper scissors(?: with me)?", low):
        _offered[0] = time.monotonic()
        say("Rock, paper or scissors? Say yours.")
    elif (m := re.fullmatch(r"(?:i (?:choose|pick|play) )?(rock|paper|scissors?)", low)) and time.monotonic() - _offered[0] < 60:
        yours, mine = m[1].rstrip("s") + ("s" if m[1].startswith("sc") else ""), random.choice(list(_BEATS))
        _offered[0] = time.monotonic()
        won = _BEATS[mine] == yours
        jarvis_events.emit("feel", name="playful" if yours == mine else "proud" if won else "sulky")
        say(f"{mine.title()}! " + ("A draw. Again?" if yours == mine else "I win! Another round?" if won else "You win. I want a rematch."))
    else:
        return False
    _intent("entertainment")
    return True
