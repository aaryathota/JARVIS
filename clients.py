"""
The client desk: who your clients are, what you promised them, when it is due and who still has to pay. "Who do I need to follow up
with?" names them and has a message ready; it goes out only after your yes. All of it stays in jarvis.db on this PC, no AI sees it.
"""

import re
from datetime import date, datetime, timedelta
from difflib import get_close_matches

import db
import jarvis_events
import when

SOON = 2                                              # days ahead that count as "now"
_N = r"(?P<name>[\w'.&-]+(?: [\w'.&-]+){0,3}?)"
_MONEY = r"(?:rs\.?|rupees|inr|₹)? ?(?P<amount>\d[\d, ]*(?:\.\d+)?) ?(?P<k>k\b|thousand|lakhs?)?(?: ?(?:rs\.?|rupees|bucks|inr|/-))?"
_DAY = re.compile(r"\b(?:by|on|before|until|till|due|for|this|next|coming)? ?(?:the )?(?:today|tonight|tomorrow|day after tomorrow|next week|(?:mon|tues|wednes|thurs|fri|satur|sun)day|in .{1,12}(?:day|week)s?|\d{1,2}(?:st|nd|rd|th)?(?: of)? (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w* \d{1,2}(?:st|nd|rd|th)?)\b.*$", re.I)




def _tables(c):
    c.execute("CREATE TABLE IF NOT EXISTS clients (name TEXT PRIMARY KEY, about TEXT NOT NULL, made TEXT NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS client_items (id INTEGER PRIMARY KEY, client TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL, amount REAL NOT NULL DEFAULT 0, due TEXT, done TEXT)")


def names():
    with db.connect() as c:
        _tables(c)
        return [r["name"] for r in c.execute("SELECT name FROM clients ORDER BY made")]


def _known(said):
    """The client these words name, also when one letter was heard differently, or ''"""
    said, all_names = re.sub(r"(?:'s|’s)$", "", (said or "").strip().lower()), names()
    exact = [n for n in all_names if n.lower() == said] or [n for n in all_names if said and said in n.lower().split()]
    if exact:
        return exact[0]
    close = get_close_matches(said, [n.lower() for n in all_names], 1, .8)
    return next((n for n in all_names if close and n.lower() == close[0]), "")


def add(client, kind, text, amount=0, due=None):
    with db.connect() as c:
        _tables(c)
        c.execute("INSERT INTO client_items (client, kind, text, amount, due) VALUES (?, ?, ?, ?, ?)", (client, kind, text, amount, due and due.isoformat()))


def open_items(client=""):
    with db.connect() as c:
        _tables(c)
        rows = c.execute("SELECT * FROM client_items WHERE done IS NULL ORDER BY due IS NULL, due, id").fetchall()
    return [dict(r) for r in rows if not client or r["client"] == client]


def _done(item):
    with db.connect() as c:
        c.execute("UPDATE client_items SET done = ? WHERE id = ?", (datetime.now().isoformat(timespec="seconds"), item["id"]))


def _amount(m):
    value = float(re.sub(r"[, ]", "", m["amount"]))
    unit = (m["k"] or "").lower()
    return value * (100000 if unit.startswith("lakh") else 1000 if unit else 1)


def _money(value):
    """Rupees the Indian way: 1,50,000"""
    whole = str(int(round(value)))
    head, tail = whole[:-3], whole[-3:]
    return "₹" + (re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head) + "," if head else "") + tail


def _due(text):
    """("the mockup by Friday") -> (the mockup, that day)"""
    m = _DAY.search(text)
    moment = m and when.parse(m[0].strip())[0]
    if not m or not moment and not re.search(r"\btoday\b", m[0], re.I):
        return text.strip(" ,."), None
    return text[:m.start()].strip(" ,."), moment.date() if moment else date.today()


