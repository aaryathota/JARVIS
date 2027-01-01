"""
Log everything JARVIS prints to a rotating file in logs/ (still shown on screen too).

JARVIS reports progress with print()/say(); scheduled runs have no visible console, so without
this an overnight failure left no trace. Call once at start-up:
    from log_setup import setup_logging; setup_logging("daily")
Used by: main.py ("jarvis"), daily.py ("daily"), instagram_publisher.py ("instagram").
"""

import logging
import os
import sys
from logging.handlers import RotatingFileHandler

import jarvis_events
from paths import LOGS, ensure

_installed = False


class _Tee:
    def __init__(self, stream, logger, level):
        self.stream, self.logger, self.level = stream, logger, level
        self._buf = ""

    def write(self, text):
        try:
            if self.stream:
                self.stream.write(text)
        except Exception:
            pass                                 # pythonw has no console; never crash on print
        self._buf += text
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            if line.strip():
                self.logger.log(self.level, line.rstrip())
                jarvis_events.emit("log", line=line.rstrip())
        return len(text)

    def flush(self):
        try:
            if self.stream:
                self.stream.flush()
        except Exception:
            pass

    def isatty(self):
        return False

    @property
    def encoding(self):
        return getattr(self.stream, "encoding", None) or "utf-8"


def setup_logging(name="jarvis", max_mb=5, backups=5):
    """Tee stdout/stderr into logs/<name>.log (rotates at max_mb, keeps `backups` old files)."""
    global _installed
    path = os.path.join(LOGS, f"{name}.log")
    if _installed:
        return path
    ensure(LOGS)
    handler = RotatingFileHandler(path, maxBytes=max_mb * 1024 * 1024, backupCount=backups, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    logger = logging.getLogger(f"jarvis.{name}")
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    logger.propagate = False
    sys.stdout = _Tee(sys.stdout, logger, logging.INFO)
    sys.stderr = _Tee(sys.stderr, logger, logging.ERROR)
    _installed = True
    return path
