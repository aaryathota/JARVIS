"""Marks router answers, so the Groq router and the trained model are scored by the same rules."""

import csv
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import intent_router as ir


def load(name):
    with open(os.path.join(HERE, name), encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def same_target(want, got):
    want, got = ir._norm(want), ir._norm(got)
    return want == got or bool(want and got and (want in got or got in want))


def report(name, rows, answers, seconds):
    """rows: test rows. answers: route()-style dicts in the same order. seconds: time per answer."""
    ok, wrong = Counter(), []
    for r, got in zip(rows, answers, strict=True):
        intent = got["intent"] == r["intent"]
        detail = (got["open_browser"] == (r["open_browser"] == "true")
                  and got["video_format"] == r["video_format"]
                  and (r["intent"] not in ir.USE_TARGET or same_target(r["target"], got["target"])))
        ok["intent"] += intent
        ok["all"] += intent and detail
        ok["ignored"] += intent and r["intent"] == "ignore"
        ok["wrongly ignored"] += got["intent"] == "ignore" and not intent
        if not intent:
            wrong.append(f"  {r['command']!r}: wanted {r['intent']}, got {got['intent']} ({got['confidence']:.2f})")
        elif not detail:
            wrong.append(f"  {r['command']!r}: right action, wrong detail: browser={got['open_browser']} "
                         f"format={got['video_format']!r} target={got['target']!r}")
    chatter = sum(r["intent"] == "ignore" for r in rows)
    print(f"\n{name} on {len(rows)} test commands")
    print(f"  right action:            {ok['intent']} ({ok['intent'] / len(rows):.0%})")
    print(f"  right action and detail: {ok['all']} ({ok['all'] / len(rows):.0%})")
    print(f"  overheard talk ignored:  {ok['ignored']} of {chatter}")
    print(f"  commands wrongly ignored: {ok['wrongly ignored']}")
    print(f"  typical wait:            {sorted(seconds)[len(seconds) // 2]:.2f} s")
    print("Wrong:\n" + "\n".join(wrong))
