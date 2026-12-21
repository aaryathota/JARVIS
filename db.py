"""SQLite state for resumable Shorts discovery, clipping, uploads, and metrics."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Iterator

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.getenv("JARVIS_DB_PATH", os.path.join(HERE, "jarvis.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    video_id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL,
    channel_name TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    published_at TEXT NOT NULL,
    duration_seconds REAL NOT NULL,
    views INTEGER NOT NULL DEFAULT 0,
    likes INTEGER NOT NULL DEFAULT 0,
    discovered_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_video_id TEXT NOT NULL,
    start_seconds REAL NOT NULL,
    end_seconds REAL NOT NULL,
    hook_text TEXT NOT NULL DEFAULT '',
    score REAL NOT NULL DEFAULT 0,
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'queued',
    UNIQUE(source_video_id, start_seconds, end_seconds),
    FOREIGN KEY(source_video_id) REFERENCES sources(video_id)
);
CREATE TABLE IF NOT EXISTS uploads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT,
    clip_id INTEGER,
    title TEXT NOT NULL,
    hook TEXT NOT NULL DEFAULT '',
    score REAL NOT NULL DEFAULT 0,
    publish_time TEXT,
    source_channel TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'queued',
    UNIQUE(clip_id),
    FOREIGN KEY(clip_id) REFERENCES clips(id)
);
CREATE TABLE IF NOT EXISTS metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    views INTEGER NOT NULL DEFAULT 0,
    average_view_duration REAL,
    likes INTEGER NOT NULL DEFAULT 0,
    window TEXT NOT NULL,
    FOREIGN KEY(video_id) REFERENCES uploads(video_id)
);
CREATE TABLE IF NOT EXISTS quota_usage (
    usage_date TEXT PRIMARY KEY,
    units INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_sources_published ON sources(published_at);
CREATE INDEX IF NOT EXISTS idx_clips_source ON clips(source_video_id);
CREATE INDEX IF NOT EXISTS idx_uploads_publish ON uploads(publish_time);
-- metrics.video_id REFERENCES uploads(video_id): SQLite needs that parent column UNIQUE,
-- otherwise every write to uploads fails with "foreign key mismatch".
CREATE UNIQUE INDEX IF NOT EXISTS idx_uploads_video ON uploads(video_id);
-- Comments for scheduled Shorts: YouTube refuses comments while a video is private,
-- so they are posted by comment_poster.py once the Short has gone public.
CREATE TABLE IF NOT EXISTS pending_comments (
    video_id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    publish_at TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT ''
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect(path: str | None = None) -> Iterator[sqlite3.Connection]:
    """Open a foreign-key-enabled database connection and commit safely."""
    connection = sqlite3.connect(path or DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def init_db(path: str | None = None) -> str:
    """Create the database schema and return its path."""
    db_path = path or DB_PATH
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    with connect(db_path) as connection:
        connection.executescript(SCHEMA)
    return db_path


def source_seen(video_id: str, path: str | None = None) -> bool:
    init_db(path)
    with connect(path) as connection:
        return connection.execute(
            "SELECT 1 FROM sources WHERE video_id = ?", (video_id,)
        ).fetchone() is not None


def save_source(source: dict, path: str | None = None) -> None:
    init_db(path)
    with connect(path) as connection:
        connection.execute(
            """INSERT INTO sources
               (video_id, channel_id, channel_name, title, url, published_at,
                duration_seconds, views, likes, discovered_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(video_id) DO UPDATE SET
                 views=excluded.views, likes=excluded.likes""",
            (
                source["video_id"], source["channel_id"], source["channel_name"],
                source["title"], source["url"], source["published_at"],
                source["duration_seconds"], source.get("views", 0),
                source.get("likes", 0), utc_now(),
            ),
        )


def clip_overlaps(source_video_id: str, start: float, end: float,
                  path: str | None = None) -> bool:
    """Return true when a proposed range overlaps a queued or completed clip."""
    init_db(path)
    with connect(path) as connection:
        row = connection.execute(
            """SELECT 1 FROM clips
               WHERE source_video_id = ? AND start_seconds < ? AND end_seconds > ?
                 AND status NOT IN ('failed', 'dryrun')
               LIMIT 1""",
            (source_video_id, end, start),
        ).fetchone()
        return row is not None


def save_clip(source_video_id: str, start: float, end: float, hook_text: str = "",
              score: float = 0, reason: str = "", path: str | None = None) -> int | None:
    """Insert a non-overlapping clip and return its id, or None when duplicated."""
    if clip_overlaps(source_video_id, start, end, path):
        return None
    init_db(path)
    with connect(path) as connection:
        # The same exact range may exist from a dry run or a failed attempt: reuse that row
        connection.execute(
            """INSERT INTO clips
               (source_video_id, start_seconds, end_seconds, hook_text, score, reason)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(source_video_id, start_seconds, end_seconds)
               DO UPDATE SET status = 'queued', hook_text = excluded.hook_text,
                             score = excluded.score, reason = excluded.reason""",
            (source_video_id, start, end, hook_text, score, reason),
        )
        row = connection.execute(
            "SELECT id FROM clips WHERE source_video_id = ? AND start_seconds = ? AND end_seconds = ?",
            (source_video_id, start, end),
        ).fetchone()
        return int(row["id"]) if row else None


def queued_uploads(path: str | None = None) -> list[sqlite3.Row]:
    init_db(path)
    with connect(path) as connection:
        return connection.execute(
            "SELECT * FROM uploads WHERE status = 'queued' ORDER BY publish_time"
        ).fetchall()


def _quota_day() -> str:
    """YouTube API quota resets at midnight Pacific time, not UTC."""
    try:
        import pytz
        return datetime.now(pytz.timezone("America/Los_Angeles")).date().isoformat()
    except Exception:
        return (datetime.now(timezone.utc) - timedelta(hours=8)).date().isoformat()


def consume_quota(units: int, daily_limit: int, path: str | None = None) -> bool:
    """Reserve API quota for today (Pacific), returning false when the limit is reached."""
    init_db(path)
    usage_date = _quota_day()
    with connect(path) as connection:
        row = connection.execute(
            "SELECT units FROM quota_usage WHERE usage_date = ?", (usage_date,)
        ).fetchone()
        used = int(row["units"]) if row else 0
        if used + units > daily_limit:
            return False
        connection.execute(
            "INSERT INTO quota_usage (usage_date, units) VALUES (?, ?) "
            "ON CONFLICT(usage_date) DO UPDATE SET units = excluded.units",
            (usage_date, used + units),
        )
        return True


def refund_quota(units: int, path: str | None = None) -> None:
    """Give back reserved quota when a request failed before YouTube charged for it."""
    init_db(path)
    with connect(path) as connection:
        connection.execute(
            "UPDATE quota_usage SET units = MAX(0, units - ?) WHERE usage_date = ?",
            (units, _quota_day()),
        )


def ensure_source(video_id: str, url: str, title: str = "", channel_name: str = "",
                  duration: float = 0, path: str | None = None) -> None:
    """Make sure a pasted (not discovered) video exists in `sources`, for clip bookkeeping."""
    init_db(path)
    with connect(path) as connection:
        connection.execute(
            """INSERT OR IGNORE INTO sources
               (video_id, channel_id, channel_name, title, url, published_at,
                duration_seconds, views, likes, discovered_at)
               VALUES (?, '', ?, ?, ?, '', ?, 0, 0, ?)""",
            (video_id, channel_name or "", title or "", url, float(duration or 0), utc_now()),
        )


def set_clip_status(clip_id: int | None, status: str, path: str | None = None) -> None:
    if not clip_id:
        return
    with connect(path) as connection:
        connection.execute("UPDATE clips SET status = ? WHERE id = ?", (status, clip_id))


def record_upload(clip_id: int | None, video_id: str, title: str, hook: str = "", score: float = 0,
                  publish_time: str | None = None, source_channel: str = "", status: str = "uploaded",
                  path: str | None = None) -> None:
    init_db(path)
    with connect(path) as connection:
        connection.execute(
            """INSERT INTO uploads (video_id, clip_id, title, hook, score, publish_time, source_channel, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(clip_id) DO UPDATE SET video_id=excluded.video_id, status=excluded.status""",
            (video_id, clip_id, title, hook, score, publish_time, source_channel, status),
        )


def source_done(video_id: str, max_failures: int = 2, path: str | None = None) -> bool:
    """A source is finished once a clip from it succeeded, or it failed `max_failures` times.
    (Discovery used to mark every candidate as seen up front, so failed ones were lost forever.)"""
    init_db(path)
    with connect(path) as connection:
        row = connection.execute(
            """SELECT SUM(status IN ('uploaded', 'saved', 'scheduled')) AS ok,
                      SUM(status = 'failed') AS failed
               FROM clips WHERE source_video_id = ?""", (video_id,)
        ).fetchone()
        return bool(row and ((row["ok"] or 0) > 0 or (row["failed"] or 0) >= max_failures))


# --------------------------------------------------------------------------
# Comments waiting for their Short to go public
# --------------------------------------------------------------------------
def queue_comment(video_id: str, text: str, publish_at: str | None, path: str | None = None) -> None:
    init_db(path)
    with connect(path) as connection:
        connection.execute(
            """INSERT INTO pending_comments (video_id, text, publish_at) VALUES (?, ?, ?)
               ON CONFLICT(video_id) DO UPDATE SET text=excluded.text, publish_at=excluded.publish_at""",
            (video_id, text, publish_at))


def due_comments(max_attempts: int = 6, path: str | None = None) -> list[sqlite3.Row]:
    """Pending comments whose publish time has passed."""
    init_db(path)
    now = datetime.now(timezone.utc)
    with connect(path) as connection:
        rows = connection.execute(
            "SELECT * FROM pending_comments WHERE status = 'pending' AND attempts < ?", (max_attempts,)).fetchall()
    due = []
    for row in rows:
        try:
            when = datetime.fromisoformat(str(row["publish_at"]).replace("Z", "+00:00"))
            if when.tzinfo is None:
                when = when.astimezone()
        except ValueError:
            when = now
        if when <= now:
            due.append(row)
    return due


def mark_comment(video_id: str, status: str, error: str = "", attempt: bool = True,
                 path: str | None = None) -> None:
    with connect(path) as connection:
        connection.execute(
            "UPDATE pending_comments SET status = ?, error = ?, attempts = attempts + ? WHERE video_id = ?",
            (status, error[:500], 1 if attempt else 0, video_id))
