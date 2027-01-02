"""
Commands for the newer skills: seeing the screen, long-term memory, files, research, and which AI answers.
handle() returns True when it dealt with the command. Runs before the AI router, like quick_commands.
"""

import os
import re

import about_me
import agent
import extras
import file_reader
import jarvis_events
import learned
import long_memory
import my_files
import office
import screen_reader
import tasks
from companion import settings

_POLITE = re.compile(r"^(?:(?:hey|ok|okay|hi|hello|yo|no|so|and|now|then)[, ]+)*(?:jarvis[, ]+)?(?:(?:can|could|will|would) you\s+)?(?:please\s+)?", re.I)


def handle(command, say):
    c = _POLITE.sub("", (command or "").strip()).strip(" .!?")
    plain = re.sub(r"[^\w\s]", "", c.lower()).strip()
    try:
        return _which_ai(plain, say) or about_me.handle(plain, say) or learned.handle(c, say) or my_files.handle(c, say) or _voice(plain, say) or _memory(c, plain, say) or extras.handle(c, say) or agent.handle(c, say) or office.handle(c, say) or _look(c, say) or _research(c, say)
    except Exception as e:
        print(f"[SKILLS ERROR] {type(e).__name__}: {e}")
        say("Something went wrong with that. The log has the details.")
        return True


def _which_ai(plain, say):
    import ai
    if m := re.fullmatch(r"(?:use|switch (?:to|over to)|change to|go (?:back )?to) (claude|cloud|groq|grok|grock|auto(?:matic)?|both)(?: ai| api| mode)?(?: instead| now)?", plain):
        name = "claude" if m[1] in ("claude", "cloud") else "auto" if m[1] in ("auto", "automatic", "both") else "groq"
        trouble = ai.use(name)
        if not trouble:
            settings.save({**settings.load(), "ai": name})
            jarvis_events.emit("ai", name=name)
        say(trouble or ("Okay. Groq takes the quick things and Claude the hard ones." if name == "auto" else f"Okay, I'm using {name.title()} now."))
        return True
    if re.fullmatch(r"(?:what|which) (?:ai|model|brain) are you (?:using|running|on)(?: now| right now)?|are you using (?:claude|groq)(?: now)?", plain):
        say(("Both: Groq for quick things, Claude for coding and hard questions." if ai.chosen == "auto" else f"I'm using {ai.chosen.title()}.")
            + (f" But the last time I asked Claude, {ai.problem}." if ai.chosen != "groq" and ai.problem else ""))
        return True
    return False


def _voice(plain, say):
    if re.fullmatch(r"(?:learn|remember|recogni[sz]e|get to know) my voice(?: again)?", plain):
        import voice
        voice.learn_you(say)
        return True
    if re.fullmatch(r"(?:forget|delete|remove) my voice(?:print)?|listen to (?:everyone|everybody|anyone)(?: again)?", plain):
        import who
        who.forget()
        say("Done. I no longer know your voice, so I listen to everyone the same.")
        return True
    if re.fullmatch(r"(?:do you (?:know|recogni[sz]e) my voice|who am i|whose voice is this)", plain):
        import voice
        import who
        if who.knows_you():
            say("It's you." if voice.by_you else "I know your voice, but I'm not sure this is it.")
        elif plain == "who am i":
            return False
        else:
            say("Not yet. Say learn my voice, and I'll get to know it.")
        return True
    return False


def _forget_last(plain, say):
    """"Forget that": the newest thing he learned in the last ten minutes, a command or a fact"""
    from datetime import datetime, timedelta
    since = (datetime.now() - timedelta(minutes=10)).isoformat(timespec="seconds")
    facts = [(m["created_at"], "fact", m) for m in long_memory.all_memories()[:1]]
    new = max([x for x in [*facts, *((made, "skill", name) for name, made in learned.newest())] if x[0] >= since], default=None, key=lambda x: x[0])
    if not new:
        if plain.split()[-1] == "it" or "forget" not in plain:
            return False                                # "delete that" can be about what is on the screen
        say("I hadn't saved anything just now, so there's nothing to forget.")
    elif new[1] == "fact":
        long_memory.forget(new[2]["id"])
        say(f"Forgotten: {new[2]['text']}.")
    else:
        learned.handle(f"forget the skill {new[2]}", say)
    return True