def _on(due, today=None):
    days = (date.fromisoformat(due) - (today or date.today())).days
    return {0: "today", 1: "tomorrow", -1: "yesterday"}.get(days) or (f"{-days} days ago" if days < 0 else f"on {date.fromisoformat(due):%A}" if days < 7 else f"on {date.fromisoformat(due):%d %B}".replace(" 0", " "))


def _line(i, today=None):
    what = {"payment": f"{_money(i['amount'])}{' for ' + i['text'] if i['text'] else ''} from them", "promise": f"you promised {i['text']}", "deadline": f"{i['text'] or 'the work'}"}[i["kind"]]
    late = i["due"] and date.fromisoformat(i["due"]) < (today or date.today())
    return what + (f", {'was due' if late else 'due'} {_on(i['due'], today)}" if i["due"] else "")


def follow_up(today=None):
    """What needs you now: late, due within two days, or money without a date"""
    limit = ((today or date.today()) + timedelta(days=SOON)).isoformat()
    return [i for i in open_items() if i["due"] and i["due"] <= limit or i["kind"] == "payment" and not i["due"]]


def message(client, items, today=None):
    """A friendly message about what is open with them"""
    today, first, parts = today or date.today(), client.split()[0], []
    for i in items[:2]:
        late = i["due"] and date.fromisoformat(i["due"]) < today
        if i["kind"] == "payment":
            parts.append(f"a gentle reminder that {_money(i['amount'])}{' for ' + i['text'] if i['text'] else ''} {'was' if late else 'is'} due{' ' + _on(i['due'], today) if i['due'] else ''}")
        elif late:
            parts.append(f"sorry for the wait on {i['text'] or 'the work'}, I'm finishing it and will send it to you shortly")
        else:
            parts.append(f"a quick update: {i['text'] or 'the work'} is on track{' for ' + _on(i['due'], today).removeprefix('on ') if i['due'] else ''}")
    return f"Hi {first}, hope you're doing well. " + (" Also, ".join(p[0].upper() + p[1:] + "." if n == 0 else p + "." for n, p in enumerate(parts)) if parts else "Just checking in: is there anything you need from me?") + " Thank you!"


def _offer(client, items, say):
    """Read the message out, and send it if you say so"""
    import sending
    text = message(client, items)
    say(f"For {client}, I'd write: {text}")
    if sending.sure(f"Shall I send that to {client} on WhatsApp?")[0]:
        sending.handle(f"whatsapp {client} saying {text}", say)      # shows the chat and asks once more before it goes out
        return True
    say("Okay, not sent.")
    return False


_LIST = re.compile(r"(?:who|which clients?|what clients?)(?: all)? (?:do|should|must|have) i (?:need to |have to |got to |to )?(?:follow ?up|follow up|chase|message|get back to|reply to)(?: with)?(?: today| now| this week)?"
                   r"|(?:any|are there any|do i have any)(?: client)? follow ?-?ups?(?: today)?|(?:show |open |check )?(?:me )?(?:my |the )?client (?:desk|follow ?ups?|status)")
_OWES = re.compile(r"(?:who|which clients?) (?:still )?(?:owes?|has to pay|have to pay|hasn'?t paid|haven'?t paid)(?: me)?(?: money)?(?: yet)?|(?:how much (?:money )?(?:am i owed|do clients owe me))")
_ALL = re.compile(r"(?:show|list|tell|read|who are|what are)(?: me)?(?: all)?(?: of)?(?: my| the)? clients?")


