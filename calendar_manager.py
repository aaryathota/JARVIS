"""
JARVIS Calendar Manager - events and reminders, saved on disk so they survive a restart.

Reminders go off while JARVIS is open. One that came due while it was closed is read out the next time it opens.
"""

import json
import os
import re
import threading
import time
from datetime import datetime, timedelta

from when import describe

CALENDAR_FILE = 'calendar_events.json'


def _time_of(event):
    try:
        return datetime.fromisoformat(event['time'])
    except (KeyError, TypeError, ValueError):
        return None                  # events from older versions have "Soon" here


class CalendarManager:
    def __init__(self):
        self.lock = threading.RLock()
        self.events = self.load_events()
        threading.Thread(target=self._monitor_reminders, daemon=True).start()

    def load_events(self):
        if os.path.exists(CALENDAR_FILE):
            try:
                with open(CALENDAR_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except (OSError, ValueError) as e:
                print(f"[CALENDAR] Could not read {CALENDAR_FILE}: {e}")
        return {'events': []}

    def save_events(self):
        with open(CALENDAR_FILE, 'w', encoding='utf-8') as f:
            json.dump(self.events, f, indent=2)

    def _add(self, title, when, kind):
        with self.lock:
            self.events['events'].append({
                'title': title, 'time': when.isoformat(), 'description': '', 'kind': kind,
                'created': datetime.now().isoformat(), 'reminder_sent': False})
            self.save_events()

    def add_event(self, title, when):
        self._add(title, when, 'event')
        return f"Added to your calendar: {title}, {describe(when)}."

    def add_reminder(self, task, when):
        self._add(task or "your reminder", when, 'reminder')
        return f"Okay, I'll remind you {describe(when)}{' to ' + task if task else ''}."

    def upcoming(self, days=None, kind=None):
        """Events that have not happened yet, soonest first"""
        until = datetime.now() + timedelta(days=days) if days else datetime.max
        found = [(when, e) for e in self.events['events'] if not e.get('reminder_sent')
                 and (when := _time_of(e)) and when <= until and (kind is None or e.get('kind') == kind)]
        return sorted(found, key=lambda pair: pair[0])

    def list_events(self, days=7):
        """Show upcoming events"""
        found = self.upcoming(days)
        undated = [e['title'] for e in self.events['events'] if _time_of(e) is None]
        if not found and not undated:
            return f"Nothing on your calendar for the next {days} days."
        lines = [f"{e['title']}, {describe(when)}." for when, e in found]
        lines += [f"{title}, with no time set." for title in undated]
        return "\n".join(lines)

    def list_reminders(self):
        found = self.upcoming(kind='reminder')
        if not found:
            return "You have no reminders set."
        return f"You have {len(found)} reminder{'s' if len(found) > 1 else ''}.\n" + \
            "\n".join(f"{e['title']}, {describe(when)}." for when, e in found)

    def cancel_reminders(self, about=""):
        """Cancel the reminders whose text contains every word of `about`; with one reminder set, just that one"""
        with self.lock:
            found = [e for _, e in self.upcoming(kind='reminder')]
            if not found:
                return "You have no reminders set."
            words = re.findall(r"\w+", about.lower())
            if words and words != ["all"]:
                found = [e for e in found if all(w in e['title'].lower() for w in words)]
                if not found:
                    return f"I couldn't find a reminder about {about}."
            elif len(found) > 1 and not words:
                return "Which one? Say cancel the reminder about, and then what it's for. Or cancel all reminders."
            self.events['events'] = [e for e in self.events['events'] if not any(e is x for x in found)]
            self.save_events()
        return f"Cancelled: {', '.join(e['title'] for e in found)}."

    def _monitor_reminders(self):
        """Background thread that checks for due reminders while JARVIS is open"""
        while True:
            try:
                self.check_due()
            except Exception as e:
                print(f"[REMINDER ERROR] {e}")
            time.sleep(2)

    def check_due(self, now=None):
        now = now or datetime.now()
        with self.lock:
            due = [(when, e) for when, e in self.upcoming() if when <= now]
            for _, event in due:
                event['reminder_sent'] = True
            if due:
                self.save_events()
        for when, event in due:
            self._trigger_reminder(event['title'], when, late=now - when > timedelta(minutes=2))

    def _trigger_reminder(self, title, when, late=False):
        """Windows notification, a beep, and JARVIS says it"""
        title = re.sub(r"^Reminder: ", "", title)
        message = f"You missed a reminder from {describe(when).removeprefix('on ')}: {title}" if late \
            else f"Reminder: {title}"
        print(f"\n🔔 {message}\n")

        try:
            from win10toast import ToastNotifier
            ToastNotifier().show_toast(title="JARVIS REMINDER", msg=message, duration=10, threaded=True)
        except Exception as e:
            print(f"[REMINDER] No Windows notification: {type(e).__name__}")
        try:
            import winsound
            winsound.Beep(1000, 500)
            time.sleep(0.2)
            winsound.Beep(1000, 500)
        except Exception:
            pass                     # no sound device; it is still spoken and on screen
        from utils import speak
        speak(message)


calendar_manager = CalendarManager()
