"""
Check the training and test commands before any training.  Run:  python training/check_examples.py
Offline: no AI call, and the instant commands are only matched, never carried out.
"""

import csv
import os
import sys
from collections import Counter
from difflib import SequenceMatcher
from unittest.mock import MagicMock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import intent_router as ir
import keyword_intents as kw
import quick_commands as qc

FIELDS = ["command", "context", "intent", "target", "open_browser", "video_format"]
VIDEO_INTENTS = {"youtube_shorts", "clip_live", "daily_clips"}
MIN_PER_INTENT = 4

# Stand-ins, so matching a command can't press keys, open tabs or save places
_real = qc.pc
qc.pc = MagicMock(SITES=_real.SITES, FOLDERS=_real.FOLDERS, norm=_real.norm)
qc.pc.find_app.return_value = None
qc.pc.focus_app.return_value = False
qc.pc.close_app.return_value = None
qc.pc.open_things.side_effect = lambda t: [t] if _real.norm(t) in _real.SITES else []
qc.nav = MagicMock()
qc.nav.split_mode.side_effect = lambda d: (d, "")
qc.nav.expand.side_effect = lambda d: d
qc.nav.nearby_url.return_value = qc.nav.save_place.return_value = ""
qc.webbrowser = MagicMock()


def handled_before_ai(command):
    """Name of the step that catches this command before the router's AI call, or ''."""
    if command == "stop" or command.startswith("stop "):
        return "main.py's own stop handling"
    if ir._norm(command) in ir._QUICK_LOOKUP:
        return "quick reply"
    if kw.detect(command)["intent"] in ("daily_clips", "channel_management"):
        return "pinned clipping phrase"
    if qc.handle(command, lambda text: None):
        return "instant command"
    return ""


def check(rows, seen=None, name="example"):
    errors, seen = [], {} if seen is None else seen
    for n, r in enumerate(rows, start=1):
        def bad(msg):
            errors.append(f"{name} {n}: {r.get('command')!r}: {msg}")

        if None in r or None in r.values():
            bad("wrong number of columns (put quotes around text that has a comma)")
            continue
        cmd, intent, browser, fmt = r["command"], r["intent"], r["open_browser"], r["video_format"]
        if not cmd.strip():
            bad("empty command")
        if intent not in ir.INTENTS:
            bad(f"unknown intent {intent!r}")
        key = (ir._norm(cmd), ir._norm(r["context"]))
        if key in seen:
            bad(f"same as {seen[key]}")
        seen[key] = f"{name} {n}"
        if browser not in ("true", "false"):
            bad("open_browser must be true or false")
        if browser == "true" and intent not in ir.BROWSER_INTENTS:
            bad(f"{intent} may not open the browser")
        if fmt not in ("", "short", "video") or (fmt and intent not in VIDEO_INTENTS):
            bad(f"video_format {fmt!r} not allowed here")
        if r["target"] and intent not in ir.USE_TARGET:
            bad(f"JARVIS ignores target for {intent}; leave it empty")
        if "http" not in cmd and cmd.replace("'", "") != ir._norm(cmd):
            bad("write it as speech recognition would: lowercase, only apostrophes")
        if step := handled_before_ai(cmd):
            bad(f"never reaches the AI ({step})")
    return errors


def near_copies(test, train):
    """Test commands almost identical to a training one: they would make the score look too good."""
    found = []
    for t in test:
        a = ir._norm(t["command"])
        for r in train:
            b = ir._norm(r["command"])
            x, y = set(a.split()), set(b.split())
            if len(x & y) / len(x | y) >= 0.7 or SequenceMatcher(None, a, b).ratio() >= 0.85:
                found.append(f"  {t['command']!r} ~ {r['command']!r}")
                break
    return found


def load(name):
    with open(os.path.join(HERE, name), encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            sys.exit(f"{name}: columns must be: {','.join(FIELDS)}")
        return list(reader)


def main():
    seen, errors = {}, []       # shared, so a test command can't also be a training command
    for name, minimum in (("router_examples.csv", MIN_PER_INTENT), ("router_test.csv", 1),
                          ("router_test_2.csv", 1)):
        rows = load(name)
        errors += check(rows, seen, name)
        counts = Counter(r["intent"] for r in rows)
        print(f"{name}: {len(rows)} examples, "
              f"{sum(1 for i in ir.INTENTS if counts[i])} of {len(ir.INTENTS)} intents")
        thin = [f"{i} ({counts[i]})" for i in ir.INTENTS if counts[i] < minimum]
        if thin:
            print(f"  need at least {minimum}: " + ", ".join(thin))
    if copies := near_copies(load("router_test_2.csv"), load("router_examples.csv")):
        print(f"{len(copies)} test commands are too close to training ones:\n" + "\n".join(copies))
    print("\n".join(errors) or "No mistakes found.")
    return 1 if errors or copies else 0


if __name__ == "__main__":
    sys.exit(main())
