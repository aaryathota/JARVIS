"""
Clip Automation Module
Cuts YouTube Shorts (or proper videos) from a YouTube video WITHOUT downloading the whole video:
only each clip's time range is downloaded, rendered (with captions + hook card burned in during
the same encode), uploaded and deleted.

Called by: actions.create_youtube_shorts, daily.run_daily_clips, dashboard_server (/api/shorts),
           instagram_clips.create_instagram_clips_from_youtube
"""

import glob
import os
import random
import re
import shutil
import tempfile
import time

import job_status
from paths import DOWNLOADS, ensure as ensure_dirs

# Delete each clip from disk once it has been uploaded to YouTube
DELETE_CLIPS_AFTER_UPLOAD = True

# Pick the most engaging moments instead of random ones
SMART_CLIPPING = True

# Highest source resolution to fetch for a clip
MAX_SOURCE_HEIGHT = 1080

VIDEO_FORMAT = (
    f"bv*[height<={MAX_SOURCE_HEIGHT}][vcodec^=avc1][ext=mp4]+ba[ext=m4a]"
    f"/b[height<={MAX_SOURCE_HEIGHT}][ext=mp4]"
    f"/bv*[height<={MAX_SOURCE_HEIGHT}]+ba/b"
)


def _remove(path):
    """Delete a file if it exists. Returns True if something was deleted."""
    try:
        if path and os.path.exists(path):
            os.remove(path)
            return True
    except Exception as e:
        print(f"[CLIPS] Could not delete {path}: {e}")
    return False


def delete_clip_after_upload(clip_path):
    """Delete a local clip once it is safely uploaded."""
    if _remove(clip_path):
        print(f"[CLIPS] Deleted local clip: {clip_path}")
        return True
    return False


def _ffmpeg_opts():
    from ffmpeg_finder import find_ffmpeg
    ff = find_ffmpeg()
    return {"ffmpeg_location": ff} if ff else {}


