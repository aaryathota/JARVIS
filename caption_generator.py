"""
Caption Generator
Builds a title, description and tags for each Short, based on what the clip
is actually about (source video title/description + the spoken words in the
clip's time window when subtitles are available).
"""

from job_status import say
import glob
import json
import os
import re
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
MAX_TITLE = 60
CORE_HASHTAGS = ["shorts", "youtubeshorts", "viral", "trending"]
CATEGORY_BY_NICHE = {
    "gaming": "20",
    "entertainment": "24",
    "music": "10",
    "science": "28",
    "technology": "28",
}


# --------------------------------------------------------------------------
# Transcript for the clip window
# --------------------------------------------------------------------------
def find_subtitle_file(video_file):
    """yt-dlp saves subs next to the video as <name>.<lang>.json3"""
    base = os.path.splitext(video_file)[0]
    matches = glob.glob(glob.escape(base) + ".en*.json3")
    return matches[0] if matches else None


def get_clip_transcript(video_file, start, end, max_chars=1500):
    """Return the words spoken between start and end (seconds), or ''."""
    path = find_subtitle_file(video_file)
    if not path:
        return ""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        parts = []
        for ev in data.get("events", []):
            t0 = ev.get("tStartMs", 0) / 1000.0
            t1 = t0 + ev.get("dDurationMs", 0) / 1000.0
            if t1 < start or t0 > end:
                continue
            text = "".join(s.get("utf8", "") for s in ev.get("segs", []) or [])
            text = text.replace("\n", " ").strip()
            if text:
                parts.append(text)
        return re.sub(r"\s+", " ", " ".join(parts)).strip()[:max_chars]
    except Exception as e:
        say(f"[CAPTIONS] Could not read subtitles: {e}")
        return ""


# --------------------------------------------------------------------------
# Groq call
# --------------------------------------------------------------------------
def _groq_key():
    key = os.getenv("GROQ_API_KEY")
    if key:
        return key
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "credentials.json"), "r", encoding="utf-8-sig") as f:
            return json.load(f).get("groq_api_key", "")
    except Exception:
        return ""


def _ask_groq(prompt):
    import ai
    if ai.chosen == "claude" and (answer := ai.ask_ai(prompt, 2000)):
        return answer
    from groq import Groq

    client = Groq(api_key=_groq_key())
    kwargs = dict(
        model=GROQ_MODEL,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=2000,
    )
    try:
        resp = client.chat.completions.create(
            extra_body={"reasoning_effort": "low"}, **kwargs
        )
    except TypeError:
        resp = client.chat.completions.create(**kwargs)
    return resp.choices[0].message.content or ""


def _parse_json(text):
    text = re.sub(r"```(?:json)?", "", text).strip()
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else {}


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------
_PROFANITY = ["fuck", "shit", "bitch", "cunt", "dick", "pussy", "nigg", "fag", "retard", "whore", "slut",
              "asshole", "bastard", "motherf"]


def clean_profanity(text):
    """Mask swear words (plan rule: no profanity in titles or the first frame)."""
    import re as _re
    def mask(m):
        w = m.group(0)
        return w[0] + "*" * (len(w) - 1)
    pattern = r"\b\w*(?:" + "|".join(_PROFANITY) + r")\w*\b"
    return _re.sub(pattern, mask, str(text or ""), flags=_re.I).strip()


def _clean_tag(t):
    return re.sub(r"[^a-z0-9]", "", str(t).lower().lstrip("#"))


def _fallback(source_title, clip_number):
    words = [_clean_tag(w) for w in re.findall(r"[A-Za-z0-9]+", source_title)]
    words = [w for w in words if len(w) > 3][:4]
    return {
        "title": f"{source_title[:70].strip()} (Part {clip_number})",
        "titles": [f"{source_title[:55].strip()} (Part {clip_number})"],
        "hook": "Watch this moment from the video!",
        "hashtags": words,
        "pinned_comment": "What did you think about this moment?",
    }


def _pick_title(titles, source_title, max_len=None):
    """Prefer short, specific titles without inventing claims."""
    max_len = max_len or MAX_TITLE
    candidates = []
    for title in titles:
        clean = re.sub(r"[#\r\n]", "", str(title)).strip()
        if clean:
            candidates.append(clean[:max_len])
    if not candidates:
        return source_title[:max_len].strip()
    return max(candidates, key=lambda value: (
        len(value) <= max_len - 5,
        len(value.split()) >= 4,
        len(value),
    ))


