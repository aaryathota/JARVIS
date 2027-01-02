"""
Sends files and words by WhatsApp or email, and finds the file you mean: "send my internship letter from downloads to Aarya on
WhatsApp". He asks "is it this one?" until you say yes, and nothing leaves this PC before you said yes to exactly that.
"""

import difflib
import os
import re
import struct
import time

import control
import db
import desktop_control as pc
import extras
import hands
import jarvis_events

_ADDRESS = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
_POLITE = re.compile(r"^(?:(?:hey|hi|ok|okay|jarvis|please|now|and|then|no|so|can (?:you|u)|could (?:you|u)|will (?:you|u)|would (?:you|u)|i (?:want|need)(?: (?:you|u))? to|go ahead and)\b[, ]*)+", re.I)
_VERB = re.compile(r"^(send|share|forward|e-?mail|mail|whats ?app|message|text|write|compose)\b ?", re.I)
_BY = re.compile(r"\b(?:(?:on|by|via|through|using|over|in|to|as) )?(?:my |an? |the )?(whats ?app|what'?s app|e-?mail|g?mail)\b(?: (?:message|chat|id|address|app))?", re.I)
_SAYS = re.compile(r"\b(?:saying|that says|which says|with (?:the |a )?(?:message|text|caption)|telling (?:him|her|them)|and (?:say|tell (?:him|her|them)|write))\b:?(?: that)? (.+)$", re.I)
_SPOKEN = re.compile(r"(?<=\bto )([\w.+ -]{2,40}?) at (?:the )?(gmail|googlemail|yahoo|outlook|hotmail|icloud)(?: dot |\.| )?com\b", re.I)          # "nina roy at gmail.com"
_PLACE = re.compile(r"\b(?:from|in|inside|on|under)(?: (?:my|the))? (?:([\w&() -]+?) (?:folder|directory)|(downloads?|downlaods|desktop|documents?|pictures?|videos?)\b(?: folder)?)", re.I)
_EMPTY = set("my the a an this that file files document doc it one called named name please to of and from in with for message text".split())
_BYE = re.compile(r"(?:no|nope|none|stop|cancel|never ?mind|forget it|leave it)(?: (?:it|that|thanks))?", re.I)
_last = {"at": -999.0}                                # what was sent or nearly sent: for "send it to Aarya"


# ---------------------------------------------------------------- questions
def sure(question):
    """Your yes or no, by voice, button or typing: (yes?, what else you said)"""
    answer = input(question + " (yes/no)").strip()
    return (True, "") if re.match(r"(?:y|yes|yeah|yep|ok|okay|sure)\b", answer, re.I) else (False, re.sub(r"^(?:no|nope|nah)\b[, ]*", "", answer, flags=re.I))


def _hear(question, say):
    """Words, said or typed"""
    from voice import listen
    say(question)
    answer = (listen() or listen() or "").strip(" .!?")
    if not answer or _BYE.fullmatch(answer):
        raise hands.LetGo("Okay, I left it." if answer else "I didn't hear an answer, so I left it.")
    return answer


# ---------------------------------------------------------------- finding the file
def _everything(seconds=5):
    """[(path, is it a folder)] of your own folders, the nearest ones first"""
    home, until = os.path.expanduser("~"), time.monotonic() + seconds
    todo = list(dict.fromkeys(os.path.join(base, name) for base in (home, os.getenv("OneDrive") or home) for name in ("Downloads", "Documents", "Desktop", "Pictures", "Videos", "Music")))
    found = []
    while todo and time.monotonic() < until:
        control.is_cancelled() and hands._check()
        try:
            inside = list(os.scandir(todo.pop(0)))
        except OSError:
            continue
        for e in inside:
            if e.name.startswith((".", "$", "~$")) or e.name.lower() in extras._SKIP or e.name.lower() == "desktop.ini":
                continue
            folder = e.is_dir(follow_symlinks=False)
            found.append((e.path, folder))
            if folder:
                todo.append(e.path)
    return found


def _words(text):
    return re.findall(r"[a-z0-9]+", text.lower().replace("_", " "))


def _fits(wanted, name):
    """How much of what you said is in this name: 0 to 1. Speech and typing make small mistakes."""
    have = _words(name)
    return sum(1 if w in have else .9 if len(w) > 3 and any(h.startswith(w) or w.startswith(h) and len(h) > 3 for h in have) else .7 if len(w) > 3 and difflib.get_close_matches(w, have, 1, .8) else 0
               for w in wanted) / max(1, len(wanted))


