"""
Instagram Clips Converter - Convert YouTube videos to Instagram Reels
Properly optimizes videos for Instagram format
"""

import os
import sys
from pathlib import Path

def create_instagram_clips_from_youtube(youtube_url, num_clips=2):
    """
    Make Instagram Reels from a video link (no password login - posting uses the official API).

    Uses the same smart pipeline as YouTube Shorts - best moments only, vertical 9:16,
    captions burned in - and saves the results to the instagram_ready/ folder, with a
    caption text file next to each one, and queues them for instagram_publisher.py (if connected).
    Returns the list of saved file paths.
    """
    try:
        from clip_automation import create_and_upload_clips_from_video
        return create_and_upload_clips_from_video(
            video_url=youtube_url, num_clips=num_clips, clip_duration=30,
            upload=False, instagram_only=True, video_format="short") or []
    except Exception as e:
        print(f"[CLIPS] Error: {e}")
        return []


# Alias for compatibility
def upload_instagram_clips_from_video(video_url, num_clips=2):
    """Alias for create_instagram_clips_from_youtube"""
    return create_instagram_clips_from_youtube(video_url, num_clips)