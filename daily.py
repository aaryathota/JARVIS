"""
One-command daily Shorts pipeline (runs unattended from Windows Task Scheduler).

  1. Trending scan   - today's YouTube trending chart (TRENDING_REGIONS, default IN,US) boosts
                       videos from your enabled channels and suggests new creators (disabled)
  2. Discovery       - newest videos (last 48 h) from channels.json with clipping_permitted=true,
                       ranked by views-per-hour; max 2 per channel; skips sources already clipped
  3. Clip            - best moment per video (replay heatmap + transcript + AI), 9:16 render with
                       word-by-word captions and a hook card, AI title/description/tags
  4. Schedule        - uploaded as private with publishAt spread over your peak windows
                       (DAILY_PUBLISH_WINDOWS); YouTube makes each one public at its time
  5. Instagram       - a Reels copy is queued; instagram_publisher.py posts it at the same peak time

Run by hand:   python daily.py --limit 5          (add --dry-run to make clips without uploading)
Called by:     main.py ("run daily clips"), dashboard_server
"""

from __future__ import annotations

import argparse
import os
import time
from datetime import datetime, timedelta

import job_status
from clip_automation import create_and_upload_clips_from_video
from discovery import Candidate, discover_candidates, trending_video_ids
from paths import HERE
from video_format import resolve as resolve_format, spec as format_spec

# Peak Shorts viewing times (local time). Override with DAILY_PUBLISH_WINDOWS in .env.
DEFAULT_WINDOWS = ("12:00", "15:00", "18:00", "20:00", "22:00")
LOCK_FILE = os.path.join(HERE, ".daily.lock")
LOCK_STALE_HOURS = 6
MIN_LEAD_MINUTES = 60        # a slot must be at least this far away when the batch starts


