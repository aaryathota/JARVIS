"""Shared runtime controls for cancellation and assistant shutdown."""

import sys
import threading


class Cancelled(BaseException):
    """The user cancelled a question. Not an Exception, so a handler's `except Exception` can't carry on with a default."""


shutdown_event = threading.Event()
cancel_event = threading.Event()


def request_cancel():
    """Cancel the currently running operation without shutting down JARVIS."""
    cancel_event.set()
    jobs = sys.modules.get("job_status")
    if jobs:
        jobs.cancel()


def clear_cancel():
    """Allow the next operation to run normally."""
    cancel_event.clear()


def is_cancelled():
    return cancel_event.is_set() or shutdown_event.is_set()