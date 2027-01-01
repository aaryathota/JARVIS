"""Reminders are saved, listed, cancelled and read out. Nothing here speaks, beeps or touches your real calendar."""
import json
from datetime import datetime, timedelta

import pytest

SOON = timedelta(minutes=30)


@pytest.fixture
def calendar(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)                      # importing it reads calendar_events.json from here
    import calendar_manager as module
    monkeypatch.setattr(module, "CALENDAR_FILE", str(tmp_path / "calendar_events.json"))
    monkeypatch.setattr(module.CalendarManager, "_monitor_reminders", lambda self: None)
    said = []
    monkeypatch.setattr(module.CalendarManager, "_trigger_reminder",
                        lambda self, title, when, late=False: said.append((title, late)))
    manager = module.CalendarManager()
    manager.said, manager.reopen = said, module.CalendarManager
    return manager


def test_goes_off_once_and_only_when_due(calendar):
    calendar.add_reminder("call mom", datetime.now() + SOON)
    calendar.check_due()
    assert calendar.said == []
    calendar.check_due(datetime.now() + SOON)
    calendar.check_due(datetime.now() + SOON)
    assert calendar.said == [("call mom", False)]


def test_survives_a_restart_and_says_it_was_missed(calendar):
    calendar.add_reminder("call mom", datetime.now() + SOON)
    calendar.reopen().check_due(datetime.now() + SOON * 4)
    assert calendar.said == [("call mom", True)]


def test_list_and_cancel(calendar):
    calendar.add_reminder("call mom", datetime.now() + SOON)
    calendar.add_reminder("water the plants", datetime.now() + SOON * 2)
    calendar.add_event("dentist", datetime.now() + SOON)
    assert "2 reminders" in calendar.list_reminders() and "dentist" not in calendar.list_reminders()
    assert calendar.cancel_reminders().startswith("Which one")
    assert calendar.cancel_reminders("the plants") == "Cancelled: water the plants."
    assert calendar.cancel_reminders() == "Cancelled: call mom."
    assert "dentist" in calendar.list_events()


def test_reads_events_from_older_versions(calendar):
    with open(calendar.reopen.__init__.__globals__["CALENDAR_FILE"], "w") as f:
        json.dump({"events": [{"title": "old thing", "time": "Soon", "description": "", "reminder_sent": False}]}, f)
    old = calendar.reopen()
    old.check_due()
    assert calendar.said == [] and "old thing, with no time set." in old.list_events()