def publish_schedule(count: int, now: datetime | None = None) -> list[str]:
    """ISO publish times spread across the peak windows. Extra clips stack 45 min after a window
    on the SAME day (instead of spilling into tomorrow, which made batches pile up)."""
    current = now or datetime.now().astimezone()
    if current.tzinfo is None:
        current = current.astimezone()
    configured = os.getenv("DAILY_PUBLISH_WINDOWS", ",".join(DEFAULT_WINDOWS))
    day_windows: list[tuple[int, int]] = []
    for value in configured.split(","):
        try:
            hour, minute = (int(part) for part in value.strip().split(":", 1))
            day_windows.append((hour, minute))
        except ValueError:
            continue
    day_windows = sorted(set(day_windows)) or [(18, 0)]

    earliest = current + timedelta(minutes=MIN_LEAD_MINUTES)
    base = current.replace(second=0, microsecond=0)
    upcoming = [base.replace(hour=h, minute=m) for h, m in day_windows]
    upcoming = [w for w in upcoming if w >= earliest]
    if not upcoming:                                   # started late: use tomorrow's windows
        upcoming = [(base + timedelta(days=1)).replace(hour=h, minute=m) for h, m in day_windows]
    return [(upcoming[i % len(upcoming)] + timedelta(minutes=45 * (i // len(upcoming)))).isoformat()
            for i in range(count)]


def _process_candidate(candidate: Candidate, publish_at: str, dry_run: bool, status_index: int,
                       video_format: str | None = None, video_minutes: float | None = None) -> list[str]:
    job_status.step(f"Clipping: {candidate.title[:70]}")
    fmt = resolve_format(video_format)
    return create_and_upload_clips_from_video(
        candidate.url,
        num_clips=1,
        clip_duration=format_spec(fmt, video_minutes)["clip_seconds"],
        video_format=fmt,
        video_minutes=video_minutes,
        privacy_status="public",
        wait_between_uploads=0,
        upload=not dry_run,
        publish_times=[publish_at],
        niche=candidate.niche,
        manage_job_status=False,
        status_index=status_index,
        unattended=True,
        source=candidate,
    )


def run_daily_clips(limit: int = 10, dry_run: bool = False, video_format: str | None = None,
                    video_minutes: float | None = None) -> list[str]:
    """Discover and process a daily batch without interactive prompts."""
    limit = max(1, min(limit, 10))
    started = time.time()
    job_status.start(limit, "daily discovery")
    try:
        if not dry_run:     # comments for earlier Shorts that have gone public since the last run
            try:
                from comment_poster import post_due_comments
                post_due_comments()
            except Exception as error:
                print(f"[DAILY] Comment check skipped: {error}")
        trending = {}
        if os.getenv("TRENDING_SCAN", "true").lower() != "false":
            job_status.step("Reading today's trending chart")
            try:
                trending = trending_video_ids()
                print(f"[DAILY] Trending chart: {len(trending)} videos")
            except Exception as error:
                print(f"[DAILY] Trending scan skipped: {error}")

        job_status.step("Discovering permitted videos from the last 48 hours")
        candidates = discover_candidates(limit=limit, trending=trending)
        if not candidates:
            job_status.finish([], "No eligible permitted videos found")
            print("[DAILY] No eligible videos. Enable more channels: python discovery.py suggestions")
            return []

        schedule = publish_schedule(len(candidates))
        results: list[str] = []
        for index, candidate in enumerate(candidates[:limit]):
            if job_status.cancelled():
                break
            flag = " (trending)" if candidate.trending else ""
            print(f"[DAILY] {index + 1}/{len(candidates)} {candidate.channel_name}: {candidate.title}{flag}"
                  f" -> publishes {schedule[index]}")
            try:
                results.extend(_process_candidate(candidate, schedule[index], dry_run, index + 1,
                                                  video_format, video_minutes))
            except Exception as error:
                print(f"[DAILY] Failed source {candidate.video_id}: {error}")
        job_status.finish(results)
        minutes = (time.time() - started) / 60
        print(f"[DAILY] Completed in {minutes:.0f} min: {len(results)} "
              f"{'local clips' if dry_run else 'scheduled uploads'} from {len(candidates)} sources")
        return results
    except Exception as error:
        job_status.finish([], str(error))
        print(f"[DAILY ERROR] {type(error).__name__}: {error}")
        return []


# --------------------------------------------------------------------------
# Single-instance lock (Task Scheduler + a manual run must not overlap)
# --------------------------------------------------------------------------
def _lock_owner_alive() -> bool:
    """Is the JARVIS that made the lock still open? (It was closed mid-run if not.)"""
    try:
        import psutil
        with open(LOCK_FILE, encoding="utf-8") as lock:
            owner = psutil.Process(int(lock.read().split()[0]))
        return "python" in owner.name().lower() and owner.create_time() <= os.path.getmtime(LOCK_FILE) + 1
    except (psutil.NoSuchProcess, ValueError, IndexError):
        return False
    except Exception:
        return True


def _acquire_lock() -> bool:
    if os.path.exists(LOCK_FILE):
        age_hours = (time.time() - os.path.getmtime(LOCK_FILE)) / 3600
        if age_hours < LOCK_STALE_HOURS and _lock_owner_alive():
            print(f"[DAILY] Another daily run is in progress (lock {age_hours:.1f} h old). Exiting.")
            return False
        print("[DAILY] Removing stale lock from a crashed run")
    with open(LOCK_FILE, "w", encoding="utf-8") as lock:
        lock.write(f"{os.getpid()} {datetime.now().isoformat()}\n")
    return True


def _release_lock() -> None:
    try:
        os.remove(LOCK_FILE)
    except OSError:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the daily JARVIS Shorts batch")
    parser.add_argument("--limit", type=int, default=int(os.getenv("DAILY_CLIP_LIMIT", "5")))
    parser.add_argument("--dry-run", action="store_true", help="Create clips without uploading")
    parser.add_argument("--review", action="store_true", help="Same as --dry-run")
    parser.add_argument("--format", choices=["short", "video"], default=None,
                        help="Shorts (vertical) or proper videos (horizontal); default from settings.json")
    parser.add_argument("--speak", action="store_true", help="Talk out loud (default: silent)")
    parser.add_argument("--plan", action="store_true",
                        help="Follow the 30-day clipping plan (plan.json): one lane Short per day at 7:30 PM")
    args = parser.parse_args()

    os.chdir(HERE)
    from dotenv import load_dotenv
    load_dotenv(os.path.join(HERE, ".env"))
    if not args.speak:
        os.environ["JARVIS_SILENT"] = "1"
    from log_setup import setup_logging
    log_path = setup_logging("daily")
    print(f"[DAILY] ===== Daily run started {datetime.now():%Y-%m-%d %H:%M} (log: {log_path}) =====")
    if not _acquire_lock():
        return
    try:
        if args.plan:
            from clip_plan import run_plan_day
            run_plan_day(dry_run=args.dry_run or args.review)
        else:
            run_daily_clips(limit=args.limit, dry_run=args.dry_run or args.review, video_format=args.format)
    finally:
        _release_lock()


if __name__ == "__main__":
    main()