def handle(c, say):
    c = re.sub(r"^(?:(?:hey|ok|okay|jarvis|please|now|and|so|also|can you|could you)[, ]+)+|[.!? ]+$", "", c.strip(), flags=re.I)
    low = re.sub(r"[^\w' -]", "", c.lower()).strip()
    intent = lambda: jarvis_events.emit("intent", name="clients")
    if _LIST.fullmatch(low):
        intent()
        now = follow_up()
        if not now:
            say("Nobody is waiting on you, and no client payment is due." if names() else "I don't know any clients yet. Say: add client Nina for a cafe website.")
            return True
        people = list(dict.fromkeys(i["client"] for i in now))
        say(f"{len(people)} to follow up with. " + " ".join(f"{p}: {'; '.join(_line(i) for i in now if i['client'] == p)}." for p in people[:5]))
        for p in people[:3]:
            import sending
            if not sending.sure(f"Do you want a message for {p}?")[0]:
                continue
            _offer(p, [i for i in now if i["client"] == p], say)
        return True
    if _OWES.fullmatch(low):
        intent()
        owed = [i for i in open_items() if i["kind"] == "payment"]
        say(f"{_money(sum(i['amount'] for i in owed))} in all. " + " ".join(f"{i['client']}: {_line(i).replace(' from them', '')}." for i in owed[:6]) if owed else "Nobody owes you anything that I know of.")
        return True
    if _ALL.fullmatch(low):
        intent()
        with db.connect() as d:
            _tables(d)
            rows = d.execute("SELECT name, about FROM clients ORDER BY made").fetchall()
        say(f"You have {len(rows)}: " + "; ".join(r["name"] + (f", {r['about']}" if r["about"] else "") for r in rows[:10]) + "." if rows else "You have no clients yet. Say: add client Nina for a cafe website.")
        return True
    if m := re.fullmatch(rf"(?:add|new|create|save)(?: an?| my)?(?: new)? client(?: called| named)?[:,]? {_N}(?:,? (?:for|who (?:needs|wants)|needs|wants|with)(?: an?| the)? (?P<about>.+))?", c, re.I):
        intent()
        name = m["name"].title() if m["name"].islower() else m["name"]
        known = _known(name) if name.lower() in [n.lower() for n in names()] else ""
        with db.connect() as d:
            _tables(d)
            d.execute("INSERT INTO clients VALUES (?, ?, ?) ON CONFLICT(name) DO UPDATE SET about = CASE WHEN excluded.about = '' THEN about ELSE excluded.about END", (known or name, m["about"] or "", datetime.now().isoformat()))
        say(f"{'Updated' if known else 'Added'} {known or name}{', ' + m['about'] if m['about'] else ''}. Tell me things like: {name.split()[0]} owes me 15000 by Friday, or, I promised {name.split()[0]} the mockup by Monday.")
        return True
    if m := re.fullmatch(rf"(?:remove|delete|forget) (?:my |the )?client {_N}", c, re.I):
        client = _known(m["name"])
        if client:
            import sending
            intent()
            if sending.sure(f"Remove {client} and everything noted about them?")[0]:
                with db.connect() as d:
                    d.execute("DELETE FROM client_items WHERE client = ?", (client,)), d.execute("DELETE FROM clients WHERE name = ?", (client,))
                say(f"{client} is removed.")
            else:
                say("Okay, kept.")
        else:
            say(f"I don't have a client called {m['name']}.")
        return True
    # everything below counts only when it names a client you have, so "Mum owes me 50" stays with your expenses
    if (m := re.fullmatch(rf"{_N} (?:still )?(?:owes?|has to pay|needs to pay|will pay|should pay|is paying)(?: me)? {_MONEY}(?P<rest>.*)", c, re.I)) and (client := _known(m["name"])):
        intent()
        text, due = _due(m["rest"])
        add(client, "payment", re.sub(r"^(?:for|as) (?:the |an? )?", "", text), _amount(m), due)
        say(f"Noted: {client} owes you {_money(_amount(m))}{', due ' + _on(due.isoformat()) if due else ''}.")
        return True
    if (m := re.fullmatch(rf"{_N} (?:has |have |just )*paid(?: me)?(?: {_MONEY})?(?: .*)?", c, re.I)) and (client := _known(m["name"])):
        intent()
        owed = [i for i in open_items(client) if i["kind"] == "payment"]
        left = _amount(m) if m["amount"] else float("inf")
        for i in owed:
            if left >= i["amount"]:
                _done(i)
                left -= i["amount"]
            elif left > 0:
                with db.connect() as d:
                    d.execute("UPDATE client_items SET amount = ? WHERE id = ?", (i["amount"] - left, i["id"]))
                left = 0
        still = sum(i["amount"] for i in open_items(client) if i["kind"] == "payment")
        say(f"Nice. {client} still owes {_money(still)}." if still else f"Nice, {client} is all paid up." if owed else f"Good. I had no open payment for {client}.")
        return True
    if ((m := re.fullmatch(rf"(?:i |i've |i have )?(?:promised|owe|told) {_N} (?:that i(?:'ll| will)(?: send| give| do| make| finish)?(?: them| him| her)? |i(?:'ll| will)(?: send| give| do| make| finish)?(?: them| him| her)? |to (?:send|give|do|make|finish)(?: them| him| her)? )?(?P<rest>(?:the|an?|their|his|her|some|to|new|updated|\d).+)", c, re.I))
            or (m := re.fullmatch(rf"(?:the |a )?deadline (?:for|with|of) {_N}(?:'s (?P<what>.+?))? is (?P<rest>.+)", c, re.I)) or (m := re.fullmatch(rf"{_N}'s (?P<what>.+?) is due (?P<rest>.+)", c, re.I))) and (client := _known(m["name"])):
        intent()
        kind = "deadline" if "due" in low.split() or "deadline" in low.split() else "promise"
        text, due = _due(m["rest"])
        if kind == "deadline":
            text, due = (m["what"] or ""), due
            if not due:
                say("Which day is that? Say it like: the deadline for " + client.split()[0] + " is 20 January.")
                return True
        add(client, kind, text, 0, due)
        say(f"Noted: {'for ' + client + ', ' + (text or 'the work') if kind == 'deadline' else 'you promised ' + client + ' ' + text}{', due ' + _on(due.isoformat()) if due else ''}.")
        return True
    if (m := re.fullmatch(rf"(?:i |i've |i have )?(?:just )?(?:sent|delivered|gave|finished|done with|handed) {_N} (?:the |their |his |her )?(?P<what>.+)|(?:mark|tick off) (?:the )?(?P<what2>.+?) (?:for|of) (?P<name2>.+?)(?: as)? (?:done|finished|sent)", c, re.I)) and (client := _known(m["name"] or m["name2"])):
        words = set(re.findall(r"\w{3,}", (m["what"] or m["what2"]).lower()))
        item = next((i for i in open_items(client) if i["kind"] != "payment" and words & set(re.findall(r"\w{3,}", i["text"].lower()))), None)
        if item:
            intent()
            _done(item)
            say(f"Ticked off: {item['text']} for {client}.")
        return bool(item)
    if (m := re.fullmatch(rf"(?:draft|write|prepare|make)(?: me)?(?: an?| the)? (?:follow[- ]?up|reminder|message|update)(?: message)?(?: for| to| with) (?:my client )?{_N}|follow ?up with {_N.replace('name', 'name2')}", c, re.I)) and (client := _known(m["name"] or m["name2"])):
        intent()
        _offer(client, open_items(client), say)
        return True
    c = re.sub(r"^(.+?) (?:still )?(?:hasn'?t|has not|didn'?t|did not) (?:paid|pay|given?|sent|send)\b.*", r"what about \1", c, flags=re.I)
    if (m := re.fullmatch(rf"(?:what about|what'?s (?:up|open|pending) with|what is (?:open|pending) with|how is it going with|status of|tell me about|show me)(?: my)?(?: client)? {_N}", c, re.I)) and (client := _known(m["name"])):
        intent()
        items = open_items(client)
        say(f"{client}: " + "; ".join(_line(i) for i in items[:5]) + "." if items else f"Nothing is open with {client}.")
        return True
    return False
