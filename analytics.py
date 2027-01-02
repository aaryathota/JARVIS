"""Optional YouTube Analytics pull and compact picker-learning summaries."""

from __future__ import annotations

import re
from datetime import datetime
from statistics import median


from db import connect, init_db


def performance_summary(db_path: str | None = None) -> dict[str, dict[str, float]]:
    """Return average performance grouped by clip length and hook presence."""
    init_db(db_path)
    with connect(db_path) as connection:
        rows = connection.execute(
            """SELECT c.end_seconds - c.start_seconds AS length,
                      CASE WHEN c.hook_text != '' THEN 'hook' ELSE 'no_hook' END AS hook,
                      AVG(m.views) AS views, AVG(m.likes) AS likes
               FROM metrics m
               JOIN uploads u ON u.video_id = m.video_id
               JOIN clips c ON c.id = u.clip_id
               GROUP BY length, hook"""
        ).fetchall()
    return {
        f"{row['length']:.0f}s_{row['hook']}": {
            "views": float(row["views"] or 0),
            "likes": float(row["likes"] or 0),
        }
        for row in rows
    }


NEEDED, IN_A_GROUP = 8, 3                            # measured Shorts before the numbers say anything; and in each of the two groups compared


def _kinds(row):
    """What is compared: {question: group}"""
    hook, length = row["hook"] or "", row["length"] or 0
    return {"length": "under 25 seconds" if length < 25 else "25 to 35 seconds" if length <= 35 else "over 35 seconds",
            "hook": "no text at the start" if not hook.strip() else "a question at the start" if "?" in hook else "a number at the start" if re.search(r"\d", hook) else "a statement at the start",
            "words": "a hook of at most 4 words" if 0 < len(hook.split()) <= 4 else "a longer hook" if hook.strip() else None,
            "source": "clips from " + row["source"] if row["source"] else None}


def measured(db_path=None, now=None):
    """Every Short that has been public for two days: its newest numbers, hook, length and source"""
    init_db(db_path)
    now = now or datetime.now().astimezone()
    with connect(db_path) as c:
        rows = c.execute("""SELECT u.title, u.hook AS hook, u.source_channel AS source, u.publish_time AS at, c.end_seconds - c.start_seconds AS length, m.views AS views, m.likes AS likes, m.captured_at AS seen
                            FROM uploads u LEFT JOIN clips c ON c.id = u.clip_id JOIN metrics m ON m.id = (SELECT id FROM metrics WHERE video_id = u.video_id ORDER BY captured_at DESC LIMIT 1)
                            WHERE u.publish_time IS NOT NULL""").fetchall()
    old = []
    for row in rows:
        try:
            if (datetime.fromisoformat(row["seen"]) - datetime.fromisoformat(row["at"])).total_seconds() >= 48 * 3600:
                old.append(dict(row))
        except (TypeError, ValueError):
            pass
    return old


def what_works(rows):
    """[(better group, worse group, how many times the views)], the clearest first; [] while there is too little to go by"""
    if len(rows) < NEEDED:
        return []
    found = []
    for question in ("length", "hook", "words", "source"):
        groups = {}
        for row in rows:
            if kind := _kinds(row)[question]:
                groups.setdefault(kind, []).append(row["views"])
        ranked = sorted(((median(v), k) for k, v in groups.items() if len(v) >= IN_A_GROUP), reverse=True)
        if len(ranked) > 1 and ranked[0][0] >= 1.3 * max(1, ranked[-1][0]):
            found.append((ranked[0][1], ranked[-1][1], ranked[0][0] / max(1, ranked[-1][0])))
    return sorted(found, key=lambda f: -f[2])


def guidance(db_path=None):
    """For the AI that picks the next moment; '' while there is too little to go by"""
    try:
        best = what_works(measured(db_path))
    except Exception as e:                            # never the reason that a Short isn't made
        print(f"[PICKER] No lessons from earlier Shorts: {type(e).__name__}")
        return ""
    return "On this channel, more people watched " + "; ".join(f"{good} than {bad} ({times:.1f} times the views)" for good, bad, times in best[:3]) + ". Prefer that when two moments are equally good." if best else ""


_ASK = re.compile(r"(?:what|which)(?: kind of)?(?: (?:shorts?|videos?|clips?|hooks?|topics?))?(?: (?:works?|worked|do|does|did|performs?|performed))(?: (?:best|well|better|good))?(?: (?:on|for|with|in) (?:my|the|our) (?:channel|shorts?|youtube|videos?|clips?))?"
                  r"|what (?:have you|did you) learne?[dt]? (?:from|about) my (?:shorts?|videos?|clips?|channel)|(?:compare|analy[sz]e) my (?:shorts?|videos?|clips?)", re.I)


def handle(command, say):
    said = re.sub(r"^(?:(?:hey|ok|okay|jarvis|please|so|and|can you)[, ]+)+|[.!? ]+$", "", command.strip(), flags=re.I)
    if not _ASK.fullmatch(said) or not re.search(r"\b(?:shorts?|videos?|clips?|hooks?|channel|youtube)\b", said, re.I):
        return False
    rows = measured()
    best = what_works(rows)
    if best:
        top = max(rows, key=lambda r: r["views"])
        say("From " + str(len(rows)) + " Shorts: " + " ".join(f"{good[0].upper() + good[1:]} got {times:.1f} times the views of {bad}." for good, bad, times in best[:3]) + f" Your best one is {top['title']}, with {top['views']} views. I use this when I pick the next clip.")
    elif len(rows) < NEEDED:
        say(f"Too early to say. {len(rows)} of your Shorts ha{'s' if len(rows) == 1 else 've'} been public for two days with numbers, and I need at least {NEEDED} before I trust a pattern.")
    else:
        say(f"I compared {len(rows)} Shorts, and no length, hook or source clearly did better than the others yet.")
    return True
