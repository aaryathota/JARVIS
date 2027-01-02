"""
The phone link: write to JARVIS from your phone through a Telegram bot of your own, such as "send me the mockup from my laptop".
It works only while JARVIS is open, and opens no door into this PC: he asks Telegram for new messages, nobody can call in.

What keeps it safe: only the one Telegram account you paired with a code shown on this PC is answered, everybody else gets silence.
From the phone he can look up and send files from your own folders to you, answer questions, and add tasks and reminders. He can't
control the PC, delete, or write to other people from there. Files with secrets in their name, and JARVIS's own folder, never leave.
Messages to a Telegram bot pass through Telegram's servers and aren't end-to-end encrypted.
"""

import os
import re
import secrets
import threading
import time

import requests

import db
import file_reader
import jarvis_events

HERE = os.path.dirname(os.path.abspath(__file__))
LARGEST = 49 * 2 ** 20                                # Telegram takes 50 MB from a bot
CODE_LASTS, TRIES = 300, 5
_pairing = {"code": "", "until": 0.0, "tries": 0}
_offered = {"files": [], "at": -999.0}                # the files the phone may choose from with a number
_thread, _lock = None, threading.Lock()
_HELP = "Ask me for a file (send me the mockup from downloads), a question, \"my day\", \"add task ...\" or \"remind me tomorrow at 9 to ...\". I can't control the PC from here. Write disconnect to end this."


def _token():
    return os.getenv("TELEGRAM_BOT_TOKEN", "").strip()


def owner():
    """The paired account's number, or 0"""
    with db.connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS phone (id INTEGER PRIMARY KEY CHECK (id = 1), owner INTEGER NOT NULL)")
        row = c.execute("SELECT owner FROM phone").fetchone()
    return row["owner"] if row else 0


def _pair(who):
    owner()
    with db.connect() as c:
        c.execute("INSERT OR REPLACE INTO phone VALUES (1, ?)", (who,))


def _unpair():
    owner()
    with db.connect() as c:
        c.execute("DELETE FROM phone")


def _call(method, wait=15, files=None, **data):
    """Telegram's answer, or None. What went wrong is printed without the address, because the token is part of it."""
    try:
        answer = requests.post(f"https://api.telegram.org/bot{_token()}/{method}", data=data, files=files, timeout=wait).json()
        if answer.get("ok"):
            return answer["result"]
        print(f"[PHONE] Telegram said no to {method}: {answer.get('error_code')}")
    except (requests.RequestException, ValueError) as e:
        print(f"[PHONE] {method}: {type(e).__name__}")
    return None


def _write(who, text):
    return _call("sendMessage", chat_id=who, text=str(text)[:4000])


def _allowed(path):
    """May this file go to the phone? '' or why not"""
    real = os.path.realpath(path)
    if not os.path.isfile(real):
        return "it isn't there any more"
    home = os.path.realpath(os.path.expanduser("~"))
    if not os.path.normcase(real).startswith(os.path.normcase(home) + os.sep):
        return "it isn't in your own folders"
    inside = os.path.relpath(real, home).split(os.sep)
    if any(file_reader.SECRET.search(part) or part.startswith(".") or part.lower() == "appdata" for part in inside) or os.path.normcase(real).startswith(os.path.normcase(os.path.realpath(HERE)) + os.sep):
        return "it may hold passwords or keys"
    return "it's larger than 49 MB, which is more than Telegram takes" if os.path.getsize(real) > LARGEST else ""


def send_file(who, path):
    """'' if it arrived, else why not"""
    if why := _allowed(path):
        return why
    with open(path, "rb") as f:
        return "" if _call("sendDocument", 180, {"document": (os.path.basename(path), f)}, chat_id=who) else "Telegram didn't take it"


# ---------------------------------------------------------------- what the phone may ask
_FILE = re.compile(r"(?:(?:hey )?jarvis[, ]+)?(?:please |can you |could you )?(?:send|share|get|give|find|forward|upload|fetch)(?: me)?(?: (?:the|my|a|that))? (?P<words>.+?)(?: file)?(?: to me| to my phone| please)?[.!?]*", re.I)


