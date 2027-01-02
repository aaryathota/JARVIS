"""
Skills you teach him: tell him the steps, let him watch you, or keep what he has just done in agent mode. A skill is a name and how it is
done, in words; agent mode does it again, also when a window or page looks a little different. While watching he notes which windows
you use and the names of what you click, never what you type, and nothing in private windows.
"""

import ctypes
import re
import threading
import time
from datetime import datetime

import agent
import hands
import jarvis_events
import long_memory
import screen_reader
from db import connect

_done = threading.Event()
_watching = threading.Lock()
_DO = r"(?:open|play|start|set|turn|put|go to|close|launch|search|run|show|tell|read|check|make|write|draw|remind|mute|pause|switch|minimi[sz]e|maximi[sz]e|find|lock|take)"


def _table(c):
    c.execute("CREATE TABLE IF NOT EXISTS skills (name TEXT PRIMARY KEY, how TEXT NOT NULL, made TEXT NOT NULL)")


def skills():
    """{name: how}"""
    with connect() as c:
        _table(c)
        return {r["name"]: r["how"] for r in c.execute("SELECT name, how FROM skills ORDER BY made")}


def newest():
    """[(name, when)] of the last one"""
    with connect() as c:
        _table(c)
        return [tuple(r) for r in c.execute("SELECT name, made FROM skills ORDER BY made DESC LIMIT 1")]


def _norm(name):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", name.lower())).strip()


def save(name, how):
    """What is wrong with it, or ''"""
    from companion.brain import own_command
    import team
    from workflow_manager import workflow_manager
    name = re.sub(r"^(?:my|the|a) | (?:right now|now|please)$", "", _norm(name))
    if not 2 < len(name) <= 90 or own_command(name) or workflow_manager.find(name) or team.match(name, workflow_manager.workflows)[0] or name.split()[0] in ("stop", "cancel"):
        return "I can't use that name. Try another one."
    if long_memory._SECRET.search(how):
        return "That has a password or a code in it, so I won't keep it."
    with connect() as c:
        _table(c)
        c.execute("INSERT OR REPLACE INTO skills VALUES (?, ?, ?)", (name, how[:4000], datetime.now().isoformat(timespec="seconds")))
    return ""


def find(command):
    """The skill a command names ("do my invoice thing", "movie night"), or None"""
    said = re.sub(r"^(?:(?:hey|ok|okay|jarvis|please|can you|could you|now) )+", "", _norm(command))
    said = re.sub(r" (?:please|right now|now|for me|again)$", "", said)
    plain = lambda text: re.sub(r"\bwanna\b", "want to", re.sub(r"\bgonna\b", "going to", text))
    names = {said, *(m[1] for m in [re.fullmatch(r"(?:do|run|start|use|begin)(?: my| the)?(?: skill)?(?: called| named)? (.+?)(?: skill| thing)?", said)] if m)}
    names, known = {plain(n) for n in names}, skills()
    return next((n for n in known if plain(n) in names), None) \
        or next((n for n in known if len(long_memory._words(said)) > 1 and plain(n).startswith(plain(said) + " ")), None)      # the first part of a long one


def run(name, say):
    """What he can do at once by himself, step by step; the first step that needs thinking, and all after it, go to the agent"""
    import quick_commands
    how = skills()[name]
    if how.startswith("I watched") or "\nLast time it went like this:\n" in how:
        return agent.run(name, say, how)
    steps = [s.strip(" .") for line in how.splitlines() for s in re.split(rf"\s*(?:,|\band then\b|\bthen\b|\band\b)\s*(?={_DO}\b)", re.sub(r"^\d+\. ", "", line), flags=re.I) if s.strip(" .")]
    for n, step in enumerate(steps):
        if agent.control.is_cancelled():
            return False
        if not quick_commands.handle(step, say):
            return agent.run(name, say, "\n".join(steps[n:]) + ("\nAlready done, don't repeat: " + "; ".join(steps[:n]) if n else ""))
    return True


def _ask(question, say):
    """Ask aloud; the next phrase is the answer"""
    import voice
    say(question)
    return voice.listen().strip(" .")


def _told(name, how, say):
    if not how:
        import voice
        say(f"Okay. Tell me the steps for {name}, one at a time. Say done when that's all.")
        steps, quiet = [], 0
        while len(steps) < 20 and quiet < 3:
            step = voice.listen().strip(" .")
            if re.fullmatch(r"(?:jarvis )?(?:(?:i'?m |we'?re |okay |ok )?(?:done|finished)|that'?s (?:it|all)|stop)", step.replace(",", ""), re.I):
                break
            quiet = 0 if step else quiet + 1
            steps += [step] if step else []
        how = "\n".join(f"{n}. {s}" for n, s in enumerate(steps, 1))
    say((save(name, how) or f"Learned. Say {name} and I'll do it.") if how else "I didn't hear any steps, so I kept nothing.")


# ---------------------------------------------------------------- watching
def _under(x, y):
    """(kind, name) of what is at that place"""
    try:
        api, U = hands._uia()
        e = api.ElementFromPoint(U.tagPOINT(x, y))
        return hands._KINDS.get(e.CurrentControlType, "place"), " ".join((e.CurrentName or "").split())[:60]
    except Exception:
        return "place", ""


def _note(steps, line):
    if not steps or steps[-1] != line:
        steps.append(line)


