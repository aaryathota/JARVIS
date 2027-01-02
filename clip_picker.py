"""
Clip Picker - finds the most clip-worthy moments in a video.

Signals (all free, no full-video download):
  1. YouTube "Most replayed" heatmap   (info["heatmaps"] from yt-dlp)  - what viewers rewatch
  2. Transcript text heuristics        (hooks, reactions, questions, numbers; sponsor reads penalised)
  3. AI ranking (Groq)                 - picks self-contained moments + writes an on-screen hook line
Moments start/end on sentence boundaries, never overlap, and respect min/max length.

Public API:
  pick_viral_moments(info, subtitle_anchor, duration, n, clip_seconds, min_len, max_len, kind)
      -> [{"start", "end", "score", "reason", "hook_text"}]
Callers: clip_automation.create_and_upload_clips_from_video, live_clipper.pick_moments
"""

import json
import re

from job_status import say

HOOK_WORDS = {
    "wait": 2, "no way": 3, "oh my god": 3, "what": 1, "insane": 3, "crazy": 3, "unbelievable": 3,
    "never": 1, "secret": 2, "mistake": 2, "truth": 2, "actually": 1, "why": 1, "how": 1,
    "watch this": 3, "look at this": 3, "let's go": 2, "bro": 1, "dude": 1, "million": 2,
    "dollars": 2, "won": 2, "lost": 2, "challenge": 2, "first time": 2, "last time": 1,
    "can't believe": 3, "shocked": 3, "funny": 1, "laugh": 2, "scream": 2, "help": 1,
}
SPONSOR_WORDS = ["sponsored", "sponsor", "promo code", "use code", "link in the description",
                 "link below", "subscribe", "like and subscribe", "patreon", "merch", "discount",
                 "brought to you by", "today's video is", "check out"]


# --------------------------------------------------------------------------
# Transcript
# --------------------------------------------------------------------------
def load_segments(subtitle_anchor):
    """Transcript as [{"start", "end", "text"}] from the yt-dlp json3 file next to `subtitle_anchor`."""
    try:
        from caption_generator import find_subtitle_file
        path = find_subtitle_file(subtitle_anchor) if subtitle_anchor else None
        if not path:
            return []
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        say(f"[PICKER] Could not read transcript: {e}")
        return []
    segs = []
    for ev in data.get("events", []):
        text = "".join(s.get("utf8", "") for s in ev.get("segs") or []).replace("\n", " ").strip()
        if not text:
            continue
        t0 = ev.get("tStartMs", 0) / 1000.0
        segs.append({"start": t0, "end": t0 + ev.get("dDurationMs", 0) / 1000.0, "text": text})
    return segs


def _sentences(segments, max_gap=0.8, max_len=12.0):
    """Merge caption events into sentence-like units (split on punctuation, pauses or ~12 s)."""
    units, cur = [], None
    for seg in segments:
        if cur and (seg["start"] - cur["end"] > max_gap or cur["end"] - cur["start"] > max_len
                    or cur["text"][-1:] in ".?!"):
            units.append(cur)
            cur = None
        if cur is None:
            cur = dict(seg)
        else:
            cur["end"] = max(cur["end"], seg["end"])
            cur["text"] = f"{cur['text']} {seg['text']}"
    if cur:
        units.append(cur)
    return units


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------
def _heuristic(text, duration, start):
    """Cheap 'is this clip-worthy?' score for a piece of transcript text."""
    t = (text or "").lower()
    score = 0.0
    for word, weight in HOOK_WORDS.items():
        if word in t:
            score += weight
    score += 1.5 * t.count("?") + 1.0 * t.count("!")
    score += 0.5 * len(re.findall(r"\b\d[\d,.]*\b", t))           # numbers / money / stats
    score += 0.5 * len(re.findall(r"\b(you|your)\b", t))             # talks to the viewer
    if any(s in t for s in SPONSOR_WORDS):
        score -= 8                                                    # ad reads make bad clips
    if duration and duration > 0:
        pos = start / duration
        if pos < 0.04 or pos > 0.95:                                  # intros / outros
            score -= 3
    return score


def _heat_at(heatmap, start, end):
    """Average 'most replayed' value (0..1) over [start, end]; 0 when there is no heatmap."""
    if not heatmap:
        return 0.0
    total = weight = 0.0
    for h in heatmap:
        a, b = float(h.get("start_time", 0)), float(h.get("end_time", 0))
        overlap = min(b, end) - max(a, start)
        if overlap > 0:
            total += float(h.get("value", 0)) * overlap
            weight += overlap
    return total / weight if weight else 0.0


def _snap_window(units, start_idx, clip_seconds, min_len, max_len):
    """Window starting at sentence `start_idx`, ending on a sentence end near clip_seconds."""
    start = units[start_idx]["start"]
    end, texts = start, []
    for u in units[start_idx:]:
        if u["end"] - start > max_len:
            break
        end = u["end"]
        texts.append(u["text"])
        if end - start >= clip_seconds:
            break
    if end - start < min_len:
        end = start + min_len
    return start, end, " ".join(texts)


def _overlaps(a, b, gap=3.0):
    return a["start"] < b["end"] + gap and b["start"] < a["end"] + gap


def _select(cands, n):
    picks = []
    for c in sorted(cands, key=lambda c: c["score"], reverse=True):
        if all(not _overlaps(c, p) for p in picks):
            picks.append(c)
        if len(picks) >= n:
            break
    return sorted(picks, key=lambda c: c["start"])