def generate_caption(source_title, source_description, channel, source_url,
                     transcript, clip_number, moment_note="", niche="entertainment",
                     video_format="short", style=None):
    """
    Returns dict: title, description, tags  (ready for uploader.upload_video)
    video_format: "short" (#Shorts title + tags) or "video" (proper video, no Shorts tags)
    """
    is_short = video_format != "video"
    kind = "YouTube Shorts clips" if is_short else "YouTube videos (horizontal highlight videos)"
    noun = "Shorts" if is_short else "video"
    title_limit = 60 if is_short else 90
    generic_rule = ("Do not use generic tags such as shorts, viral or trending; those are added automatically."
                    if is_short else "Do not use generic tags such as shorts, viral or trending.")
    prompt = f"""You write titles and descriptions for {kind}.

SOURCE VIDEO TITLE: {source_title}
SOURCE CHANNEL: {channel}
SOURCE DESCRIPTION (may be long): {(source_description or '')[:600]}
WORDS SPOKEN IN THIS CLIP: {transcript or '(not available)'}
CLIP NUMBER: {clip_number}
WHY THIS MOMENT WAS PICKED: {moment_note or '(not available)'}

Write a scroll-stopping {noun} title and caption for THIS clip.
Rules:
- The title must accurately reflect what is in the clip. Do not invent events,
  quotes or claims. Curiosity and emotion are good; lying is not.
- Title candidates: write exactly 5 options, each under {title_limit} characters, specific
    to the clip, 1 emoji at most, and no hashtags. Use proven patterns: open a curiosity
    loop ("He didn't expect THIS..."), name the creator when they are famous, put the
    most surprising detail first, use a number or a strong verb. Never invent
    events, quotes, people or claims.
- best_index: the 0-based index of the title most likely to get clicked.
- hook: 1-2 punchy sentences for the description that tease the clip.
- hashtags: exactly 3 specific lowercase hashtags (no # symbol, no spaces): the creator
    (e.g. "mrbeast"), the topic, and the niche or game. {generic_rule}
- pinned_comment: one natural question that invites replies without bait.
{(style or {}).get("title_guidance", "")}

Reply with ONLY valid JSON, no other text:
{{"titles": ["...", "...", "...", "...", "..."], "best_index": 0,
"hook": "...", "hashtags": ["...", "...", "..."], "pinned_comment": "..."}}"""

    try:
        data = _parse_json(_ask_groq(prompt))
        if not (data.get("titles") or data.get("title")):
            raise ValueError("model returned no title")
    except Exception as e:
        say(f"[CAPTIONS] AI caption failed ({type(e).__name__}: {e}), using fallback")
        data = _fallback(source_title, clip_number)

    titles = data.get("titles") or ([data["title"]] if data.get("title") else [])

    max_title = MAX_TITLE if is_short else 100
    # Specific tags FIRST: YouTube shows the first 3 description hashtags above the title,
    # so they should be the creator/topic, not generic #viral.
    specific = []
    for t in list(data.get("hashtags", [])) + [channel]:
        t = _clean_tag(t)
        if t and t not in specific and t not in CORE_HASHTAGS and len(specific) < 4:
            specific.append(t)
    tags = specific + (list(CORE_HASHTAGS) if is_short else [])

    # The model's own best pick when valid; "#Shorts" is not needed in the title
    # (vertical clips under 3 minutes are Shorts automatically) and wastes title space.
    try:
        best = int(data.get("best_index", -1))
    except (TypeError, ValueError):
        best = -1
    picks = [titles[best]] if 0 <= best < len(titles) else titles
    title = _pick_title(picks, source_title, max_title)[:max_title]

    shown = specific[:3] + (["shorts"] if is_short else [])
    if style and style.get("hashtags"):                 # plan: max 3 fixed, relevant hashtags
        shown = [_clean_tag(t) for t in style["hashtags"]][:3]
        tags = list(dict.fromkeys(shown + specific + tags))
        title = clean_profanity(title)
    hashtag_line = " ".join("#" + t for t in shown)
    credit = f'Clip from "{source_title}" by {channel}\nOriginal video: {source_url}'
    description = f"{data.get('hook', '').strip()}\n\n{credit}\n\n{hashtag_line}".strip()

    return {
        "title": title,
        "title_candidates": titles[:5],
        "description": description,
        "tags": tags[:15],
        "pinned_comment": str(data.get("pinned_comment", "What did you think?"))[:500],
        "category_id": CATEGORY_BY_NICHE.get(str(niche).lower(), "24"),
    }