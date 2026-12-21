"""
Posts the discussion comment on each scheduled Short once it has gone public.

YouTube rejects comments on private videos, and scheduled Shorts stay private until their
publish time, so youtube_uploader queues the comment (db.pending_comments) and this posts it.

Runs ONLY when you start something (nothing in the background, no scheduled task):
       - at the start of every YouTube workflow / plan run ("Jarvis, start today's YouTube workflow")
       - by hand:  python comment_poster.py          (post what's due)
                   python comment_poster.py --status (show the queue)
"""

from __future__ import annotations

import argparse
import os
import threading

import db

CHECK_EVERY_SECONDS = 15 * 60


def post_due_comments(uploader=None) -> int:
    """Post every queued comment whose Short is public now. Returns how many were posted."""
    due = db.due_comments()
    if not due:
        return 0
    if uploader is None:
        from youtube_uploader import YouTubeUploader
        uploader = YouTubeUploader(interactive=False)        # never opens a browser
    if not getattr(uploader, "youtube", None):
        print("[COMMENTS] Not signed in to YouTube - comments stay queued")
        return 0
    posted = 0
    for row in due:
        video_id = row["video_id"]
        try:
            public = uploader.is_public(video_id)
        except Exception as error:
            print(f"[COMMENTS] Could not check {video_id}: {error}")
            db.mark_comment(video_id, "pending", str(error))
            continue
        if public is None:
            db.mark_comment(video_id, "gone", "video not found")
            continue
        if not public:                                     # publish time passed but not live yet
            continue
        if uploader.post_pinned_comment(video_id, row["text"]):
            db.mark_comment(video_id, "posted")
            posted += 1
        else:
            failed = row["attempts"] + 1 >= 6
            db.mark_comment(video_id, "failed" if failed else "pending", "comment insert failed")
    if posted:
        print(f"[COMMENTS] Posted {posted} comment(s)")
    return posted


def queue_status() -> str:
    db.init_db()
    with db.connect() as connection:
        rows = connection.execute(
            "SELECT status, COUNT(*) AS n FROM pending_comments GROUP BY status").fetchall()
    return ", ".join(f"{row['n']} {row['status']}" for row in rows) or "no comments queued"


def start_background(stop_event: threading.Event | None = None) -> threading.Thread:
    """Check for due comments now and every 15 minutes while the app runs."""
    stop_event = stop_event or threading.Event()

    def loop():
        while not stop_event.is_set():
            try:
                post_due_comments()
            except Exception as error:
                print(f"[COMMENTS] Background check failed: {error}")
            stop_event.wait(CHECK_EVERY_SECONDS)

    thread = threading.Thread(target=loop, name="comment-poster", daemon=True)
    thread.start()
    return thread


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Post queued comments on Shorts that are now public")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    os.environ.setdefault("JARVIS_SILENT", "1")
    from log_setup import setup_logging
    setup_logging("comments")                   # logs/comments.log (Task Scheduler has no console)
    if args.status:
        print(f"[COMMENTS] {queue_status()}")
    else:
        print(f"[COMMENTS] Posted {post_due_comments()} - {queue_status()}")