def _candidates(words, folder="", endings=(), folders=False, everything=None):
    """What you may mean, best first"""
    everything = everything or _everything()
    wanted, place = [w for w in _words(words) if w not in _EMPTY], _words(folder)
    if place:
        home = [(_fits(place, os.path.basename(p)), p) for p, is_folder in everything if is_folder]
        home += [(_fits(place, name), os.path.join(base, name)) for base in {os.path.expanduser("~"), os.getenv("OneDrive") or ""} if base for name in ("Downloads", "Documents", "Desktop", "Pictures", "Videos", "Music")]
        best = max((score for score, _ in home), default=0)
        inside = tuple(p + os.sep for score, p in home if score == best and best >= .6)
        everything = [x for x in everything if x[0].startswith(inside)] if inside else everything
    scored = []
    for path, is_folder in everything:
        name = os.path.basename(path)
        if is_folder != folders or endings and not name.lower().endswith(tuple(endings)):
            continue
        score = _fits(wanted, name) + .3 * _fits(wanted, os.path.basename(os.path.dirname(path))) if wanted else 1
        if score >= .5:
            try:
                scored.append((round(score, 1), os.path.getmtime(path), path))
            except OSError:
                pass
    return [p for _, _, p in sorted(scored, reverse=True)]


def choose(words, folder, say, endings=(), folders=False, purpose="", sure_if_one=False):
    """The file (or folder) you mean. Asks about one after the other; with a no you can add words: "no, the one in documents"."""
    refused, everything = set(), _everything()
    while True:
        hands._check()
        left = [p for p in _candidates(words, folder, endings, folders, everything) if p not in refused]
        exact = [p for p in left if _fits([w for w in _words(words) if w not in _EMPTY], os.path.basename(p)) >= 1]
        if sure_if_one and not refused and (len(left) == 1 or len(exact) == 1):
            return (exact or left)[0]
        again = ""
        for path in left[:8]:
            name, where = os.path.splitext(os.path.basename(path)), os.path.basename(os.path.dirname(path))
            kind = "folder" if folders else {".docx": "Word file", ".xlsx": "Excel file", ".pptx": "PowerPoint"}.get(name[1].lower(), name[1][1:].upper() or "file")
            print(path)                               # shown in full in the question
            yes, more = sure(f"{'Is it' if not refused else 'Or'} {name[0].replace('_', ' ')}, {'an' if kind[:1] in 'AEIO' else 'a'} {kind} in {where}?{purpose}")
            if yes:
                return path
            refused.add(path)
            if m := _PLACE.search(more):
                folder, more = m[1] or m[2], more[:m.start()]
                again = "folder"
            if [w for w in _words(more) if w not in _EMPTY | {"other", "next", "not", "another", "wrong", "different", "is", "its"}]:
                words, again = more, "words"
            if again:
                break
        if not again:
            answer = _hear("I couldn't find that. " * (not refused) + "What else is in its name, or which folder is it in?", say)
            m = _PLACE.search(answer) or re.fullmatch(r"(?:my |the )?(.+?) folder()", answer, re.I)
            if m:
                folder, answer = m[1] or m[2], answer[:m.start()]
            if _words(answer):
                words = answer
            elif not m:
                raise hands.LetGo("Okay, I left it.")


