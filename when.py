"""
Reads times out of spoken sentences: "remind me in 5 minutes to call mom", "tomorrow at 9", "friday evening".

parse(text) -> (when, task). `when` is None if no time was said. It is in the past only if the user named a
time that has already gone ("today at 9am" said at noon), so the caller can say so.
Used by: reminders, calendar events and alerts in main.py.
"""

import re
from datetime import datetime, timedelta

_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split())}
_WORDS.update({"a": 1, "an": 1, "thirty": 30, "forty": 40, "forty five": 45, "forty-five": 45, "fifty": 50,
               "sixty": 60, "ninety": 90, "twenty five": 25, "twenty-five": 25, "a couple of": 2, "a few": 5})
_NUM = r"(?:\d+(?:\.\d+)?|" + "|".join(sorted(map(re.escape, _WORDS), key=len, reverse=True)) + ")"
_UNIT = r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?)"
_PIECE = rf"{_NUM}(?: and a half)? {_UNIT}(?: and a half)?"
_SPAN = rf"(?:half an hour|half hour|(?:a )?quarter of an hour|{_PIECE}(?:(?: and|,)? {_PIECE})*)"
_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}

_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december"]
_MONTH = "(" + "|".join(_MONTHS) + ")"
_PARTS = {"morning": 9, "noon": 12, "afternoon": 15, "evening": 18, "night": 20, "tonight": 20, "midnight": 0}
_HOUR = r"\d{1,2}|" + "|".join(list(_WORDS)[1:13])


def _number(word):
    return float(_WORDS[word]) if word in _WORDS else float(word)


def _length(span):
    """'an hour and 20 minutes' -> timedelta"""
    if "quarter of an hour" in span:
        return timedelta(minutes=15)
    if span.startswith("half"):
        return timedelta(minutes=30)
    total = 0
    for number, half1, unit, half2 in re.findall(rf"({_NUM})( and a half)? ({_UNIT})( and a half)?", span):
        total += (_number(number) + (0.5 if half1 or half2 else 0)) * _SECONDS[unit[0]]
    return timedelta(seconds=total)


class _Text:
    """The sentence, with each time phrase cut out as it is understood; what is left is the task."""
    def __init__(self, text):
        self.text = text

    def take(self, pattern):
        m = re.search(pattern, self.text)
        if m:
            self.text = f"{self.text[:m.start()]} {self.text[m.end():]}"
        return m


def _clean(text):
    text = re.sub(r"\s+", " ", (text or "").lower().strip()).strip(" .!?")
    text = re.sub(r"\b([ap])\.? ?m\b\.?", r"\1m", text)
    text = re.sub(r"(\d)([ap]m)\b", r"\1 \2", text)
    text = re.sub(r"\b(\d{1,2})[. ](\d{2}) ([ap]m)\b", r"\1:\2 \3", text)
    return re.sub(r" ?o'?clock\b", "", text)


