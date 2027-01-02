"""
"What went wrong today?" He goes through his own log for the commands he missed, misheard or couldn't do, and asks what you meant.
Your answer becomes a skill, so the same words work the next time. Everything stays on this PC: no AI reads the log.
"""

import os
import re
from datetime import date, timedelta
from difflib import SequenceMatcher

import jarvis_events
import learned

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "jarvis.log")
MOST = 5                                              # questions in one go
_ASKED = re.compile(r"^(?:(?:what|did anything|has anything|anything) (?:went|go|gone|goes) wrong|what did you (?:miss|mishear|get wrong|not understand|fail at)|(?:run|do|start) (?:a |your |the )?self ?check|self ?check"
                    r"|check your ?self|(?:check|go through|read|look at) (?:your|the) (?:own )?logs?|learn from your mistakes|what mistakes did you make)(?P<day> today| yesterday)?(?: (?:and|then) .+)?$")
_TROUBLE = re.compile(r"\b(?:couldn'?t|can'?t (?:do|find|reach|see|open|read)|i don'?t (?:have|know|see)|didn'?t (?:work|find|finish|start|hear|catch|understand|see)|something broke|went wrong|something like|i(?:'m| am) hearing|did you mean|isn'?t (?:there|running|set up))\b", re.I)
_LEFT = re.compile(r"(?:skip|next|no|nope|nothing|never ?mind|forget it|leave it|ignore it|not for you)(?: (?:one|it|that|that one))?", re.I)
_END = re.compile(r"(?:stop|cancel|enough|that'?s enough|that'?s all|i'?m done|done|later|not now)\b.*", re.I)


def _bare(text):
    return learned._norm(re.sub(r"^(?:(?:hey|ok|okay) )?jarvis\b[, ]*|[, ]*\bjarvis$", "", text.strip(), flags=re.I))


def _alike(a, b):
    return SequenceMatcher(None, a, b).ratio() > .78


def missed(day, lines=None):
    """([(what you said, why it counts)], {error: how often}) of one day, the newest last"""
    import voice
    if lines is None:
        lines = []
        for path in (LOG + ".1", LOG):
            if os.path.exists(path):
                with open(path, encoding="utf-8", errors="replace") as f:
                    lines += f
    talks, errors = [], {}
    for line in lines:
        m = re.match(rf"{day:%Y-%m-%d} (\d\d):(\d\d):(\d\d) \w+ (.*)", line)
        if not m:
            continue
        at, text = int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]), m[4].strip()
        if text.startswith("[You said:]"):
            talks.append({"at": at, "said": text[11:].strip(), "why": "", "on": True})
        elif text.startswith("[IGNORED]") and talks:
            talks[-1]["on"] = False
            if voice.clear_order(talks[-1]["said"]):
                talks[-1]["why"] = "I didn't think it was for me"
        elif text.startswith("[SPEAK OUT LOUD]") and talks and at - talks[-1]["at"] < 180 and _TROUBLE.search(text) and talks[-1]["on"]:
            talks[-1]["why"] = talks[-1]["why"] or "I answered: " + text[16:].strip().rstrip(".")[:90]
        elif e := re.match(r"(\[[A-Z ]+\]) .*?\b(\w*(?:Error|Exception))\b", text):
            if e[2] != "RateLimitError":
                errors[f"{e[2]} in {e[1].strip('[]').lower()}"] = errors.get(f"{e[2]} in {e[1].strip('[]').lower()}", 0) + 1
    for first, second in zip(talks, talks[1:]):
        if not first["why"] and first["on"] and voice.named(first["said"]) and second["at"] - first["at"] < 90 and len(_bare(first["said"]).split()) > 1 and _alike(_bare(first["said"]), _bare(second["said"])):
            first["why"] = "you had to say it again"
    found, known = [], learned.skills()
    for t in talks:
        words = _bare(t["said"])
        if t["why"] and len(words.split()) > 1 and len(words) <= 90 and words not in known and not any(_alike(words, _bare(f[0])) for f in found):
            found.append((t["said"], t["why"]))
    return found, errors


def _teach(said, why, say):
    """Ask what was meant and keep it. False when you've had enough."""
    from voice import listen
    words = _bare(said)
    say(f"You said: {words}. {why[0].upper() + why[1:]}. What should I do when you say that?")
    answer = (listen() or listen() or "").strip(" .!?")
    if not answer or _END.fullmatch(answer):
        return False
    if _LEFT.fullmatch(answer):
        return True
    how = re.sub(r"^(?:(?:hey |ok )?jarvis[, ]+)?(?:(?:i (?:meant|wanted|want)|you should|it means|that means|it should|please)(?: you)?(?: to)?|to) ", "", answer, flags=re.I)
    if _bare(how) == words:
        say("That's the same sentence. I'll leave it for now.")
    else:
        say(learned.save(words, how) or f"Got it. When you say {words}, I'll do this: {how}.")
    return True


def handle(c, say):
    low = re.sub(r"^(?:(?:hey|ok|okay|jarvis|please|so|and|can you|could you) )+", "", re.sub(r"[^\w' ]", "", c.lower()).strip())
    m = _ASKED.fullmatch(low)
    if not m:
        return False
    jarvis_events.emit("intent", name="self_check")
    day = date.today() - timedelta(days=1 if (m["day"] or "").strip() == "yesterday" else 0)
    name = "yesterday" if day < date.today() else "today"
    found, errors = missed(day)
    broke = ", ".join(f"{what}{f' {n} times' if n > 1 else ''}" for what, n in sorted(errors.items(), key=lambda e: -e[1])[:3])
    broke = f" Errors in the log: {broke}." if broke else ""
    if not found:
        say(f"I found no missed commands {name}.{broke}")
        return True
    now = found[-MOST:][::-1]
    say(f"I found {len(found)} command{'s' if len(found) > 1 else ''} that didn't go well {name}.{broke} Tell me what you meant, or say skip or stop.")
    for said, why in now:
        if not _teach(said, why, say):
            break
    say("Thanks. That's it for now.")
    return True