# ---------------------------------------------------------------- what you said
def parse(command):
    """{how, to, words (of the file), folder, text, topic}, or None if nothing is to be sent"""
    c = re.sub(r"\s+", " ", _POLITE.sub("", command.strip())).strip(" .!?")
    c, heard = _SPOKEN.subn(lambda m: re.sub(r" dot ", ".", m[1]).replace(" ", "") + f"@{m[2]}.com", c)
    verb = _VERB.match(c)
    if not verb:
        return None
    first, rest = re.sub(r"\W| ", "", verb[1].lower()), c[verb.end():]
    job = {"how": "", "to": "", "words": "", "folder": "", "text": "", "topic": "", "heard": bool(heard)}
    if m := _SAYS.search(rest):
        job["text"], rest = m[1], rest[:m.start()].strip()
    if m := re.search(_ADDRESS, rest):
        job["to"], job["how"] = m[0].lower(), "email"
        rest = re.sub(r"\b(?:to|at) (?=" + _ADDRESS + ")", "", rest).replace(m[0], " ")
    if first in ("email", "mail"):
        job["how"] = "email"
    elif first in ("whatsapp", "message", "text"):
        job["how"] = job["how"] or "whatsapp"
    if m := _BY.search(rest):
        job["how"] = "whatsapp" if "app" in m[1].lower() else "email"
        rest = _BY.sub(" ", rest)
    if first in ("write", "compose") and job["how"] != "email":
        return None
    if m := _PLACE.search(rest):
        job["folder"], rest = m[1] or m[2], rest[:m.start()] + " " + rest[m.end():]
    rest = re.sub(r"\s+", " ", rest).strip()
    if not job["to"] and (m := re.search(r"\bto (?!me\b)([\w'.-]+(?: [\w'.-]+){0,3})$", rest) or re.search(r"\bto (?!me\b)([\w'.-]+(?: [\w'.-]+)?)(?= (?:about|regarding)\b)", rest)):
        job["to"], rest = m[1], (rest[:m.start()] + " " + rest[m.end():]).strip()
    if m := re.search(r"\b(?:about|regarding) (.+)$", rest):
        job["topic"], rest = m[1], rest[:m.start()].strip()
    if not job["to"] and (m := re.match(r"([\w'.-]+(?: [\w'.-]+)?) (?:an?|my|the)\b(.*)", rest)) and m[1].split()[0].lower() not in _EMPTY | {"me"}:
        job["to"], rest = m[1], m[2]                     # "send Aarya my resume"
    if first in ("message", "text", "whatsapp", "email", "mail") and not job["to"] and rest and not re.match(r"(?:my|the|this|that|it)\b", rest):
        job["to"], _, more = rest.partition(" ") if not job["text"] and not job["topic"] else (rest, "", "")      # "message mom I'm late"
        job["text"], rest = job["text"] or re.sub(r"^that ", "", more), ""
    job["words"] = " ".join(w for w in rest.split() if w.lower().strip(",") not in _EMPTY)
    job["it"] = bool(re.match(r"(?:it|this|that|the same(?: file)?)\b", rest, re.I))
    if first in ("send", "share", "forward") and not (job["how"] or job["to"]):
        return None
    return job


def handle(command, say):
    """Returns False if it isn't about sending something"""
    job = parse(command)
    if not job:
        return False
    fresh = time.monotonic() - _last["at"] < 300
    if not job["how"] and not (fresh and (job["it"] or not job["words"])) and not job["words"]:
        return False
    jarvis_events.emit("intent", name="send_email" if job["how"] == "email" else "communication")
    if not hands._busy.acquire(blocking=False):
        say("I'm still working on your screen. One thing at a time.")
        return True
    try:
        path = ""
        if job["words"]:
            path = choose(job["words"], job["folder"], say)
        elif fresh and (job["it"] or not (job["text"] or job["topic"])):
            path, job["text"], job["how"] = _last.get("path", ""), job["text"] or _last.get("text", ""), job["how"] or _last.get("how", "")
        elif job["folder"] or job["it"]:
            path = choose(_hear("Which file?", say), job["folder"], say)
        _last.update(at=time.monotonic(), path=path, text=job["text"], how=job["how"])
        if not job["how"]:
            job["how"] = _last["how"] = "email" if re.search(r"mail", _hear("By WhatsApp or by email?", say), re.I) else "whatsapp"
        (_email if job["how"] == "email" else _whatsapp)(job, path, say)
        _last["at"] = time.monotonic()
    except hands.LetGo as e:
        if str(e):
            say(str(e))
    finally:
        hands._busy.release()
    return True


# ---------------------------------------------------------------- email
def _known(name, address=""):
    """The address that belongs to a name; you give it once"""
    with db.connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS contacts (name TEXT PRIMARY KEY, address TEXT NOT NULL)")
        if address:
            c.execute("INSERT OR REPLACE INTO contacts VALUES (?, ?)", (name.lower(), address))
            return address
        row = c.execute("SELECT address FROM contacts WHERE name = ?", (name.lower(),)).fetchone()
        return row[0] if row else ""


def _as_heard(address, say):
    """An address you said aloud: the one you used before that sounds like it, or you check its spelling"""
    from config import EMAIL_SENDER
    with db.connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS contacts (name TEXT PRIMARY KEY, address TEXT NOT NULL)")
        used = [r[0] for r in c.execute("SELECT DISTINCT address FROM contacts")] + [(EMAIL_SENDER or "").lower()]
    if near := difflib.get_close_matches(address, [u for u in used if u], 1, .85):
        return near[0]
    if sure(f"I heard {address}. Is it spelled right?")[0]:
        return address
    say("Then type it.")
    found = re.search(_ADDRESS, input("The email address"))
    if not found:
        raise hands.LetGo("That isn't an email address, so I sent nothing.")
    return found[0].lower()


