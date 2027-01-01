"""
What the panel and control centre can ask for. Each function here is callable from the web pages by name and only reads or
changes things through JARVIS's existing modules. Runs on a small thread pool, never on the window thread.
"""

import os
import webbrowser
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORTS = os.path.join(HERE, "reports")


class Problem(Exception):
    """Something to show the user in plain words"""


def _when(text):
    import when
    moment, task, *_ = when.parse(text)
    return moment, task


class Services:
    def __init__(self, app):
        self.app = app

    def call(self, name, args):
        if name.startswith("_") or name == "call" or not callable(getattr(Services, name, None)):
            raise Problem(f"Unknown action: {name}")
        return getattr(self, name)(**args)

    # ---------------------------------------------------------------- conversation
    def state(self):
        return self.app.snapshot()

    def send(self, text):
        text = str(text).strip()[:4000]
        if text:
            self.app.ui("wake_quietly")
            self.app.brain.send(text)

    def cancel(self, which=""):
        self.app.brain.cancel(which)

    def ui(self, name, value=None):
        """Window actions: talk, sleep, wake, close_panel, centre, panel, pick_file, trick, quit"""
        if name not in ("talk", "talk_end", "sleep", "wake", "close_panel", "centre", "panel", "pick_file", "trick", "quit", "home"):
            raise Problem("Unknown action")
        self.app.ui(name, value)

    def chat(self, search="", limit=80):
        import long_memory
        return long_memory.chat(min(int(limit), 500), str(search))

    def clear_chat(self):
        import long_memory
        long_memory.clear_chat()

    # ---------------------------------------------------------------- memory
    def memories(self):
        import long_memory
        return long_memory.all_memories()

    def add_memory(self, text):
        import long_memory
        if not long_memory.remember(str(text)):
            raise Problem("I don't save passwords, card numbers or codes. Keep those in a password manager.")

    def forget(self, id):
        import long_memory
        long_memory.forget(id)

    # ---------------------------------------------------------------- research reports
    def reports(self):
        if not os.path.isdir(REPORTS):
            return []
        found = []
        for name in os.listdir(REPORTS):
            path = os.path.join(REPORTS, name)
            if name.endswith((".md", ".txt")) and os.path.isfile(path):
                with open(path, encoding="utf-8", errors="replace") as f:
                    title = f.readline().strip("# \n") or name
                found.append({"name": name, "title": title, "at": os.path.getmtime(path)})
        return sorted(found, key=lambda r: -r["at"])[:100]

    def report(self, name):
        if name not in os.listdir(REPORTS):
            raise Problem("That report isn't there any more.")
        with open(os.path.join(REPORTS, name), encoding="utf-8", errors="replace") as f:
            return f.read()

    def open_link(self, url):
        if not str(url).startswith(("https://", "http://")):
            raise Problem("That isn't a web link.")
        webbrowser.open(url)

    # ---------------------------------------------------------------- tasks, calendar, alerts
    def agenda(self):
        from alerts_manager import alerts_manager
        from calendar_manager import calendar_manager
        from todo_manager import todo_manager
        return {"tasks": [{"n": n, "text": t.get("task") or t.get("title", ""), "priority": t.get("priority", "")}
                          for n, t in enumerate(todo_manager.todos["tasks"], 1)],
                "events": [{"title": e["title"], "at": when.isoformat(), "kind": e.get("kind", "event")}
                           for when, e in calendar_manager.upcoming()],
                "alerts": [{"id": a["id"], "title": a["title"], "at": a.get("trigger_time", ""), "details": a.get("details", "")}
                           for a in alerts_manager.alerts if not a.get("triggered")]}

    def add_task(self, text):
        from todo_manager import todo_manager
        if not str(text).strip():
            raise Problem("Type a task first.")
        todo_manager.add_task(str(text).strip())

    def finish_task(self, n):
        from todo_manager import todo_manager
        todo_manager.complete_task(int(n))

    def delete_task(self, n):
        from todo_manager import todo_manager
        todo_manager.delete_task(int(n))

    def add_reminder(self, text, kind="reminder"):
        """'call mum tomorrow at 6' - the same time reading as by voice"""
        from calendar_manager import calendar_manager
        moment, task = _when(str(text))
        if not moment:
            raise Problem("When? Add a time, like “tomorrow at 6 pm” or “in 20 minutes”.")
        (calendar_manager.add_event if kind == "event" else calendar_manager.add_reminder)(task or str(text), moment)

    def cancel_event(self, title, at):
        from calendar_manager import calendar_manager
        calendar_manager.events["events"] = [e for when, e in _dated(calendar_manager) if not (e["title"] == title and when == at)]
        calendar_manager.save_events()

    def delete_alert(self, id):
        from alerts_manager import alerts_manager
        alerts_manager.delete_alert(int(id))

    # ---------------------------------------------------------------- creator work
    def studio(self):
        import clip_plan
        import instagram_publisher
        import job_status
        from db import connect
        plan = clip_plan.load_plan()
        day = clip_plan.day_number(plan)
        today = datetime.now().date()
        start = datetime.fromisoformat(plan["start"]).date()
        posted = {post["day_date"] for post in clip_plan._posts()}
        dates = [(start + timedelta(days=n)).isoformat() for n in range(int(plan["days"]))]
        days = [{"day": n, "date": date, "posted": date in posted} for n, date in enumerate(dates, 1)]
        with connect() as c:
            clips = [dict(r) for r in c.execute("SELECT * FROM uploads ORDER BY rowid DESC LIMIT 12")]
        try:
            instagram = instagram_publisher.queue_status()
        except Exception:
            instagram = "not set up"
        return {"plan": {"name": plan["name"], "day": day, "total": int(plan["days"]), "days": days, "today": today.isoformat(),
                         "publish": "public at " + datetime.strptime(plan["publish_time"], "%H:%M").strftime("%I:%M %p").lstrip("0")
                         if clip_plan.publish_at(plan) else "public right away"},
                "uploads": clips, "instagram": instagram, "job": job_status.snapshot()}

    # ---------------------------------------------------------------- automation
    def workflows(self):
        from workflow_manager import workflow_manager
        return [{"name": name, "description": w.get("description", ""), "commands": w["commands"]}
                for name, w in workflow_manager.workflows.items()]

    def save_workflow(self, name, commands):
        from workflow_manager import workflow_manager
        name, commands = "_".join(str(name).lower().split()), [c.strip() for c in commands if c.strip()]
        if not name or not commands:
            raise Problem("Give it a name and at least one command.")
        ok, message = workflow_manager.create_workflow(name, commands)
        if not ok:
            raise Problem(f"{message}. Delete it first, or use another name.")

    def delete_workflow(self, name):
        from workflow_manager import workflow_manager
        workflow_manager.workflows.pop(name, None)
        workflow_manager.save_workflows()

    def run_workflow(self, name):
        """Each step goes through the same queue as a spoken command"""
        from workflow_manager import workflow_manager
        for command in workflow_manager.workflows[name]["commands"]:
            self.send(command)

    # ---------------------------------------------------------------- this PC
    def system(self):
        import psutil
        memory, disk, battery = psutil.virtual_memory(), psutil.disk_usage(os.path.expanduser("~")), psutil.sensors_battery()
        return {"cpu": psutil.cpu_percent(0.3), "memory": memory.percent, "memory_used": memory.used / 2**30,
                "memory_total": memory.total / 2**30, "disk": disk.percent, "disk_free": disk.free / 2**30,
                "battery": battery and {"percent": battery.percent, "plugged": battery.power_plugged}}

    def apps(self):
        """Memory per program (several processes of one program are added up). Slower, so it has its own call."""
        import psutil
        apps = {}
        for p in psutil.process_iter(["name", "memory_info"]):
            if p.info["memory_info"]:
                apps[p.info["name"]] = apps.get(p.info["name"], 0) + p.info["memory_info"].rss
        apps.pop("MemCompression", None)
        return [{"name": n.removesuffix(".exe"), "gb": size / 2**30} for n, size in sorted(apps.items(), key=lambda a: -a[1])[:8]]

    # ---------------------------------------------------------------- settings
    def settings(self):
        import screen_reader
        values = dict(self.app.settings)
        values["private_windows"] = screen_reader.PRIVATE
        return {"values": values, "voices": self.app.voices(), "keys": self.app.keys_status(), "starts_with_windows": _starts_with_windows()}

    def set(self, key, value):
        from companion import settings
        if key not in settings.DEFAULTS:
            raise Problem("Unknown setting")
        if key.startswith("key_"):
            from companion.hotkeys import parse
            if not parse(str(value)):
                raise Problem("Use Ctrl, Alt or Win with one more key, for example ctrl+alt+j.")
        value = settings.clean(key, value)
        if value is None:
            raise Problem("That value doesn't work here.")
        if key == "ai":
            import ai
            if trouble := ai.use(value):
                raise Problem(trouble)
        self.app.change(key, value)

    def test_voice(self):
        self.app.ui("say_hello")

    def start_with_windows(self, on):
        _set_start_with_windows(bool(on))


def _dated(manager):
    from calendar_manager import _time_of
    return [((t := _time_of(e)) and t.isoformat() or "", e) for e in manager.events["events"]]


# "Start with Windows" is a shortcut in the Startup folder. Off unless you turn it on in settings.
def _startup_link():
    return os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs\Startup\JARVIS.lnk")


def _starts_with_windows():
    return os.path.exists(_startup_link())


def _set_start_with_windows(on):
    if not on:
        if _starts_with_windows():
            os.remove(_startup_link())
        return
    import sys
    import pythoncom
    from win32com.client import Dispatch
    pythoncom.CoInitialize()
    link = Dispatch("WScript.Shell").CreateShortcut(_startup_link())
    link.TargetPath = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    link.Arguments = f'"{os.path.join(HERE, "JARVIS.pyw")}"'
    link.WorkingDirectory = HERE
    link.IconLocation = os.path.join(HERE, "companion", "icon.ico")
    link.Save()
