from datetime import date, datetime, timedelta

import clip_plan
import db

PLAN = {"name": "t", "start": "2026-12-23", "days": 30, "publish_time": "19:30", "leads": ["Jason", "Emily"],
        "lane_channels": {"C1": "JasonTheWeen Live"}, "min_seconds": 18, "max_seconds": 35, "clip_seconds": 28,
        "hook_max_words": 5, "hashtags": ["jasontheween", "emily", "shorts"], "end_prompt": "Who was wrong here?",
        "saturday_recut_views": 500, "follow_up_views": 1000, "kill_views": 30, "day31_stay_views": 5000}


def _post(day_date, lead, video_id, kind="fresh", follow_of="", hours_ago=100):
    when = (datetime.now().astimezone() - timedelta(hours=hours_ago)).isoformat()
    with db.connect() as c:
        c.execute("INSERT INTO plan_posts (day_date, day, lead, kind, follow_of, source_video_id, source_url, "
                  "video_id, title, publish_at, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (day_date, 1, lead, kind, follow_of, "src_" + video_id, "https://youtu.be/src_" + video_id,
                   video_id, "T " + video_id, when, when))


def _fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    clip_plan._init()


def test_days_and_alternating_lead(tmp_path, monkeypatch):
    _fresh_db(tmp_path, monkeypatch)
    assert clip_plan.day_number(PLAN, date(2026, 12, 23)) == 1
    assert clip_plan.day_number(PLAN, date(2027, 1, 21)) == 30
    assert clip_plan.choose_today(PLAN, date(2026, 12, 23), {})["lead"] == "Jason"     # Wed, day 1
    assert clip_plan.choose_today(PLAN, date(2026, 12, 24), {})["lead"] == "Emily"     # day 2


def test_publish_time_or_right_away():
    tz = datetime.now().astimezone().tzinfo
    assert clip_plan.publish_at(PLAN, datetime(2026, 12, 23, 17, 0, tzinfo=tz)).startswith("2026-12-23T19:30")
    assert clip_plan.publish_at(PLAN, datetime(2026, 12, 23, 19, 10, tzinfo=tz)) is None   # too late: post now


def test_double_down_then_only_once(tmp_path, monkeypatch):
    _fresh_db(tmp_path, monkeypatch)
    _post("2026-12-23", "Emily", "hit")
    choice = clip_plan.choose_today(PLAN, date(2026, 12, 24), {"hit": {"views": 1500}})
    assert choice["kind"] == "followup" and choice["lead"] == "Emily"
    _post("2026-12-24", "Emily", "f1", kind="followup", follow_of="hit")
    assert clip_plan.choose_today(PLAN, date(2026, 12, 25), {"hit": {"views": 1500}})["kind"] == "fresh"


def test_saturday_recut_uses_same_stream_and_kill_rule_switches_lead(tmp_path, monkeypatch):
    _fresh_db(tmp_path, monkeypatch)
    _post("2026-12-28", "Jason", "mon")                      # Monday
    sat = clip_plan.choose_today(PLAN, date(2027, 1, 2), {"mon": {"views": 600}})
    assert sat["kind"] == "recut" and sat["source"][0] == "src_mon"
    assert clip_plan.choose_today(PLAN, date(2027, 1, 2), {"mon": {"views": 100}})["kind"] == "fresh"

    for d, v in (("2026-12-23", "a"), ("2026-12-25", "b"), ("2026-12-27", "c")):
        _post(d, "Jason", v)
    # 2026-12-29 is day 7 -> Jason's turn, but his last 3 all < 30 views
    assert clip_plan.choose_today(PLAN, date(2026, 12, 29), {})["lead"] == "Emily"