def fetch_source_info(video_url):
    """Read the video's details (length, title, most-replayed heatmap). No video download."""
    import yt_dlp

    opts = {"skip_download": True, "noplaylist": True, "quiet": True, "no_warnings": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(video_url, download=False)


def fetch_subtitles(video_url, video_id):
    """
    Best-effort: save English subtitles to downloads/. NEVER raises - the transcript only
    improves clip picking and titles, it is not required. Returns True if a file was saved.
    """
    import yt_dlp

    ensure_dirs(DOWNLOADS)
    job_status.stage("subtitles")
    pattern = glob.escape(os.path.join(DOWNLOADS, f"source_{video_id}")) + "*.json3"
    for lang in ("en", "en-orig"):
        waits = (5, 30, 90)                 # YouTube's subtitle rate limit usually clears within minutes
        for attempt in range(1, len(waits) + 2):
            opts = {
                "skip_download": True, "noplaylist": True,
                "writeautomaticsub": True, "writesubtitles": True,
                "subtitleslangs": [lang], "subtitlesformat": "json3",
                "outtmpl": os.path.join(DOWNLOADS, f"source_{video_id}.%(ext)s"),
                "quiet": True, "no_warnings": True,
            }
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    ydl.extract_info(video_url, download=True)
            except Exception as e:
                msg = str(e)
                if "429" in msg:
                    if attempt <= len(waits):
                        wait = waits[attempt - 1]
                        print(f"[CLIP AUTOMATION] YouTube rate-limited the subtitle request, retrying in {wait}s...")
                        time.sleep(wait)
                        continue
                    print("[CLIP AUTOMATION] Subtitles still rate-limited - continuing without them")
                    return False
                print(f"[CLIP AUTOMATION] Subtitles unavailable ({lang}): {msg[:120]}")
                break
            if glob.glob(pattern):
                return True
            break
    return False


def _whisper_window_transcript(video_url, video_id, duration, window=720):
    """Subtitles blocked (YouTube 429)? Download ~12 min of AUDIO only (a few MB), transcribe it with
    Whisper and save it as source_<id>.en.json3 so the picker can still find the real payoff moment.
    Returns True when a transcript was written. Never raises."""
    import json as _json
    import yt_dlp
    from yt_dlp.utils import download_range_func
    try:
        from caption_burner import transcribe_words
        ensure_dirs(DOWNLOADS)
        start = max(0.0, min(duration * 0.2, duration - window))      # skip the intro
        end = min(duration, start + window)
        prefix = os.path.join(DOWNLOADS, f"audio_{video_id}")
        job_status.stage("listening")
        opts = {"format": "bestaudio[ext=m4a]/bestaudio", "noplaylist": True, "quiet": True,
                "no_warnings": True, "outtmpl": prefix + ".%(ext)s",
                "download_ranges": download_range_func(None, [(start, end)]), **_ffmpeg_opts()}
        print(f"[CLIP AUTOMATION] No subtitles - reading minutes {start/60:.0f}-{end/60:.0f} of the stream "
              "(audio only) to FIND the best moment; the Short itself is still cut to the clip length")
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([video_url])
        files = glob.glob(glob.escape(prefix) + "*")
        if not files:
            return False
        audio = max(files, key=os.path.getmtime)
        try:
            words = transcribe_words(audio)
        finally:
            for f in files:
                _remove(f)
        if not words:
            return False
        events = []
        for i in range(0, len(words), 8):                 # ~8 words per subtitle event
            group = words[i:i + 8]
            t0, t1 = start + group[0]["start"], start + group[-1]["end"]
            events.append({"tStartMs": int(t0 * 1000), "dDurationMs": int(max(0.1, t1 - t0) * 1000),
                           "segs": [{"utf8": " ".join(w["word"] for w in group)}]})
        with open(os.path.join(DOWNLOADS, f"source_{video_id}.en.json3"), "w", encoding="utf-8") as f:
            _json.dump({"events": events}, f)
        print(f"[CLIP AUTOMATION] Whisper transcript ready ({len(words)} words)")
        return True
    except Exception as error:
        print(f"[CLIP AUTOMATION] Whisper fallback failed: {type(error).__name__}: {str(error)[:120]}")
        return False


def download_segment(video_url, video_id, index, start, end):
    """Download only [start, end] seconds of the video. Returns the file path or None."""
    import yt_dlp
    from yt_dlp.utils import download_range_func

    ensure_dirs(DOWNLOADS)
    prefix = os.path.join(DOWNLOADS, f"segment_{video_id}_{index}")
    for leftover in glob.glob(glob.escape(prefix) + "*"):
        _remove(leftover)

    opts = {
        "format": VIDEO_FORMAT,
        "merge_output_format": "mp4",
        "download_ranges": download_range_func(None, [(start, end)]),
        "force_keyframes_at_cuts": True,   # frame-accurate cut (start of clip = start of speech)
        "noplaylist": True,
        "outtmpl": prefix + ".%(ext)s",
        "quiet": True,
        "no_warnings": True,
        **_ffmpeg_opts(),                  # always the modern ffmpeg, not whatever is first on PATH
    }
    # YouTube's media servers occasionally drop the connection mid-cut (ffmpeg then exits with a
    # garbage code); the same request normally works on a retry.
    for attempt in range(1, 4):
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([video_url])
            break
        except Exception as error:
            for leftover in glob.glob(glob.escape(prefix) + "*"):
                _remove(leftover)
            if attempt == 3:
                raise
            print(f"[CLIPS] Segment download failed (attempt {attempt}/3): {str(error)[:100]} - retrying")
            time.sleep(5 * attempt)

    # yt-dlp may add a section suffix to the name, so look for the finished mp4
    files = [f for f in glob.glob(glob.escape(prefix) + "*.mp4") if not re.search(r"\.f\d+\.", f)]
    return max(files, key=os.path.getmtime) if files else None


def _random_moments(have, needed, duration, clip_len):
    """Non-overlapping random fallback moments, skipping the first/last 5% (intros/outros)."""
    lo, hi = duration * 0.05, max(duration * 0.95 - clip_len, duration * 0.05)
    out = []
    for _ in range(needed * 40):
        if len(out) >= needed:
            break
        start = random.uniform(lo, hi) if hi > lo else 0.0
        cand = {"start": start, "end": min(start + clip_len, duration), "score": 0,
                "reason": "", "hook_text": ""}
        if all(cand["start"] >= m["end"] + 3 or cand["end"] <= m["start"] - 3 for m in have + out):
            out.append(cand)
    return out


def _plan_hook_writer(style):
    """When the picker had no transcript: write the 3-5 word hook card from the clip's own words."""
    def write(words_text):
        from caption_generator import _ask_groq, _parse_json, clean_profanity
        data = _parse_json(_ask_groq(
            "Write the on-screen hook for a YouTube Short: 3-5 words, curiosity, TRUE to what is said, "
            "no swear words, no hashtags. Reply ONLY JSON {\"hook\": \"...\"}.\n"
            f"WORDS IN THE CLIP: {words_text[:1500]}"))
        words = str(data.get("hook", "")).split()[:style.get("hook_max_words", 5)]
        return clean_profanity(" ".join(words))
    return write


def _render(segment, length, is_short, hook_text, captions=True, end_text="", hook_fn=None):
    """Render the final clip in ONE ffmpeg pass: reframe + captions + hook card."""
    from video_clipper import create_video_clip, _settings
    tmp = tempfile.mkdtemp(prefix="jarvis_render_")
    try:
        ass = None
        if captions:
            from caption_burner import make_ass, _probe_size
            if is_short:
                v = _settings().get("video", {})
                w, h = int(v.get("width", 1080)), int(v.get("height", 1920))
            else:
                sw, sh = _probe_size(segment) or (1920, 1080)
                w = min(1920, sw)
                h = int(round(sh * w / sw / 2) * 2)
            ass = make_ass(segment, tmp, w, h, hook_text=hook_text if is_short else "",
                           end_text=end_text if is_short else "", duration=length,
                           hook_fn=hook_fn if is_short else None)
        clip = create_video_clip(input_video=segment, start_time=0, duration=length,
                                 vertical=is_short, ass_path=ass)
        if not clip:           # the same clip often works a moment later, when the PC was short of memory or the graphics card busy
            print("[CLIPS] Render failed - trying again in 20 seconds")
            time.sleep(20)
            clip = create_video_clip(input_video=segment, start_time=0, duration=length, vertical=is_short, ass_path=ass)
        if not clip and ass:   # captions broke the encode (font/libass issue): render without them
            print("[CLIPS] Render with captions failed - retrying without captions")
            clip = create_video_clip(input_video=segment, start_time=0, duration=length, vertical=is_short)
        return clip
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def create_and_upload_clips_from_video(video_url, num_clips=2, clip_duration=30,
                                       privacy_status="public", wait_between_uploads=60,
                                       upload=True, publish_times=None, niche="entertainment",
                                       manage_job_status=True, status_index=None, video_format=None,
                                       instagram_only=False, video_minutes=None, unattended=False,
                                       source=None, style=None):
    """
    Create clips from a YouTube video and upload them (YouTube Shorts by default).
    Only each clip's time range is downloaded (not the whole video).

    unattended=True (daily runs): never open a browser login window.
    source: optional discovery Candidate (kept for callers; credit comes from the video itself).
    style: optional rules from the 30-day plan (clip_plan.py): min/max_seconds, picker_guidance,
           end_prompt, title_guidance, hashtags.

    Returns: list of uploaded video IDs (or saved file paths when not uploading)
    """
    import job_status
    try:
        from caption_generator import generate_caption, get_clip_transcript
        from utils import speak
        from video_format import resolve, spec as format_spec
        import db

        fmt = resolve(video_format)          # "short" or "video"
        fspec = format_spec(fmt, video_minutes)
        is_short = fmt == "short"
        if not is_short and video_minutes:
            clip_duration = fspec["clip_seconds"]       # the length you asked for
        if style:                                       # 30-day plan: cut at the payoff, 18-35 s
            fspec = dict(fspec, min_seconds=style["min_seconds"], max_seconds=style["max_seconds"])
            clip_duration = style.get("clip_seconds", clip_duration)

        print(f"[CLIP AUTOMATION] Processing YouTube video for {fspec['label']}...")
        if manage_job_status and not job_status.is_running():
            job_status.start(num_clips, video_url)
        if manage_job_status:
            job_status.stage("reading")

        from ffmpeg_finder import find_ffmpeg
        ffmpeg_path = find_ffmpeg()
        if not ffmpeg_path:
            print("[FFMPEG] No modern ffmpeg found (yours is too old and crashes on YouTube).")
            print("[FFMPEG] Fix: run  winget install Gyan.FFmpeg  then CLOSE and reopen PowerShell.")
            speak("Your ffmpeg is too old. Please install a newer one and try again.")
            return []
        print(f"[FFMPEG] Using: {ffmpeg_path}")

        # Step 1: read video details (no video download)
        try:
            info = fetch_source_info(video_url)
        except Exception as e:
            print(f"[CLIP AUTOMATION] Could not read video: {e}")
            speak("I could not read that video. Please check the link and try again.")
            return []

        video_id = info.get("id", "video")
        video_duration = info.get("duration")
        if not video_duration:
            print("[CLIP AUTOMATION] No duration available (is this a live stream?)")
            speak("I could not get the video length. Please try another video.")
            return []

        source_info = {
            "title": info.get("title", "this video"),
            "description": info.get("description", ""),
            "channel": info.get("uploader") or info.get("channel") or "the original creator",
            "url": info.get("webpage_url", video_url),
        }
        db.ensure_source(video_id, source_info["url"], source_info["title"], source_info["channel"],
                         video_duration)
        if not fetch_subtitles(video_url, video_id):
            if not (video_duration > 180 and _whisper_window_transcript(video_url, video_id, video_duration)):
                print("[CLIP AUTOMATION] Continuing without a transcript")
        subtitle_anchor = os.path.join(DOWNLOADS, f"source_{video_id}.mp4")   # subs: source_<id>.en.json3
        print(f"[CLIP AUTOMATION] Video duration: {video_duration:.0f} seconds")
        speak(f"Creating {num_clips} clips. I will only download the parts I need.")

        # Step 2: sign in to YouTube (never a browser pop-up during unattended runs)
        uploader = None
        if upload:
            try:
                from youtube_uploader import YouTubeUploader
                uploader = YouTubeUploader(interactive=not unattended)
                if not uploader.youtube:
                    print("[CLIP AUTOMATION] YouTube uploader not signed in - clips will be saved locally.")
                    uploader = None
            except Exception as e:
                print(f"[CLIP AUTOMATION] Could not initialize YouTube uploader: {e}")
                uploader = None

        # Step 3: choose the moments (heatmap + transcript + AI), skip ranges clipped before
        moments = []
        job_status.stage("picking")
        if SMART_CLIPPING and video_duration > clip_duration:
            try:
                from clip_picker import pick_viral_moments
                print("[SMART] Looking for the most viral moments...")
                picked = pick_viral_moments(info, subtitle_anchor, video_duration, num_clips + 2,
                                            clip_duration, min_len=fspec["min_seconds"],
                                            max_len=fspec["max_seconds"], kind=fspec["label"],
                                            guidance=(style or {}).get("picker_guidance", ""))
                moments = [m for m in picked if not db.clip_overlaps(video_id, m["start"], m["end"])][:num_clips]
                for m in moments:
                    print(f"[SMART] {m['start']:.0f}-{m['end']:.0f}s score {m['score']}: {m['reason']}")
            except Exception as e:
                print(f"[SMART] Smart picking failed ({type(e).__name__}: {e}) - using random moments")
        if len(moments) < num_clips:
            moments += _random_moments(moments, num_clips - len(moments), video_duration,
                                       min(clip_duration, video_duration))
        moments = moments[:num_clips]

        uploaded_clips = []
        for i, moment in enumerate(moments):
            if job_status.cancelled():
                print("[CLIPS] Cancelled")
                break
            start_time = float(moment["start"])
            end_time = min(float(moment["end"]), float(video_duration))
            length = end_time - start_time
            status_number = status_index if status_index is not None else i + 1
            clip_id = db.save_clip(video_id, start_time, end_time, moment.get("hook_text", ""),
                                   moment.get("score", 0), moment.get("reason", ""))
            job_status.clip(status_number, status="downloading", start=start_time,
                            detail="Downloading source segment")
            print(f"[CLIPS] Clip {i+1}/{len(moments)}: downloading only {start_time:.0f}s - {end_time:.0f}s...")
            speak(f"Creating clip {i+1} of {len(moments)}...")

            segment = clip_path = None
            try:
                segment = download_segment(video_url, video_id, i + 1, start_time, end_time)
                if not segment:
                    print(f"[CLIPS] Could not download the section for clip {i+1}")
                    db.set_clip_status(clip_id, "failed")
                    continue
                job_status.clip(status_number, status="cutting",
                                detail="Rendering vertical Short + captions" if is_short else "Rendering video + captions")
                hook_text, end_text = moment.get("hook_text", ""), ""
                if style:
                    from caption_generator import clean_profanity
                    hook_text = clean_profanity(" ".join(hook_text.split()[:style.get("hook_max_words", 5)]))
                    end_text = clean_profanity(moment.get("end_prompt") or style.get("end_prompt", ""))
                    if end_text and not end_text.endswith("↓"):
                        end_text += " ↓"
                    moment["hook_text"] = hook_text
                hook_fn = _plan_hook_writer(style) if (style and not hook_text) else None
                clip_path = _render(segment, length, is_short, hook_text, end_text=end_text, hook_fn=hook_fn)
            except Exception as e:
                print(f"[CLIPS] Clip {i+1} failed: {type(e).__name__}: {e}")
            finally:
                _remove(segment)
                for leftover in glob.glob(glob.escape(os.path.join(DOWNLOADS, f"segment_{video_id}_{i+1}")) + "*"):
                    _remove(leftover)

            if not (clip_path and os.path.exists(clip_path)):
                print(f"[CLIPS] Clip {i+1} was not created")
                db.set_clip_status(clip_id, "failed")
                job_status.clip(status_number, status="failed", detail="Render failed")
                continue
            print(f"[CLIPS] Created: {clip_path}")

            # Title / description / tags written from what is actually said in the clip
            try:
                transcript = get_clip_transcript(subtitle_anchor, start_time, end_time)
                cap = generate_caption(source_info["title"], source_info["description"],
                                       source_info["channel"], source_info["url"], transcript, i + 1,
                                       moment_note=moment.get("reason", ""), niche=niche, video_format=fmt,
                                       style=style)
            except Exception as e:
                print(f"[CAPTIONS] Caption generation failed: {e}")
                cap = {"title": source_info["title"][:60], "description": f"Clip from {source_info['url']}",
                       "tags": [], "category_id": "24"}

            if not upload:
                if instagram_only and is_short:
                    from instagram_export import save_for_instagram
                    exported = save_for_instagram(clip_path, cap.get("title", ""), cap.get("description", ""),
                                                  fmt, move=True, queue=True)
                    uploaded_clips.append(exported or clip_path)
                    detail = "Instagram-ready clip saved"
                else:
                    uploaded_clips.append(clip_path)
                    detail = "Dry run: saved locally"
                # dry runs must not use up the source for tomorrow's real run
                db.set_clip_status(clip_id, "saved" if instagram_only else "dryrun")
                job_status.clip(status_number, status="saved", detail=detail)
                continue

            if not uploader:
                print(f"[CLIPS] Upload skipped (not signed in to YouTube). Saved locally: {clip_path}")
                job_status.clip(status_number, status="saved", detail="Uploader unavailable; saved locally")
                continue

            if job_status.cancelled():
                print(f"[CLIPS] Cancelled before the upload. Saved locally: {clip_path}")
                break
            publish_at = publish_times[i] if publish_times and i < len(publish_times) else None
            try:
                job_status.clip(status_number, status="uploading", title=cap.get("title", ""),
                                reason=moment.get("reason", ""), detail="Uploading to YouTube")
                print(f"[CAPTIONS] Title: {cap['title']}")
                video_id_uploaded = uploader.upload_video(
                    video_file=clip_path, title=cap["title"], description=cap["description"],
                    tags=cap.get("tags"), category=cap.get("category_id", "24"),
                    privacy_status=privacy_status, pinned_comment=cap.get("pinned_comment"),
                    video_format=fmt, publish_at=publish_at)
            except Exception as upload_error:
                print(f"[CLIPS] Upload error for clip {i+1}: {upload_error}. Clip kept at {clip_path}")
                video_id_uploaded = None

            if video_id_uploaded:
                url_base = "https://www.youtube.com/shorts/" if is_short else "https://www.youtube.com/watch?v="
                print(f"[CLIPS] ✓ Uploaded: {url_base}{video_id_uploaded}" +
                      (f" (scheduled for {publish_at})" if publish_at else ""))
                uploaded_clips.append(video_id_uploaded)
                db.set_clip_status(clip_id, "scheduled" if publish_at else "uploaded")
                db.record_upload(clip_id, video_id_uploaded, cap["title"], moment.get("hook_text", ""),
                                 moment.get("score", 0), publish_at, source_info["channel"])
                job_status.clip(status_number, status="done", id=video_id_uploaded,
                                url=f"{url_base}{video_id_uploaded}")
                speak(f"Clip {i+1} uploaded successfully!")
                if is_short:  # Reels copy (captions burned in) for Instagram publishing
                    from instagram_export import save_for_instagram
                    save_for_instagram(clip_path, cap["title"], cap["description"], fmt,
                                       publish_at=publish_at, queue=True)
                if DELETE_CLIPS_AFTER_UPLOAD:
                    delete_clip_after_upload(clip_path)
            else:
                db.set_clip_status(clip_id, "failed")
                print(f"[CLIPS] Failed to upload clip {i+1}. Clip kept at {clip_path}")
                job_status.clip(status_number, status="failed", detail="Upload failed")

            if i < len(moments) - 1 and wait_between_uploads:
                print(f"[CLIPS] Waiting {wait_between_uploads}s before the next clip...")
                time.sleep(wait_between_uploads)

        for f in glob.glob(glob.escape(os.path.join(DOWNLOADS, f"source_{video_id}")) + "*"):
            _remove(f)

        if uploaded_clips:
            msg = (f"Saved {len(uploaded_clips)} Instagram-ready Reels!" if instagram_only
                   else f"Created {len(uploaded_clips)} {fspec['label']}!")
            speak(msg)
            print(f"[CLIPS] ✓ {msg}")
        else:
            print("[CLIPS] No clips were successfully created/uploaded")

        if manage_job_status:
            job_status.finish(uploaded_clips)
        return uploaded_clips

    except Exception as e:
        print(f"[CLIP AUTOMATION ERROR] {type(e).__name__}: {e}")
        if manage_job_status:
            job_status.finish([], str(e))
        return []
