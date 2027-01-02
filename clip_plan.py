"""
30-day clipping plan engine (settings in plan.json).

Runs ONLY when you ask: say "Jarvis, start today's YouTube workflow" / "run today's plan", or run
`python daily.py --plan`. Nothing is scheduled. Saying it twice in a day is safe - only ONE Short is
ever made per day:
  * Lane: JasonTheWeen Live + JasonTheWeen News only. Lead alternates by day: Jason, then Emily.
  * Clip: 18-35 s, hook in the first 1-2 s (starts mid-reaction), <=5-word hook card, burned-in
    captions, comment prompt on screen at the end, no profanity in title / hook / first frame.
  * Title: curiosity-gap formulas, no hashtags in the title; description has #jasontheween #emily #shorts.
  * Publishes at 7:30 PM (scheduled). If the run is too late for 7:30 it publishes right away.
  * Double-down: a plan Short over 1,000 views gets a follow-up from the same streamer the next day.
  * Saturday: if a weekday Short passed 500 views, a NEW moment from that same stream (no duplicates).
  * Kill rule: if a lead's last 3 Shorts (48 h+ old) all stayed under 30 views, the other lead takes over.
  * Sunday: writes reports/plan_week_<date>.md (views, likes, comments, Shorts-feed %, % viewed).
  * Day 31: writes reports/plan_day31_review.md with the stay-or-change decision; the plan then stops.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta

import db
from paths import HERE

PLAN_FILE = os.path.join(HERE, "plan.json")
REPORTS = os.path.join(HERE, "reports")

SCHEMA = """
CREATE TABLE IF NOT EXISTS plan_posts (
    day_date TEXT PRIMARY KEY,
    day INTEGER NOT NULL,
    lead TEXT NOT NULL,
    kind TEXT NOT NULL,
    follow_of TEXT NOT NULL DEFAULT '',
    source_video_id TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    video_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    publish_at TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plan_reports (
    name TEXT PRIMARY KEY,
    path TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

TITLE_GUIDANCE = """PLAN RULES FOR TITLES (follow strictly):
- Curiosity gap with a specific number or detail, like the channel's best title
  "Emily spent $600K on ONE jacket". Use one of these formulas when it fits the clip:
  "[Name] spent $[X] on ONE [item]", "[Name] caught [Name] doing THIS...",
  "[Name]'s reaction when [specific thing]", "Nobody expected [Name] to say this",
  "[Name] vs [Name]: it got awkward fast".
- Name Jason / Emily / the other streamer. No hashtags in the title. No swear words."""


def load_plan() -> dict:
    with open(PLAN_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def _init():
    db.init_db()
    with db.connect() as connection:
        connection.executescript(SCHEMA)


def day_number(plan: dict | None = None, today: date | None = None) -> int:
    plan = plan or load_plan()
    return ((today or date.today()) - date.fromisoformat(plan["start"])).days + 1


def active(today: date | None = None) -> bool:
    try:
        plan = load_plan()
    except (OSError, ValueError):
        return False
    return 1 <= day_number(plan, today) <= int(plan["days"])


def _posts() -> list:
    _init()
    with db.connect() as connection:
        return connection.execute("SELECT * FROM plan_posts ORDER BY day_date").fetchall()


def posted_on(day: date) -> bool:
    return any(p["day_date"] == day.isoformat() for p in _posts())


def today_line(today: date | None = None) -> str:
    """Today's plan Short in one sentence"""
    plan, today = load_plan(), today or date.today()
    day = day_number(plan, today)
    if not active(today):
        return "Nothing is being made or uploaded right now."
    _init()
    with db.connect() as connection:
        row = connection.execute("SELECT title, publish_at FROM plan_posts WHERE day_date = ?", (today.isoformat(),)).fetchone()
    if not row:
        return f"Nothing is being made right now. The Short for day {day} isn't done yet. Say run today's plan and I'll make it."
    when = datetime.fromisoformat(row["publish_at"].replace("Z", "+00:00")) if row["publish_at"] else None
    return f"The Short for day {day} is uploaded: {row['title']}. " + (
        f"It goes public at {when.astimezone().strftime('%I:%M %p').lstrip('0')}." if when and when > datetime.now().astimezone() else "It's public.")


def _report_done(name: str) -> bool:
    _init()
    with db.connect() as connection:
        return connection.execute("SELECT 1 FROM plan_reports WHERE name = ?", (name,)).fetchone() is not None


# --------------------------------------------------------------------------
# Stats
# --------------------------------------------------------------------------
def refresh_stats(youtube) -> dict:
    """{video_id: {views, likes, comments}} for every plan Short (1 quota unit per 50 videos)."""
    ids = [p["video_id"] for p in _posts() if p["video_id"]]
    stats = {}
    for i in range(0, len(ids), 50):
        response = youtube.videos().list(part="statistics", id=",".join(ids[i:i + 50])).execute()
        for item in response.get("items", []):
            s = item.get("statistics", {})
            stats[item["id"]] = {"views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                                 "comments": int(s.get("commentCount", 0))}
    now = datetime.now().astimezone().isoformat()
    for video_id, s in stats.items():
        try:
            with db.connect() as connection:
                connection.execute(
                    "INSERT INTO metrics (video_id, captured_at, views, likes, window) VALUES (?, ?, ?, ?, 'plan')",
                    (video_id, now, s["views"], s["likes"]))
        except Exception:
            pass                                    # metrics history is nice-to-have
    return stats


def channel_line() -> str:
    """How the plan's Shorts are doing, in a sentence or two, with today's numbers from YouTube"""
    from youtube_uploader import YouTubeUploader
    posts = [p for p in _posts() if p["video_id"]]
    if not posts:
        return "No Shorts from the plan are uploaded yet."
    uploader = YouTubeUploader(interactive=False)          # never opens a sign-in page by itself
    stats = refresh_stats(uploader.youtube) if uploader.youtube else {}
    if not stats:
        return "I couldn't get the numbers from YouTube just now."
    shown = [p for p in posts if p["video_id"] in stats]
    best = max(shown, key=lambda p: _views(stats, p))
    views, likes = sum(s["views"] for s in stats.values()), sum(s["likes"] for s in stats.values())
    return (f"Your {len(shown)} plan Short{'s have' if len(shown) != 1 else ' has'} {views} views and {likes} likes in total."
            + (f" The best one is {best['title']}, with {_views(stats, best)} views." if len(shown) > 1 and _views(stats, best) else ""))


def _views(stats, post) -> int:
    return stats.get(post["video_id"], {}).get("views", 0)


def _age_hours(post) -> float:
    try:
        when = datetime.fromisoformat(post["publish_at"] or post["created_at"])
        if when.tzinfo is None:
            when = when.astimezone()
        return (datetime.now().astimezone() - when).total_seconds() / 3600
    except (TypeError, ValueError):
        return 0.0


# --------------------------------------------------------------------------
# Today's decision
# --------------------------------------------------------------------------
def choose_today(plan: dict, today: date, stats: dict) -> dict:
    posts = _posts()
    leads = plan["leads"]
    lead = leads[(day_number(plan, today) - 1) % len(leads)]
    other = [l for l in leads if l != lead][0]
    reason = f"day {day_number(plan, today)}: {lead} leads (alternating)"

    def weak(name):
        old = [p for p in posts if p["lead"] == name and _age_hours(p) >= 48][-3:]
        return len(old) == 3 and all(_views(stats, p) < plan["kill_views"] for p in old)

    if weak(lead) and not weak(other):
        reason = f"{lead}'s last 3 Shorts stayed under {plan['kill_views']} views - {other} leads instead"
        lead = other

    followed = {p["follow_of"] for p in posts if p["kind"] == "followup"}
    for p in reversed(posts):
        if _views(stats, p) > plan["follow_up_views"] and p["video_id"] not in followed:
            return {"lead": p["lead"], "kind": "followup", "follow_of": p["video_id"], "source": None,
                    "reason": f"double down: '{p['title']}' passed {plan['follow_up_views']} views"}

    if today.weekday() == 5:                                  # Saturday
        monday = today - timedelta(days=5)
        week = [p for p in posts if monday.isoformat() <= p["day_date"] < today.isoformat()
                and p["source_url"] and _views(stats, p) > plan["saturday_recut_views"]]
        if week:
            best = max(week, key=lambda p: _views(stats, p))
            return {"lead": best["lead"], "kind": "recut", "follow_of": best["video_id"],
                    "source": (best["source_video_id"], best["source_url"]),
                    "reason": f"Saturday best-of-week: new moment from the stream behind '{best['title']}'"}
    return {"lead": lead, "kind": "fresh", "follow_of": "", "source": None, "reason": reason}


def publish_at(plan: dict, now: datetime | None = None) -> str | None:
    """Today's 7:30 PM if there's still 30 min to render/upload; otherwise None = publish right away."""
    now = (now or datetime.now()).astimezone()
    hh, mm = (int(x) for x in plan["publish_time"].split(":"))
    slot = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return slot.isoformat() if slot - now >= timedelta(minutes=30) else None


def style(plan: dict, lead: str) -> dict:
    other = [l for l in plan["leads"] if l != lead][0]
    picker = f"""PLAN RULES FOR THE MOMENT (follow strictly):
- Today {lead} leads: strongly prefer a moment where {lead} is the one talking, reacting or being
  talked about. {other}-led moments only if nothing with {lead} is good.
- The clip must START at the hook: mid-reaction or mid-sentence, never with setup or context.
- END right after the payoff (the laugh / shock / punchline). {plan['min_seconds']}-{plan['max_seconds']} seconds total.
- hook_text: 3-5 words, curiosity, no swear words."""
    return {
        "min_seconds": plan["min_seconds"], "max_seconds": plan["max_seconds"],
        "clip_seconds": plan["clip_seconds"], "hook_max_words": plan["hook_max_words"],
        "end_prompt": plan["end_prompt"], "hashtags": plan["hashtags"],
        "picker_guidance": picker, "title_guidance": TITLE_GUIDANCE,
    }


def _lane_sources(plan: dict, max_days: int = 7) -> list[tuple[str, str]]:
    """Recent lane videos we already know about (newest first) - for a new moment when no
    fresh video came out in the last 48 h."""
    _init()
    names = list(plan["lane_channels"].values())
    since = (datetime.now().astimezone() - timedelta(days=max_days)).isoformat()
    with db.connect() as connection:
        rows = connection.execute(
            f"SELECT video_id, url FROM sources WHERE channel_name IN ({','.join('?' * len(names))}) "
            "AND COALESCE(published_at, '') >= ? ORDER BY published_at DESC",
            (*names, since)).fetchall()
    return [(r["video_id"], r["url"]) for r in rows]


def _pick_source(plan: dict, choice: dict):
    if choice["source"]:
        return choice["source"]
    from discovery import discover_candidates
    candidates = discover_candidates(limit=10, only_channel_ids=set(plan["lane_channels"]))
    if candidates:
        lead = choice["lead"].lower()
        with_lead = [c for c in candidates if lead in c.title.lower()]
        best = (with_lead or candidates)[0]
        return best.video_id, best.url
    recent = _lane_sources(plan)
    if recent:
        print("[PLAN] No new lane video in 48 h - taking a new moment from the newest known stream")
        return recent[0]
    return None


# --------------------------------------------------------------------------
# Reports
# --------------------------------------------------------------------------
def _analytics(credentials, start: date, end: date, video_ids: list[str]) -> dict:
    """Shorts-feed share and per-video % viewed / engaged views. Needs the yt-analytics scope
    (sign in again once) and the YouTube Analytics API enabled in Google Cloud."""
    from googleapiclient.discovery import build
    api = build("youtubeAnalytics", "v2", credentials=credentials, cache_discovery=False)
    out = {}
    traffic = api.reports().query(ids="channel==MINE", startDate=start.isoformat(), endDate=end.isoformat(),
                                  metrics="views", dimensions="insightTrafficSourceType").execute()
    rows = traffic.get("rows", [])
    total = sum(r[1] for r in rows) or 0
    shorts = sum(r[1] for r in rows if r[0] == "SHORTS")
    out["feed_share"] = (shorts / total * 100) if total else 0.0
    out["traffic"] = {r[0]: r[1] for r in rows}
    if video_ids:
        per = api.reports().query(ids="channel==MINE", startDate=start.isoformat(), endDate=end.isoformat(),
                                  metrics="views,engagedViews,averageViewPercentage,subscribersGained",
                                  dimensions="video", filters="video==" + ",".join(video_ids)).execute()
        out["videos"] = {r[0]: {"engaged": r[2], "pct": r[3], "subs": r[4]} for r in per.get("rows", [])}
    return out


def _report(plan: dict, stats: dict, uploader, start: date, end: date, title: str) -> tuple[str, dict]:
    posts = [p for p in _posts() if start.isoformat() <= p["day_date"] <= end.isoformat()]
    analytics, note = {}, ""
    try:
        from youtube_uploader import ANALYTICS_SCOPE
        if ANALYTICS_SCOPE in set(uploader.credentials.scopes or []):
            analytics = _analytics(uploader.credentials, start, end, [p["video_id"] for p in posts if p["video_id"]])
        else:
            note = ("Shorts-feed %, engaged views and % viewed need one more permission: delete token.json, "
                    "run `python youtube_uploader.py`, and enable 'YouTube Analytics API' in Google Cloud.")
    except Exception as error:
        note = f"Analytics unavailable: {error}"
    lines = [f"# {title}", "", f"{start:%d %b} - {end:%d %b %Y} · {len(posts)} plan Shorts", ""]
    if analytics:
        goal = "on track" if analytics["feed_share"] > 50 else "below the 50% goal"
        lines += [f"**Shorts feed share of views: {analytics['feed_share']:.0f}%** ({goal})", ""]
    elif note:
        lines += [f"> {note}", ""]
    lines += ["| Day | Lead | Kind | Title | Views | Engaged | % viewed | Likes | Comments | Likes+comments /1k |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for p in posts:
        s = stats.get(p["video_id"], {})
        v = analytics.get("videos", {}).get(p["video_id"], {})
        views = s.get("views", 0)
        per_k = (s.get("likes", 0) + s.get("comments", 0)) / views * 1000 if views else 0
        pct = f"{v['pct']:.0f}%" if v else "-"
        engaged = v.get("engaged", "-")
        lines.append(f"| {p['day']} | {p['lead']} | {p['kind']} | [{p['title'][:50]}](https://youtube.com/shorts/{p['video_id']}) "
                     f"| {views} | {engaged} | {pct} | {s.get('likes', 0)} | {s.get('comments', 0)} | {per_k:.0f} |")
    weak = [p for p in posts if _views(stats, p) < plan["kill_views"] and _age_hours(p) >= 48]
    strong = [p for p in posts if _views(stats, p) > plan["follow_up_views"]]
    lines += ["", "## Keep / kill",
              f"- Over {plan['follow_up_views']} views (follow-up clip made next day): "
              + (", ".join(p["title"] for p in strong) or "none"),
              f"- Under {plan['kill_views']} views after 48 h: {len(weak)} of {len(posts)}"]
    return "\n".join(lines) + "\n", analytics


def _save_report(name: str, text: str) -> str:
    os.makedirs(REPORTS, exist_ok=True)
    path = os.path.join(REPORTS, f"{name}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    with db.connect() as connection:
        connection.execute("INSERT OR REPLACE INTO plan_reports (name, path, created_at) VALUES (?, ?, ?)",
                           (name, path, datetime.now().astimezone().isoformat()))
    print(f"[PLAN] Report written: {path}")
    return path


def weekly_report(plan, stats, uploader, today: date) -> str | None:
    name = f"plan_week_{today.isoformat()}"
    if _report_done(name):
        return None
    text, _ = _report(plan, stats, uploader, today - timedelta(days=6), today, f"Week report - {plan['name']}")
    return _save_report(name, text)


def day31_review(plan, stats, uploader) -> str | None:
    if _report_done("plan_day31_review"):
        return None
    start = date.fromisoformat(plan["start"])
    end = start + timedelta(days=int(plan["days"]) - 1)
    text, analytics = _report(plan, stats, uploader, start, end, f"Day 31 review - {plan['name']}")
    best = max(stats.values(), key=lambda s: s["views"], default={"views": 0})
    feed = analytics.get("feed_share")
    feed_text = f", Shorts feed {feed:.0f}% of views" if feed is not None else ""
    if best["views"] > plan["day31_stay_views"] and (feed is None or feed > 0):
        decision = (f"**STAY IN LANE and add a 2nd daily Short** - a clip passed "
                    f"{plan['day31_stay_views']:,} views{feed_text}.")
    else:
        decision = (f"**CHANGE STREAMER LANE or add a stronger commentary format** - no clip passed "
                    f"{plan['day31_stay_views']:,} views (best: {best['views']:,}){feed_text}. "
                    "Do not just upload more of the same.")
    text += f"\n## Decision\n{decision}\n\nThe plan has ended; JARVIS no longer posts automatically.\n"
    return _save_report("plan_day31_review", text)


# --------------------------------------------------------------------------
# Main entry
# --------------------------------------------------------------------------
def run_plan_day(dry_run: bool = False, today: date | None = None) -> list:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(HERE, ".env"))
    plan = load_plan()
    today = today or date.today()
    day = day_number(plan, today)
    if day < 1:
        print(f"[PLAN] The plan starts on {plan['start']} - nothing to do yet")
        return []

    from youtube_uploader import YouTubeUploader
    uploader = YouTubeUploader(interactive=False)
    if not uploader.youtube and not dry_run:
        print("[PLAN] Not signed in to YouTube (run: python youtube_uploader.py) - skipping today")
        return []
    stats = {}
    if uploader.youtube and not dry_run:
        try:      # nothing runs in the background: post comments on Shorts that went public since last time
            from comment_poster import post_due_comments
            post_due_comments(uploader)
        except Exception as error:
            print(f"[PLAN] Comment check skipped: {error}")
    if uploader.youtube:
        try:
            stats = refresh_stats(uploader.youtube)
        except Exception as error:
            print(f"[PLAN] Could not read stats: {error}")

    if day > int(plan["days"]):
        if uploader.youtube:
            day31_review(plan, stats, uploader)
        print("[PLAN] The 30-day plan is over - see reports/plan_day31_review.md")
        return []
    if today.weekday() == 6 and uploader.youtube:          # Sunday analytics check
        weekly_report(plan, stats, uploader, today)
    if posted_on(today) and not dry_run:
        print(f"[PLAN] Day {day}: today's Short is already done")
        return []

    choice = choose_today(plan, today, stats)
    print(f"[PLAN] Day {day}/{plan['days']} - {choice['reason']}")
    source = _pick_source(plan, choice)
    if not source:
        print("[PLAN] No JasonTheWeen video available - nothing posted today")
        return []
    when = publish_at(plan)
    print(f"[PLAN] Source {source[1]} -> " + (f"publishes {when}" if when else "publishes right away (late run)"))

    from clip_automation import create_and_upload_clips_from_video
    results = create_and_upload_clips_from_video(
        source[1], num_clips=1, clip_duration=plan["clip_seconds"], video_format="short",
        privacy_status="public", wait_between_uploads=0, upload=not dry_run,
        publish_times=[when] if when else None, niche="entertainment", unattended=True,
        style=style(plan, choice["lead"]))

    if results and not dry_run:
        video_id = results[0]
        with db.connect() as connection:
            row = connection.execute("SELECT title FROM uploads WHERE video_id = ?", (video_id,)).fetchone()
            connection.execute(
                """INSERT OR REPLACE INTO plan_posts (day_date, day, lead, kind, follow_of, source_video_id,
                   source_url, video_id, title, publish_at, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (today.isoformat(), day, choice["lead"], choice["kind"], choice["follow_of"], source[0],
                 source[1], video_id, row["title"] if row else "", when, datetime.now().astimezone().isoformat()))
        print(f"[PLAN] Day {day} done: https://youtube.com/shorts/{video_id}")
    return results


if __name__ == "__main__":
    plan = load_plan()
    print(f"[PLAN] {plan['name']}: day {day_number(plan)} of {plan['days']} "
          f"({'active' if active() else 'not active'}); {len(_posts())} Shorts posted")