# --------------------------------------------------------------------------
# AI ranking
# --------------------------------------------------------------------------
def _ask_groq(prompt):
    from caption_generator import _ask_groq as ask
    return ask(prompt)


def _clamp(start, end, min_len, max_len, duration=None):
    start = max(0.0, float(start))
    end = float(end)
    if end - start > max_len:
        end = start + max_len
    if end - start < min_len:
        end = start + min_len
    if duration and end > duration:
        end = float(duration)
        start = max(0.0, end - max(min_len, min(max_len, end - start)))
    return start, end


def _ai_rank(candidates, n, title, min_len=20, max_len=45, duration=None, kind="YouTube Shorts", guidance=""):
    """Ask the LLM to choose the n best self-contained moments from numbered candidates."""
    lines = "\n".join(f"{i}. [{c['start']:.0f}s] {c['text'][:400]}" for i, c in enumerate(candidates, 1))
    prompt = f"""You pick moments from a video to cut into {kind}.
VIDEO TITLE: {title}
Each candidate below starts at the given second. Choose the {n} BEST moments: self-contained
(understandable without context), with a strong first sentence, emotion, surprise, humour,
a story payoff or a useful insight. Avoid ads, intros, outros and "subscribe" talk.
Each clip must be {min_len}-{max_len} seconds long. hook_text = max 6 words shown on screen
in the first 2 seconds; it must be TRUE to the clip (no invented claims).
end_prompt = a short question (max 5 words) shown at the end to get comments, e.g. "Who was wrong here?".
{guidance}

CANDIDATES:
{lines}

Reply with ONLY JSON:
{{"picks": [{{"id": 1, "start": 0, "end": 30, "hook_text": "...", "end_prompt": "...", "score": 1-10, "reason": "..."}}]}}"""
    raw = _ask_groq(prompt)
    text = re.sub(r"```(?:json)?", "", raw or "").strip()
    m = re.search(r"\{.*\}", text, re.S)
    data = json.loads(m.group(0)) if m else {}
    out = []
    for p in data.get("picks", [])[: n * 2]:
        try:
            idx = int(p.get("id", 0)) - 1
            base = candidates[idx] if 0 <= idx < len(candidates) else None
            start = float(p.get("start", base["start"] if base else 0))
            end = float(p.get("end", start + min_len))
            if base and abs(start - base["start"]) > 60:      # model drifted: trust the candidate
                start, end = base["start"], base.get("end", base["start"] + min_len)
            start, end = _clamp(start, end, min_len, max_len, duration)
            out.append({"start": start, "end": end,
                        "score": float(p.get("score", 5)) + (base or {}).get("score", 0) * 0.1,
                        "reason": str(p.get("reason", "AI pick"))[:200],
                        "hook_text": str(p.get("hook_text", "")).strip()[:60],
                        "end_prompt": str(p.get("end_prompt", "")).strip()[:40]})
        except (TypeError, ValueError, KeyError):
            continue
    return out


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------
def pick_viral_moments(info, subtitle_anchor, video_duration, num_clips, clip_seconds,
                       min_len=20, max_len=45, kind="YouTube Shorts", guidance=""):
    duration = float(video_duration or 0)
    clip_seconds = max(min_len, min(max_len, clip_seconds))
    heatmap = (info or {}).get("heatmaps") or []
    title = (info or {}).get("title", "")
    units = _sentences(load_segments(subtitle_anchor))

    cands = []
    if units:
        for i in range(len(units)):
            start, end, text = _snap_window(units, i, clip_seconds, min_len, max_len)
            if duration and end > duration:
                continue
            heat = _heat_at(heatmap, start, end)
            score = _heuristic(text, duration, start) + 10 * heat
            cands.append({"start": start, "end": end, "text": text, "score": score, "heat": heat})
    elif heatmap:                                   # no transcript: follow the replay peaks
        for h in heatmap:
            mid = (float(h["start_time"]) + float(h["end_time"])) / 2
            start = max(0.0, mid - clip_seconds / 3)
            start, end = _clamp(start, start + clip_seconds, min_len, max_len, duration)
            cands.append({"start": start, "end": end, "text": "", "score": 10 * float(h.get("value", 0)),
                          "heat": float(h.get("value", 0))})
    if not cands:
        say("[PICKER] No transcript or replay data - caller will fall back")
        return []

    # keep a diverse shortlist for the AI (best non-overlapping first)
    shortlist = sorted(_select(cands, min(25, len(cands))), key=lambda c: c["score"], reverse=True)

    picks = []
    if units:
        if "short" in kind.lower():                   # what did best on this channel so far, once there is enough to go by
            import analytics
            guidance = f"{guidance}\n{analytics.guidance()}".strip()
        try:
            picks = _ai_rank(shortlist, num_clips, title, min_len, max_len, duration, kind, guidance)
            say(f"[PICKER] AI ranked {len(picks)} moments")
        except Exception as e:
            say(f"[PICKER] AI ranking unavailable ({type(e).__name__}: {str(e)[:80]}) - using scores")
    if len(picks) < num_clips:
        for c in shortlist:
            reason = ("Most replayed part of the video" if c["heat"] > 0.5
                      else "Strong hook words in transcript" if c["text"] else "Replay peak")
            picks.append({"start": c["start"], "end": c["end"], "score": round(c["score"], 1),
                          "reason": reason, "hook_text": ""})
    chosen = _select(picks, num_clips)
    for c in chosen:
        c["score"] = round(float(c["score"]), 1)
    return chosen
