"""Spoken times. 'Now' is always Friday 1 January 2027, 2:30 PM unless a test says otherwise."""
from datetime import datetime

import pytest

import when

NOW = datetime(2027, 1, 1, 14, 30)


@pytest.mark.parametrize("said,expected,task", [
    ("remind me in 5 minutes to call mom", (1, 1, 14, 35), "call mom"),
    ("remind me to call mom in 5 minutes", (1, 1, 14, 35), "call mom"),
    ("remind me in 2 hours to drink water", (1, 1, 16, 30), "drink water"),
    ("remind me in an hour and a half to stretch", (1, 1, 16, 0), "stretch"),
    ("remind me in two and a half hours to stretch", (1, 1, 17, 0), "stretch"),
    ("remind me in half an hour to check the oven", (1, 1, 15, 0), "check the oven"),
    ("remind me in 1 hour and 20 minutes to leave", (1, 1, 15, 50), "leave"),
    ("set a reminder for 10 minutes", (1, 1, 14, 40), ""),
    ("set a 15 minute timer", (1, 1, 14, 45), ""),
    ("alert me in 10 minutes to check the oven", (1, 1, 14, 40), "check the oven"),
    ("remind me tomorrow at 9am to go to the gym", (1, 2, 9, 0), "go to the gym"),
    ("remind me tomorrow at 9 a.m. to go to the gym", (1, 2, 9, 0), "go to the gym"),
    ("reminder tomorrow at 9am about meeting", (1, 2, 9, 0), "meeting"),
    ("remind me at 3pm to take medicine", (1, 1, 15, 0), "take medicine"),
    ("remind me at 2 pm to take medicine", (1, 2, 14, 0), "take medicine"),
    ("remind me at 3:45 p.m. to take medicine", (1, 1, 15, 45), "take medicine"),
    ("remind me to buy milk at 6", (1, 1, 18, 0), "buy milk"),
    ("remind me to buy milk at five o'clock", (1, 1, 17, 0), "buy milk"),
    ("set an alarm for 7 a.m.", (1, 2, 7, 0), ""),
    ("set an alarm for 7", (1, 1, 19, 0), ""),
    ("wake me up at 6:30 tomorrow morning", (1, 2, 6, 30), "wake up"),
    ("remind me tomorrow morning to send the file", (1, 2, 9, 0), "send the file"),
    ("remind me tomorrow to send the file", (1, 2, 9, 0), "send the file"),
    ("remind me this evening to water the plants", (1, 1, 18, 0), "water the plants"),
    ("remind me tonight at 10 to lock the door", (1, 1, 22, 0), "lock the door"),
    ("remind me at midnight to wish her", (1, 2, 0, 0), "wish her"),
    ("remind me on monday at 5 pm to submit the assignment", (1, 4, 17, 0), "submit the assignment"),
    ("remind me on friday at 2 pm to submit it", (1, 8, 14, 0), "submit it"),
    ("remind me on friday at 4 pm to submit it", (1, 1, 16, 0), "submit it"),
    ("remind me in 2 days at 5 pm to pay rent", (1, 3, 17, 0), "pay rent"),
    ("remind me on 5th january at 10 am to pay rent", (1, 5, 10, 0), "pay rent"),
    ("remind me on january 20 to pay rent", (1, 20, 9, 0), "pay rent"),
    ("remind me at half past 4 to leave", (1, 1, 16, 30), "leave"),
    ("remind me at quarter to 5 to leave", (1, 1, 16, 45), "leave"),
    ("schedule a meeting with rahul tomorrow at 4 pm", (1, 2, 16, 0), "meeting with rahul"),
    ("add event dentist on monday at 11 am", (1, 4, 11, 0), "dentist"),
    ("add dentist to my calendar for tomorrow at 3", (1, 2, 15, 0), "dentist"),
])
def test_understands(said, expected, task):
    assert when.parse(said, NOW) == (datetime(2027, *expected), task)


@pytest.mark.parametrize("said,task", [
    ("remind me to call mom", "call mom"),
    ("set a reminder", ""),
    ("remind me to buy 2 eggs", "buy 2 eggs"),
    ("remind me to email the morning report", "email the morning report"),
])
def test_no_time_said(said, task):
    assert when.parse(said, NOW) == (None, task)


def test_named_day_that_has_passed_is_not_moved():
    assert when.parse("remind me today at 9 am to call", NOW)[0] < NOW


def test_year_end_and_late_night():
    late = datetime(2026, 12, 31, 23, 50)
    assert when.parse("remind me in 20 minutes to sleep", late)[0] == datetime(2027, 1, 1, 0, 10)
    assert when.parse("set an alarm for 6", late)[0] == datetime(2027, 1, 1, 6, 0)
    assert when.parse("remind me tonight to sleep", late)[0] == datetime(2027, 1, 1, 0, 50)


def test_describe():
    assert when.describe(datetime(2027, 1, 1, 14, 35), NOW) == "in 5 minutes"
    assert when.describe(datetime(2027, 1, 2, 9, 0), NOW) == "tomorrow at 9 AM"
    assert when.describe(datetime(2027, 1, 8, 17, 15), NOW) == "on Friday 8 January at 5:15 PM"