def _task(text):
    text = re.sub(r"\b(?:every ?day|daily)\b", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,.")
    text = re.sub(r"^(?:(?:hey|ok|okay|jarvis|please|can you|could you|will you)[, ]+)+", "", text)
    wake = re.match(r"wake me(?: up)?\b", text)
    text = re.sub(r"^(?:wake me(?: up)?|(?:remind|alert|notify) me|(?:(?:set|create|add|make|put|new|schedule) )?(?:up )?"
                  r"(?:an? |the |my |new )*(?:reminder|alarm|timer|alert)|(?:add|schedule|create|put|set up|set)\b(?: an?\b)?"
                  r"(?: (?:calendar )?event\b)?)\s*", "", text)
    for _ in range(3):
        text = re.sub(r"^(?:to|about|that|for|of|saying|called|on|at|in|by)(?: |$)", "", text)
        text = re.sub(r"(?:^| )(?:to|about|that|for|on|at|in|by|from|and|please)$", "", text)
        text = re.sub(r" (?:to|on|in) (?:my |the )?calendar$", "", text).strip(" ,.")
    return text or ("wake up" if wake else "")


def _clock(t, part, is_alarm):
    """(hour, minute, certain) or None. `certain` is False when am/pm was not said."""
    lead = r"\b(?:(?:at|by|around|for) )?"
    if m := t.take(lead + rf"(half past|quarter past|quarter to) ({_HOUR})(?: ([ap]m))?\b"):
        hour, minute, ampm = int(_number(m[2])), {"half past": 30, "quarter past": 15, "quarter to": -15}[m[1]], m[3]
        if minute < 0:
            hour, minute = (hour - 1) or 12, 45
    elif m := (t.take(lead + r"(\d{1,2}):(\d{2})(?: ([ap]m))?\b") or t.take(lead + rf"({_HOUR})() ([ap]m)\b")):
        hour, minute, ampm = int(_number(m[1])), int(m[2] or 0), m[3]
    elif m := (t.take(r"\b(?:at|by|around) (\d{1,2})\b(?![:%.]?\d)") or
               t.take(rf"\b(?:at|by|around) ({_HOUR})(?=$| (?:to|today|tomorrow|tonight|in the|on)\b)") or
               (is_alarm and t.take(r"\bfor (\d{1,2})\b"))):
        hour, minute, ampm = int(_number(m[1])), 0, None
    else:
        return None
    if hour > 23 or minute > 59:
        return None
    if ampm:
        return hour % 12 + (12 if ampm == "pm" else 0), minute, True
    if hour > 12 or hour == 0:
        return hour, minute, True
    if part == "morning":
        return hour % 12, minute, True
    if part in ("afternoon", "evening", "noon"):
        return hour % 12 + 12, minute, True
    if part in ("night", "tonight"):
        return (0 if hour == 12 else hour + 12 if hour >= 5 else hour), minute, True
    return hour, minute, False


def parse(text, now=None):
    now = (now or datetime.now()).replace(microsecond=0)
    t = _Text(_clean(text))
    is_alarm = bool(re.search(r"\b(?:alarm|timer|wake me|reminder)\b", t.text))

    # --- "in 20 minutes", "20 minutes from now", "a 20 minute timer"
    length = None
    m = t.take(rf"\b(?:in|after) ({_SPAN})(?: from now)?\b") or t.take(rf"\b({_SPAN}) (?:from now|later)\b") or \
        t.take(rf"\b({_SPAN})(?= (?:timer|alarm|reminder|alert)\b)") or \
        (is_alarm and t.take(rf"\bfor ({_SPAN})\b"))
    if m:
        length = _length(m[1])
        if not re.search(r"day|week", m[1]):
            return now + length, _task(t.text)

    # --- which day
    day, weekday, yearly = None, False, False
    if length:
        day = (now + length).date()
    elif t.take(r"\b(?:the )?day after tomorrow\b"):
        day = now.date() + timedelta(days=2)
    elif m := t.take(r"\btomorrow(?:'s)?(?: (morning|afternoon|evening|night))?\b"):
        day = now.date() + timedelta(days=1)
        t.text += f" in the {m[1]}" if m[1] else ""
    elif t.take(r"\btoday\b"):
        day = now.date()
    elif t.take(r"\bnext week\b"):
        day = now.date() + timedelta(days=7)
    elif m := t.take(rf"\b(?:on |this |next |coming )*({'|'.join(_DAYS)})(?: (morning|afternoon|evening|night))?\b"):
        day = now.date() + timedelta(days=(_DAYS.index(m[1]) - now.weekday()) % 7)
        weekday = True
        t.text += f" in the {m[2]}" if m[2] else ""
    else:
        m = t.take(rf"\b(?:on )?(?:the )?(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? {_MONTH}\b")
        d, month = (m[1], m[2]) if m else (None, None)
        if not m and (m := t.take(rf"\b(?:on )?{_MONTH} (?:the )?(\d{{1,2}})(?:st|nd|rd|th)?\b(?!:)")):
            month, d = m[1], m[2]
        if m:
            try:
                day, yearly = datetime(now.year, _MONTHS.index(month) + 1, int(d)).date(), True
            except ValueError:
                return None, _task(t.text)

    # --- part of the day, then the clock time
    m = t.take(r"\b(?:in the|this|at) (morning|afternoon|evening|night|noon|midnight)\b") or t.take(r"\b(tonight)\b")
    part = m[1] if m else None
    clock = _clock(t, part, is_alarm)
    task = _task(t.text)

    if clock is None and part is None:
        if length:
            return now + length, task
        if day is None or day == now.date() and not weekday:
            return None, task
        clock = (9, 0, True)
    elif clock is None:
        clock = (_PARTS[part], 0, True)
        if part == "tonight" and now.hour >= 20:
            return now + timedelta(hours=1), task
    hour, minute, certain = clock

    small_hours = part in ("night", "tonight", "midnight") and hour < 5 and now.hour >= 5
    def on(date, h):
        return datetime(date.year, date.month, date.day, h, minute) + timedelta(days=1 if small_hours else 0)

    if not certain:
        if day is None or day == now.date():        # "at 7": whichever 7 comes next
            options = [on(now.date() + timedelta(days=extra), h) for extra in ((0, 1) if day is None else (0,))
                       for h in (hour % 12, hour % 12 + 12)]
            upcoming = [o for o in options if o > now]
            if upcoming:
                return upcoming[0], task
            hour = hour % 12 + 12
        else:                                       # "tomorrow at 7" is the morning, "friday at 3" is not
            hour = hour if 7 <= hour <= 11 else hour % 12 + 12
    when = on(day or now.date(), hour)
    if when <= now:
        if weekday:
            when += timedelta(days=7)
        elif yearly:
            try:
                when = when.replace(year=when.year + 1)
            except ValueError:
                return None, task
        elif day is None and part != "tonight":
            when += timedelta(days=1)
    return when, task


def describe(when, now=None):
    """Say a time the way a person would: 'in 5 minutes', 'tomorrow at 9 AM', 'on Friday 8 January at 5 PM'."""
    now = now or datetime.now()
    seconds = (when - now).total_seconds()
    if 0 <= seconds < 90:
        return f"in {round(seconds)} seconds" if round(seconds) < 60 else "in 1 minute"
    if 0 <= seconds < 3570:
        return f"in {round(seconds / 60)} minutes"
    clock = when.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    days = (when.date() - now.date()).days
    if days in (0, 1, -1):
        return f"{ {0: 'today', 1: 'tomorrow', -1: 'yesterday'}[days]} at {clock}"
    return f"on {when:%A} {when.day} {when:%B} at {clock}"
