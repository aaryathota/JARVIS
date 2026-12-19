"""
Absolute folders for JARVIS working files.

Everything used to be relative ("downloads/", "clips/"), so files landed wherever JARVIS was
started from (a stray downloads/ folder appeared next to the project). These are always inside
the JARVIS folder. Used by clip_automation, video_clipper, live_clipper, instagram_export,
clip_downloader and log_setup.
"""

import os

HERE = os.path.dirname(os.path.abspath(__file__))
DOWNLOADS = os.path.join(HERE, "downloads")
CLIPS = os.path.join(HERE, "clips")
LOGS = os.path.join(HERE, "logs")
INSTAGRAM_READY = os.getenv("INSTAGRAM_EXPORT_DIR") or os.path.join(HERE, "instagram_ready")
INSTAGRAM_POSTED = os.path.join(HERE, "instagram_posted")


def ensure(*folders):
    """Create the given folders (default: downloads, clips, logs). Returns the first one."""
    folders = folders or (DOWNLOADS, CLIPS, LOGS)
    for folder in folders:
        os.makedirs(folder, exist_ok=True)
    return folders[0]