def _find(words):
    import sending
    folder = ""
    if m := sending._PLACE.search(words):
        folder, words = m[1] or m[2], words[:m.start()] + " " + words[m.end():]
    words = re.sub(r"\b(?:laptop|pc|computer)\b", " ", words)
    return [p for p in sending._candidates(words, folder) if not _allowed(p)][:6] if sending._words(words) else []


def answer(text, who):
    """Do what the phone asked; what to write back ('' if it was sent already)"""
    low = re.sub(r"\s+", " ", text.lower()).strip(" .!?")
    if low in ("/start", "/help", "help", "hi", "hello"):
        return _HELP
    if low in ("disconnect", "/stop", "unpair", "disconnect my phone"):
        _unpair()
        return "Disconnected. To connect again, say \"connect my phone\" to JARVIS on the PC."
    if low.isdigit() and _offered["files"] and time.monotonic() - _offered["at"] < 600:
        if not 1 <= int(low) <= len(_offered["files"]):
            return f"Pick a number from 1 to {len(_offered['files'])}."
        why = send_file(who, _offered["files"][int(low) - 1])
        return f"I couldn't send it: {why}." if why else ""
    if re.fullmatch(r"(?:what'?s |how'?s |how is |show )?my day|what'?s on today|(?:my )?(?:tasks?|to ?-?do(?: list)?|calendar|agenda)", low):
        from datetime import datetime
        import extras
        from calendar_manager import calendar_manager
        from todo_manager import todo_manager
        return f"{extras._today(calendar_manager, datetime.now())}. {extras._todo(todo_manager)}."
    if m := re.fullmatch(r"(?:add|new|note)(?: a)?(?: task| to ?-?do)?:? (?:to )?(.+?)(?: to (?:my|the) (?:list|tasks|to ?-?do(?: list)?))?", text.strip(), re.I):
        from todo_manager import todo_manager
        todo_manager.add_task(m[1][:200])
        return f"On your list: {m[1][:200]}"
    if re.match(r"remind me\b", low):
        import when
        from calendar_manager import calendar_manager
        moment, task, *_ = when.parse(text)
        return calendar_manager.add_reminder(task, moment) + " It rings on the PC." if moment else "When? Write it like: remind me tomorrow at 9 to call Nina."
    m = _FILE.fullmatch(text.strip())
    if m and (found := _find(m["words"])):
        _offered.update(files=found, at=time.monotonic())
        return "Which one? Answer with its number.\n" + "\n".join(f"{n}. {os.path.basename(p)} ({os.path.basename(os.path.dirname(p))})" for n, p in enumerate(found, 1))
    if m and re.search(r"\b(?:from|in|on) my\b|\b(?:file|folder|pdf|document|photo|picture|mock ?up|screenshot|downloads?|desktop)\b|\.\w{2,4}\b", low):
        return "I couldn't find that in your folders. Try other words from its name."
    if re.match(r"(?:jarvis[, ]+)?(?:please |can you )?(?:open|close|delete|remove|shut|click|type|play|run|start|stop|install|move|rename|email|mail|whatsapp|message|upload|buy|pay)\b", low):
        return "I don't do that from the phone, only when you're at the PC. " + _HELP
    import ai
    return ai.ask_ai_text(text[:1500], use_context=False) or "I can't reach the AI just now. Try again in a minute."


def _message(m):
    """One message from Telegram"""
    who, chat, text = (m.get("from") or {}).get("id"), m.get("chat") or {}, (m.get("text") or "").strip()
    if not who or chat.get("type") != "private" or chat.get("id") != who or not text:
        return
    if who == owner():
        jarvis_events.emit("line", text=f"From your phone: {text[:120]}")
        print("[PHONE] A message from your phone")
        try:
            back = answer(text, who)
        except Exception as e:
            print(f"[PHONE] {type(e).__name__}: {str(e)[:120]}")
            back = "Something broke while I did that. The log on the PC has the details."
        back and _write(who, back)
        return
    with _lock:
        if not _pairing["code"] or time.monotonic() > _pairing["until"]:
            return                                    # a stranger hears nothing, not even that this is JARVIS
        right = secrets.compare_digest(text.replace(" ", "").encode(), _pairing["code"].encode())
        _pairing["tries"] += 1
        if right or _pairing["tries"] >= TRIES:
            _pairing["code"] = ""
    if right:
        _pair(who)
        _write(who, "Connected. " + _HELP)
        jarvis_events.emit("line", text="Your phone is connected.")
    elif _pairing["tries"] >= TRIES:
        jarvis_events.emit("line", text="Too many wrong codes, so I closed the connection. Say connect my phone to try again.")