def watch(seconds=300, every=.02):
    """The steps you do until you say you're done: windows, and the names of what you click"""
    import desktop_control as pc
    user32, steps, window, down, checked, private = ctypes.windll.user32, [], "", False, 0, False
    _done.clear()
    until = time.monotonic() + seconds
    while time.monotonic() < until and len(steps) < 60:
        agent.control.is_cancelled() and _done.set()
        if _done.is_set():
            break
        if time.monotonic() - checked > .4:
            checked = time.monotonic()
            private = bool(screen_reader.private_window()) or pc.front_is_his()
            title = "" if private else re.sub(r"^\(\d+\) ", "", screen_reader.front_title())[:80]
            if title and title != window:
                window = title
                _note(steps, f"used the window \"{title}\"")
        pressed = bool(user32.GetAsyncKeyState(1) & 0x8000)
        if pressed and not down and not private:
            kind, name = _under(*hands._Mouse().at)
            if name:
                _note(steps, f"clicked in the box \"{name}\" and may have typed something there" if kind == "box" else f"clicked the {kind} \"{name}\"")
        down = pressed
        time.sleep(every)
    return steps


def _watch(name, say):
    if not _watching.acquire(blocking=False):
        say("I'm already watching.")
        return
    try:
        say("I'm watching. I note the windows and buttons you use, not what you type. Say Jarvis, I'm done, when you're finished.")
        jarvis_events.emit("line", text="Watching you to learn")
        steps = watch()
    finally:
        _watching.release()
    if not steps or agent.control.is_cancelled():
        say("I didn't see anything to learn.")
        return
    name = name or _ask(f"I saw {len(steps)} steps. What should I call it?", say)
    how = "I watched the user do this. What they typed wasn't recorded, so ask for anything you need to know.\n" + "\n".join(f"{n}. They {s}" for n, s in enumerate(steps, 1))
    say(save(name, how) or f"Learned {name}. Say {name} and I'll do it.") if name else say("I didn't hear a name, so I kept nothing.")


def handle(c, say):
    low = _norm(c)
    if _watching.locked() and re.fullmatch(r"(?:(?:okay|ok|im|i am|thats|that is|were|now) )*(?:done|finished|it|all|stop watching(?: me)?)", low):
        _done.set()
        return True
    if m := re.fullmatch(r"(?:watch|look at)(?: (?:me|this|what i do|how i do (?:this|it)))(?: (?:and|to) learn(?: (?:it|this|how to))?)?(?: (?:do|doing))?(?: (?:it|this))?(?: (?:as|called|and call it) )?(.*)", low):
        _watch(m[1].strip(), say)
        return True
    if m := re.fullmatch(r"(?:save|keep|remember|learn) (?:that|this|it|what you (?:just )?did|how you did (?:that|it)) as (?:a |my |the )?(?:new )?(?:skill )?(?:called |named )?(.+)", low):
        if not agent.last["result"]:
            say("There's nothing to keep yet. I keep what I did in my last whole job.")
            return True
        how = f"{agent.last['job']}\nLast time it went like this:\n" + "\n".join(f"{n}. {s}" for n, s in enumerate(agent.last["steps"], 1))
        say(save(m[1], how) or f"Saved. Say {m[1]} and I'll do it again.")
        return True
    if m := (re.fullmatch(r"(?:learn|teach you|i(?:'ll| will| want to)? teach you|let me teach you|add|make|create)(?: how to)?(?: (?:a|the|this))?(?: new)? skill(?:,? (?:called|named))?[:,]? ([^:]+?)(?:\s*[:,]\s*(.+))?", c, re.I | re.S)
             or re.fullmatch(r"learn how to ([^:]+?)\s*[:,]\s*(.+)", c, re.I | re.S) or re.fullmatch(r"(?:whenever|when|if|every time) i say [\"']?([^,\"':]+?)[\"']?\s*[,:]\s*(?:then |you should |i want you to |you )?(.+)", c, re.I | re.S)
             or re.fullmatch(rf"(?:whenever|when|if|every ?time) i (?:say|tell you|mention)(?: to you)?(?: that)? (.+?),? (?:(?:then|please|you should|you must|i(?:'d| would)? (?:want|like|need) you to) )+({_DO}\b.+)", c, re.I | re.S)
             # speech has no commas: the phrase ends where the first thing to do begins
             or re.fullmatch(rf"(?:whenever|when|if|every ?time) i (?:say|tell you)(?: that)? (?!(?:i(?: want to| wanna)?|lets|let's|to|time to) {_DO}\b)(\S+(?: \S+){{0,13}}?),? (?:then |you should |i want you to |you )?({_DO}\b.+)", c, re.I | re.S)
             or re.fullmatch(r"(?:whenever|when|every ?time) i say ((?:[\w']+ ?){1,4})()", c, re.I)):
        _told(_norm(m[1]), (m[2] or "").strip(), say)
        return True
    if re.fullmatch(r"(?:what|which) skills (?:do you have|have you learne?[dt]|have i taught you|do you know)|(?:show|list)(?: me)? (?:my|your|the|all) skills|what have i taught you|what have you learne?[dt]", low):
        names = list(skills())
        say(f"I've learned {len(names)}: {', '.join(names[:12])}." if names else "You haven't taught me any yet. Say: when I say movie night, open Netflix and set the volume to 40.")
        return True
    if m := re.fullmatch(r"(?:forget|delete|remove) (?:the |my )?skill(?: called| named)? (.+)|(?:forget|delete|remove) (?:the |my )?(.+) skill", low):
        name = re.sub(r"^(?:my|the|a) ", "", m[1] or m[2])
        with connect() as db:
            _table(db)
            gone = db.execute("DELETE FROM skills WHERE name = ?", (name,)).rowcount
        say(f"Forgotten: {name}." if gone else f"I don't have a skill called {name}.")
        return True
    return False