def _email(job, path, say):
    from actions import send_email_direct
    to = job["to"] if "@" in job["to"] else job["to"] and _known(job["to"])
    if job["heard"] and to:
        to = _as_heard(to, say)
    if not to:
        question = f"What is {job['to'].title()}'s email address? Type it" if job["to"] else "Which email address? Type it"
        say(question + ".")                               # never guessed, and never by ear: a stranger could get it
        found = re.search(_ADDRESS, input(question))
        if not found:
            raise hands.LetGo("That isn't an email address, so I sent nothing.")
        to = found[0].lower()
    name = os.path.splitext(os.path.basename(path))[0].replace("_", " ") if path else ""
    subject, body = name, job["text"]
    if not body and path and not job["topic"]:
        body = f"Hello,\n\nPlease find attached: {name}.\n\nBest regards"
    elif not path or job["topic"]:
        about = job["topic"] or body or _hear("What should it say?", say)
        from ai import ask_ai_text
        answer = ask_ai_text(f"Write a short email (at most 5 sentences) for the user to send.\nWhat it must say: {about}\n" + (f"Attached is the file: {name}\n" if name else "")
                             + "Invent no facts, names or dates, and leave no [placeholders]. Keep a tone they ask for.\nAnswer with the line 'SUBJECT: ...' and below it only the text of the email.")
        m = re.search(r"SUBJECT:\s*(.+?)\s*\n+(.+)", answer or "", re.S)
        subject, body = (m[1].strip("* "), m[2].strip()) if m else (about[:60], about)
    print(f"To: {to}\nSubject: {subject}\n" + (f"Attached: {path}\n" if path else "") + f"\n{body}")
    if not sure(f"Send {name or 'this email, ' + subject + ','} to {to}?")[0]:
        raise hands.LetGo("Okay, I didn't send it.")
    problem = send_email_direct(to, subject, body, path)
    if problem:
        say(f"It wasn't sent. {problem}")
        return
    _known(job["to"] if job["to"] and "@" not in job["to"] else to, to)
    say(f"Sent to {to}.")


# ---------------------------------------------------------------- WhatsApp
_ROW, _BOX, _BUTTON, _DATE = 50029, 50004, 50000, r"(?:yesterday|today|(?:mon|tues|wednes|thurs|fri|satur|sun)day|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{1,2}:\d\d(?:\s?[ap]\.?m\.?)?)"


def _read(window):
    """[(kind, name, left, top, right, bottom)] of what WhatsApp shows"""
    api, U = hands._uia()
    ask = api.CreateCacheRequest()
    for what in (30003, 30005, 30001, 30022):
        ask.AddProperty(what)
    found = []
    try:
        every = api.ElementFromHandle(hands._inside(window)).FindAllBuildCache(U.TreeScope_Descendants, api.CreateTrueCondition(), ask)
        for n in range(min(every.Length, 3000)):
            e = every.GetElement(n)
            if not e.CachedIsOffscreen:
                r = e.CachedBoundingRectangle
                found.append((e.CachedControlType, " ".join((e.CachedName or "").split()), r.left, r.top, r.right, r.bottom))
    except Exception as e:                            # it is just redrawing
        print(f"[WHATSAPP] {type(e).__name__}")
    return found