def _listen():
    offset, wait = None, 5
    while _token() and (owner() or _pairing["code"]):
        if offset is None:                            # what was written while JARVIS was closed is not done later by surprise
            last = _call("getUpdates", offset=-1, timeout=0)
            if last is not None:
                offset = last[-1]["update_id"] + 1 if last else 0
        news = _call("getUpdates", 40, offset=offset, timeout=25, allowed_updates='["message"]') if offset is not None else None
        if news is None:                              # no internet, or a wrong token
            time.sleep(wait)
            wait = min(300, wait * 2)
            continue
        wait = 5
        for update in news:
            offset = update["update_id"] + 1
            _message(update.get("message") or {})


def start():
    """Listen for the phone, if one is paired. Runs inside JARVIS and ends with him."""
    global _thread
    if _token() and (owner() or _pairing["code"]) and not (_thread and _thread.is_alive()):
        _thread = threading.Thread(target=_listen, name="phone", daemon=True)
        _thread.start()


def _connect(say):
    import webbrowser
    if not _token():
        webbrowser.open("https://t.me/BotFather")
        say("You need a Telegram bot of your own first, it's free. In the page I opened, write slash newbot to BotFather and choose a name. It gives you a token. Put it in the dot env file in my folder as TELEGRAM underscore BOT underscore TOKEN, "
            "equals, and the token. Then restart me and say connect my phone again. Never send that token to anybody.")
        return
    me = _call("getMe")
    if not me:
        say("Telegram doesn't accept the token in the dot env file, or there is no internet.")
        return
    with _lock:
        _pairing.update(code=f"{secrets.randbelow(10 ** 6):06d}", until=time.monotonic() + CODE_LASTS, tries=0)
    start()
    webbrowser.open(f"https://t.me/{me['username']}")
    jarvis_events.emit("line", text=f"Code for your phone: {_pairing['code']}")
    say(f"Open Telegram on your phone, go to {me['username']}, and send it the code {' '.join(_pairing['code'])}. It works for five minutes.")


def handle(c, say):
    c = re.sub(r"^(?:(?:hey|ok|okay|jarvis|please|now|and|can you|could you)[, ]+)+|[.!? ]+$", "", c.strip(), flags=re.I)
    low = c.lower()
    if re.fullmatch(r"(?:connect|link|pair|set ?up|add)(?: to| with)? (?:my |the )?(?:phone|mobile)(?: link)?|(?:connect|set ?up) telegram", low):
        jarvis_events.emit("intent", name="phone")
        _connect(say)
        return True
    if re.fullmatch(r"(?:disconnect|unlink|unpair|forget|remove) (?:my |the )?(?:phone|mobile|telegram)(?: link)?", low):
        jarvis_events.emit("intent", name="phone")
        was = owner()
        _unpair()
        say("Your phone is disconnected." if was else "No phone was connected.")
        return True
    if re.fullmatch(r"is (?:my |the )?(?:phone|mobile) (?:connected|linked|paired)(?: to you)?", low):
        say("Yes, your phone is connected." if owner() and _token() else "No. Say connect my phone to set it up.")
        return True
    if m := re.fullmatch(r"(?:send|share|forward|get) (?P<words>.+?) (?:to|on|onto) my (?:phone|mobile|telegram)", c, re.I):
        jarvis_events.emit("intent", name="phone")
        if not (owner() and _token()):
            say("Your phone isn't connected yet. Say connect my phone, and I'll explain it.")
            return True
        import hands
        import sending
        folder, words = "", m["words"]
        if place := sending._PLACE.search(words):
            folder, words = place[1] or place[2], words[:place.start()] + " " + words[place.end():]
        try:
            path = sending.choose(words, folder, say, purpose=" Shall I send it to your phone?")
        except hands.LetGo as e:
            str(e) and say(str(e))
            return True
        why = send_file(owner(), path)
        say(f"I didn't send it: {why}." if why else f"{os.path.basename(path)} is on your phone.")
        return True
    return False