def _memory(c, plain, say):
    if re.fullmatch(r"(?:actually |no |wait |oh |sorry )*(?:(?:forget|delete|remove|dont remember|dont save) (?:that|this)(?: (?:one|rule|memory|skill|command))?(?: and)? ?)+", plain) and _forget_last(plain, say):
        return True
    if re.fullmatch(r"(?:what|who) (?:do|did|have) i (?:owe|promise|promised)(?: to)?(?: (?:people|anyone|anybody|everyone|someone))?|(?:what are|whats|are there|do i have)?(?: (?:my|any|the))? ?(?:promises|deadlines)(?: (?:do i have|coming up|this week))?|whats (?:due|coming up)(?: (?:soon|this week|next))?", plain):
        due = long_memory.due(60)
        say("Nothing I know of. Say remember that, with a day in it, and I'll keep track." if not due else
            f"{len(due)} thing{'s' if len(due) > 1 else ''}. " + " ".join(f"{day}: {text}." for day, text in due[:6]))
        return True
    if (m := re.fullmatch(r"(?:what|everything) (?:do )?you (?:know|remember) about (?!me$|yourself$)(?:my )?(.+)|what did i (?:tell|say to) you about (?:my )?(.+)", plain)) and (facts := long_memory.about(m[1] or m[2])):
        say(". ".join(facts[:6]) + ".")
        return True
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
    m = re.fullmatch(r"(?:i (?:want|need)(?: you)? to |help me (?:to |with )?|lets )?(?:(?:do|run|start|conduct|make|perform)(?: me)? )?(?:(?:a|an|some) )?(?:(?:deep|proper|detailed|full|in[- ]depth)[- ]?)?"
                     r"(?:research|deep[- ]?dive)(?: (?:on|about|into|for|regarding))? (.+)", c, re.I)
    if not m or re.match(r"(?:papers?|projects?|team|was|is)\b", m[1], re.I):
        return False
    topic, show_in = research_topic(m[1])
    research(topic, say, show_in)
    return True


def research_topic(text):
    """("electric cars in depth and draw it in paint") -> ("electric cars", "paint")"""
    show_in = ""
    if m := re.search(r"[, ]+(?:and )?(?:(?:then )?(?:show|put|write|draw|open|explain|give)(?: (?:it|that|them|me|everything))* )?(?:in|on|with|using) (?:a )?"
                      r"(notepad|(?:ms |microsoft )?paint)$", text, re.I):
        text, show_in = text[:m.start()], "paint" if "paint" in m[1].lower() else "notepad"
    return re.sub(r"\s+(?:in depth|in detail|deeply|properly|for me)$", "", text, flags=re.I).strip(), show_in


def research(topic, say, show_in=""):
    """The agents research it together"""
    jarvis_events.emit("intent", name="research")
    jarvis_events.emit("team", names=["sage", "scout", "vera"])
    try:
        if re.fullmatch(r"(?:this|that|it|what(?:'?s| is) on (?:my|the) screen|(?:this|my|the) (?:page|screen|topic|article))", topic, re.I):
            tasks.step("screen", "Reading your screen for the topic")
            topic = screen_reader.topic()
            if not topic:
                say("I couldn't tell what to research from your screen. Say the topic and I'll start.")
                return
        import deep_research
        summary, path = deep_research.research(topic, show_in)
        say(summary)
        jarvis_events.emit("report", path=path)
    finally:
        jarvis_events.emit("team", names=[])


def read_file(path, say):
    """A file was dropped on the robot"""
    jarvis_events.emit("intent", name="reading")
    problem = file_reader.load(os.path.abspath(path))
    say(problem or file_reader.ask())
    return not problem
