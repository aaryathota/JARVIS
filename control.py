"""Shared runtime controls for cancellation and assistant shutdown."""

import sys
import threading

import tasks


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
    """Should this thread stop? A task has its own switch, so stopping one never stops the others"""
    task = tasks.current()
    return (task.cancel if task else cancel_event).is_set() or shutdown_event.is_set()