def _people(seen):
    """[(name, x, y)] of the chats found, without those that only mention the words ("Messages")"""
    rows = sorted({x for x in seen if x[0] == _ROW}, key=lambda x: (x[3], x[2], -x[5]))
    people, part = [], ""
    for n, (_, name, left, top, right, bottom) in enumerate(rows):
        if bottom - top < 70 and right - left > 300 and name.lower() in ("chats", "contacts", "messages", "groups", "groups in common", "other contacts"):
            part = name.lower()
        elif bottom - top >= 70 and part and part != "messages" and not any(p[2] in range(top, bottom) for p in people):
            inner = next((r[1] for r in rows[n + 1:] if r[2] > left + 40 and top <= r[3] < bottom), name)
            people.append((re.sub(rf"\s*{_DATE}$", "", inner, flags=re.I), (left + right) // 2, (top + bottom) // 2))
    return people


def _plain(name):
    """A name without signs and emoji, in any script"""
    return " ".join(re.findall(r"\w+", name.lower())) or name.strip()


def _clip_file(path):
    import win32clipboard as board
    board.OpenClipboard()
    try:
        board.EmptyClipboard()
        board.SetClipboardData(15, struct.pack("IiiII", 20, 0, 0, 0, 1) + (os.path.abspath(path) + "\0\0").encode("utf-16-le"))      # 15: files
    finally:
        board.CloseClipboard()


def _whatsapp(job, path, say):
    what = os.path.splitext(os.path.basename(path))[0].replace("_", " ") if path else ""
    if not path and not job["text"]:
        job["text"] = _last["text"] = _hear("What should I write?", say)
    window = _whatsapp_window()
    if not window:
        pc.open_things("whatsapp")
        window = hands._wait(_whatsapp_window, 15, .3)
    if not window or not hands._wait(lambda: _search_box(window), 15, .3):
        raise hands.LetGo("WhatsApp didn't open, or you aren't logged in there.")
    mouse = hands._Mouse()

    def front():
        if not pc._to_front(window):
            raise hands.LetGo("I couldn't get WhatsApp to the front.")

    def look_for(name):
        front()
        mouse.at = mouse.where()
        mouse.click(*_search_box(window), .15, .05)
        pc.keys("ctrl+a")
        pc.type_text(name)
        time.sleep(.5)
        before = []

        def steady():                                 # the list fills while it searches
            before.append(_people(_read(window)))
            return len(before) > 1 and before[-1] == before[-2] and before[-1]
        return hands._wait(steady, 3, .25) or before[-1]

    name, chosen = job["to"] or _hear("Who should I send it to?", say), None
    while not chosen:
        with hands._at_work():
            people = look_for(name)
        again = ""
        for person, x, y in people[:5]:
            print(f"To: {person}\n" + (f"File: {path}\n" if path else "") + (f"Message: {job['text']}" if job["text"] else ""))
            yes, again = sure(f"Send {what or 'your message'} to {person}?")
            if yes:
                chosen = person
                break
            again = re.sub(r"^(?:(?:send|it|to|i|said|meant|mean)\b ?)+", "", again, flags=re.I)
            if again:
                break
        if not chosen:
            name = again or _hear(f"I don't see {'anyone else called ' if people else ''}{name} in WhatsApp. Who do you mean?", say)
            name = re.sub(r"^(?:(?:send|it|to|i|said|meant|mean)\b ?)+", "", name, flags=re.I) or name
    with hands._at_work():
        front()
        spot = next((p for p in _people(_read(window)) if p[0] == chosen), None) or next((p for p in look_for(name) if p[0] == chosen), None)
        if not spot:
            raise hands.LetGo(f"I lost {chosen} in the list, so I sent nothing.")
        mouse.at = mouse.where()
        mouse.click(*spot[1:], .15, .1)
        plain = _plain(chosen.replace("(You)", ""))

        def writing():                                # the box says whose chat it is: the last check before anything is put there
            return next((x for x in _read(window) if x[0] == _BOX and _plain(x[1]) == f"type a message to {plain}"), None)
        box = hands._wait(writing, 5, .15)
        if not box:
            raise hands.LetGo(f"I couldn't open the chat with {chosen}, so I sent nothing.")
        if _send_button(window):
            raise hands.LetGo(f"There is already something unsent in the chat with {chosen}. Send or clear that first, so it doesn't go along.")
        mouse.click((box[2] + box[4]) // 2, (box[3] + box[5]) // 2, .12, .1)
        front()
        if path:
            _clip_file(path)
            pc.keys("ctrl+v")
            if not hands._wait(lambda: _send_button(window) and sum(x[1] == "Remove attachment" for x in set(_read(window))) == 1, 12, .2):
                raise hands.LetGo("WhatsApp didn't take the file, so I sent nothing.")
        if job["text"]:
            hands._write(job["text"].replace("\n", " "), window, .01)
        gone = False
        for _ in range(2):                            # a click while the preview still slides in is ignored: once more if it is still there
            places = []

            def still():
                places.append(_send_button(window))
                return len(places) > 2 and places[-1] == places[-2] == places[-3] and places[-1]
            button = hands._wait(still, 5, .2)
            if not button:
                raise hands.LetGo("I couldn't find the send button. It's ready in WhatsApp, you only have to press send.")
            front()
            mouse.click(*button, .15, .2)
            gone = hands._wait(lambda: not _send_button(window), 5, .2)
            if gone:
                break
    say(f"Sent to {chosen}." if gone else "I pressed send, but WhatsApp still shows it. Please have a look.")


def _whatsapp_window():
    return next((w[0] for w in hands.windows() if w[2].startswith("whatsapp")), None)


def _search_box(window):
    """It has no name of its own while there are words in it: the box at the top left"""
    seen = _read(window)
    box = min((x for x in seen if x[0] == _BOX and not x[1].lower().startswith("type a message")), key=lambda x: (x[3], x[2]), default=None)
    return box and ((box[2] + box[4]) // 2, (box[3] + box[5]) // 2)


def _send_button(window):
    return next((((x[2] + x[4]) // 2, (x[3] + x[5]) // 2) for x in reversed(_read(window)) if x[0] == _BUTTON and re.fullmatch(r"send(?: \d+ selected)?(?: message)?", x[1], re.I)), None)
