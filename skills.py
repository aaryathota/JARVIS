"""
Commands for the newer skills: seeing the screen, long-term memory, files and deep research.
handle() returns True when it dealt with the command. Runs before the AI router, like quick_commands.
"""

import os
import re

import file_reader
import jarvis_events
import long_memory
import screen_reader

_POLITE = re.compile(r"^(?:(?:hey|ok|okay|hi)\s+)?(?:jarvis[, ]+)?(?:(?:can|could|will|would) you\s+)?(?:please\s+)?", re.I)


def handle(command, say):
    c = _POLITE.sub("", (command or "").strip()).strip(" .!?")
    plain = re.sub(r"[^\w\s]", "", c.lower()).strip()
    try:
        return _memory(c, plain, say) or _look(c, say) or _research(c, say)
    except Exception as e:
        print(f"[SKILLS ERROR] {type(e).__name__}: {e}")
        say("Something went wrong with that. The log has the details.")
        return True


def _memory(c, plain, say):
    if m := re.fullmatch(r"(?:remember|note|don'?t forget|keep in mind)(?: that)?[,:]? (?!me to\b|to\b|when\b|what\b)(.+)", c, re.I | re.S):
        jarvis_events.emit("intent", name="memory_save")
        fact = re.sub(r"^(i|i'm|im|my)\b", lambda w: {"i": "I", "my": "My"}.get(w[0].lower(), "I'm"), m.group(1), flags=re.I)
        say("Got it. I'll remember that." if long_memory.remember(fact)
            else "I don't save passwords, card numbers or codes. Keep those in a password manager.")
        return True
    if re.fullmatch(r"(?:what|everything) (?:do )?you (?:know|remember) about me|what (?:do|have) you (?:remember|remembered)"
                    r"|(?:show|list|read)(?: me)? (?:my|your) memor(?:y|ies)|what have i told you", plain):
        facts = [m["text"] for m in long_memory.all_memories()]
        say("I don't know much about you yet. Say remember that, and then a fact." if not facts else
            f"I remember {len(facts)} thing{'s' if len(facts) > 1 else ''}. " + ". ".join(facts[:6]) + "."
            + (" The rest are in my memory page." if len(facts) > 6 else ""))
        return True
    if m := re.fullmatch(r"forget (?:that |about |what i said about |that i )?(.+)", plain):
        found = long_memory.matching(m.group(1))
        if not found:
            return False                                # "forget it": not about a memory
        if len(found) > 1:
            say(f"I have {len(found)} memories about that. Open my memory page to choose which to delete.")
            return True
        long_memory.forget(found[0]["id"])
        say(f"Forgotten: {found[0]['text']}.")
        return True
    return False


def _look(c, say):
    if file_reader.wants(c):
        jarvis_events.emit("intent", name="reading")
        say(file_reader.ask(c))
        return True
    if screen_reader.wants(c):
        jarvis_events.emit("intent", name="screen")
        say(screen_reader.look(c))
        return True
    return False


def _research(c, say):
    m = re.fullmatch(r"(?:do |run |start )?(?:a |some )?deep[- ]?(?:research|dive)(?: (?:on|about|into|for))? (.+)", c, re.I) \
        or re.fullmatch(r"research (.+?) (?:in depth|in detail|properly|for me)", c, re.I)
    if not m:
        return False
    jarvis_events.emit("intent", name="research")
    from deep_research import research
    summary, path = research(m.group(1))
    say(summary + (" The full report with its sources is in the reports folder." if path else ""))
    jarvis_events.emit("report", path=path)
    return True


def read_file(path, say):
    """A file was dropped on the robot"""
    jarvis_events.emit("intent", name="reading")
    problem = file_reader.load(os.path.abspath(path))
    say(problem or file_reader.ask())
    return not problem
