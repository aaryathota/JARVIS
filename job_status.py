"""
Shorts job status - one shared place the pipeline reports to and the dashboard reads from.
Works for jobs started from the dashboard AND by voice.
"""

import math
import threading
import time
from collections import deque

import tasks

_lock = threading.Lock()
_state = {}
_log = deque(maxlen=400)


def _blank():
    return {"running": False, "step": "Awaiting orders, sir…", "total": 0,
            "clips": [], "result": [], "url": "", "error": "", "cancelled": False, "stage": "", "since": 0.0, "part": None, "percent": 0}


_state.update(_blank())


def start(total, url=""):
    with _lock:
        _state.update(_blank())
        _state.update(running=True, total=total, url=url, step="Starting…",
                      clips=[{"n": i + 1, "status": "queued", "detail": "", "start": None,
                              "reason": "", "title": "", "url": "", "id": ""} for i in range(total)])
        _log.clear()


# what a Short goes through: (what you see, usual seconds). The first four happen once per source video, the rest for each clip.
STAGES = {"reading": ("Reading the source video", 15), "subtitles": ("Getting its subtitles", 40), "listening": ("Listening for the best moment", 240),
          "picking": ("Choosing the best moment", 20), "downloading": ("Downloading only that part", 60),
          "cutting": ("Cutting it and adding captions", 120), "uploading": ("Uploading it to YouTube", 45)}
_PREPARE = 4


def step(text):
    with _lock:
        _state["step"] = text


def stage(name, part=None):
    """Where the job is now; `part` is how much of this stage is done (0 to 1) when that is known"""
    with _lock:
        if _state["running"] and not _state["cancelled"]:
            if name != _state["stage"]:
                _state.update(stage=name, since=time.time(), step=STAGES[name][0])
            _state["part"] = part


def _progress():
    """(percent, seconds left) from how long each stage usually takes; the lock is held"""
    if not _state["running"] or not _state["stage"]:
        return 0, None
    names, usual = list(STAGES), [seconds for _, seconds in STAGES.values()]
    at, once, each = names.index(_state["stage"]), sum(usual[:_PREPARE]), sum(usual[_PREPARE:])
    clips = max(1, _state["total"])
    finished = sum(c["status"] in ("done", "saved", "failed") for c in _state["clips"])
    spent = time.time() - _state["since"]
    part = _state["part"] if _state["part"] is not None else 1 - math.exp(-1.4 * spent / usual[at])      # slows down, never claims to be finished
    before = sum(usual[:at]) + usual[at] * part + finished * each
    whole = once + clips * each
    _state["percent"] = max(_state["percent"], min(99, int(100 * before / whole)))           # it never runs backwards
    return _state["percent"], whole - before


def describe():
    """The job in a sentence or two, or '' when none is running"""
    with _lock:
        if not _state["running"]:
            return ""
        percent, left = _progress()
        if _state["cancelled"] or left is None:
            return _state["step"].rstrip("…") + "."
        many = _state["total"] > 1
        done = sum(c["status"] in ("done", "saved") for c in _state["clips"])
        return (f"Your {'videos are' if many else 'Short is'} about {percent} percent done" + (f", {done} of {_state['total']} finished" if many else "")
                + f". Right now: {_state['step'][0].lower() + _state['step'][1:]}. Roughly {max(1, round(left / 60))} minute{'s' if left >= 90 else ''} to go.")


def clip(n, **fields):
    """Update clip number n (1-based): status, detail, start, reason, title, url, id."""
    if fields.get("status") in STAGES:
        stage(fields["status"])
    with _lock:
        if 1 <= n <= len(_state["clips"]):
            _state["clips"][n - 1].update(fields)


def finish(result=None, error=""):
    with _lock:
        _state["running"] = False
        _state["result"] = list(result or [])
        _state["error"] = error
        _state["step"] = (f"Mission complete — {len(_state['result'])} Short(s) uploaded"
                          if _state["result"] else "Cancelled" if _state["cancelled"]
                          else "Finished — nothing was uploaded (see log)")


def cancel():
    """Stop the running job before its next clip or upload"""
    with _lock:
        if _state["running"]:
            _state.update(cancelled=True, step="Stopping after this step…")


def cancelled():
    task = tasks.current()
    with _lock:
        return _state["running"] and _state["cancelled"] or bool(task and task.cancel.is_set())


def is_running():
    with _lock:
        return _state["running"]


def snapshot():
    with _lock:
        _progress()
        snap = dict(_state)
        snap["clips"] = [dict(c) for c in _state["clips"]]
        snap["log"] = list(_log)[-120:]
        return snap


def say(*args, sep=" ", **kwargs):
    """print() that also records the line for the dashboard log."""
    msg = sep.join(str(a) for a in args)
    try:
        print(msg, **kwargs)
    except Exception:
        pass
    stamp = time.strftime("%H:%M:%S")
    for line in msg.split("\n"):
        if line.strip():
            _log.append(f"{stamp}  {line.strip()}")