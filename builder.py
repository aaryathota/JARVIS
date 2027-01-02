"""
"Start a project called Smart Search in my downloads folder": Claude writes it, file by file, and JARVIS makes it run.

Claude Code can read and write files in the project's own folder and nothing else: no commands, no internet. JARVIS checks
the code, asks you once, and then installs what it needs into the project's own .venv, runs its test and starts it. What goes
wrong is sent back to Claude to fix.
"""

import json
import os
import queue
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import datetime

from dotenv import dotenv_values

import agent
import ai
import checker
import control
import conversation_memory
import db
import hands
import jarvis_events
import tasks

HERE = os.path.dirname(os.path.abspath(__file__))
MADE = os.path.join(HERE, "generated_projects")
SECONDS = 1500                                        # one round of writing may take this long
_one = threading.Lock()                               # one project at a time
_servers = {}                                         # folder: the web app running from it
_PACKAGE = re.compile(r"[A-Za-z0-9][\w.-]*(?:\[[\w, .-]+\])?\s*(?:(?:[=<>~!]=|[<>])\s*[\w.*]+\s*,?\s*)*")
_FIX = r"add|change|make|fix|remove|delete|update|improve|redesign|put|rename|replace|finish|continue|debug|repair|edit|modify|give"
_MINE = r"(?:my|the|that|this|your)(?: last| latest| new)? (?:project|app|program)"

_RULES = f"""You build complete small software projects for the user of JARVIS, a voice assistant on their Windows 11 PC with Python {sys.version_info[0]}.{sys.version_info[1]}.
The current folder is the project's own. You can only read and write files in it; use paths relative to it and leave .venv alone. You can't run anything: JARVIS installs, tests and starts
the project after you, and sends you what went wrong.

Build the whole thing so that it works: no placeholders, no TODOs, nothing for the user to fill in first. Decide for yourself what they left open. Their words come from speech recognition,
so a wrong word can be one that sounds alike ("streamlet" is Streamlit). Do what they asked, simply and well, with a clear and good-looking interface, and nothing they didn't ask for.

The layout JARVIS expects:
- Python: it starts with main.py, or with app.py if it is a Streamlit app. requirements.txt has one PyPI package per line, with an optional version, and only well-known packages that have
  ready-made Windows wheels; leave the file out if there are none. Nothing that has to be installed apart from pip. If main.py is a web server, it listens on 127.0.0.1 only and opens the browser itself.
- Every Python project also has check.py: a quick test of the real code with small made-up data in a temporary folder. It ends by itself within a minute, opens no window, needs no internet, never
  touches the user's files, and exits with an error if something is broken. For Streamlit, also run the page with streamlit.testing.v1.AppTest and fail on any exception.
- A website that needs no server: index.html with its own .css and .js files beside it, plain HTML, CSS and JavaScript, no packages.
- README.md: what it is and how to use it, short.
- The user's own files (documents to search and the like) go in a folder inside the project, which the program makes if it is missing. Never delete or change anything outside the project.

When you are done, answer with one to three short, plain sentences that are read aloud: what it does and how to use it. No Markdown, no file lists, and don't say you tested it."""


def _projects():
    """The projects he built that are still there, newest first: [(name, folder)]"""
    with db.connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS projects (folder TEXT PRIMARY KEY, name TEXT NOT NULL, made TEXT NOT NULL)")
        rows = c.execute("SELECT name, folder FROM projects ORDER BY made DESC").fetchall()
    return [(r["name"], r["folder"]) for r in rows if os.path.isdir(r["folder"])]


def _keep(name, folder):
    _projects()
    with db.connect() as c:
        c.execute("INSERT OR REPLACE INTO projects VALUES (?, ?, ?)", (folder, name, datetime.now().isoformat()))


def _new_folder(name, command):
    """A fresh folder where they want it; never one that exists"""
    place = re.search(r"\b(?:in|into|inside|to|on)(?: my| the)? (downloads?|documents?|desktop)\b", command, re.I)
    parent = os.path.join(os.path.expanduser("~"), {"do": "Documents", "de": "Desktop"}[place[1][:2].lower()] if place[1][:3].lower() != "dow" else "Downloads") if place else MADE
    folder, number = os.path.join(parent, name), 2
    while os.path.exists(folder):
        folder, number = os.path.join(parent, f"{name} {number}"), number + 1
    os.makedirs(folder)
    return folder


def _talk():
    """What was said before the order: "pick one and start building" means that"""
    said = []
    for past in conversation_memory.get_memory().history[-12:]:
        try:
            recent = (datetime.now() - datetime.fromisoformat(past["timestamp"])).total_seconds() < 3600
        except (KeyError, ValueError):
            recent = False
        if recent:
            said.append(f"User: {past.get('user', '')[:600]}\nJARVIS: {past.get('response', '')[:800]}")
    return "\n".join(said)


def _start_claude(folder):
    command = [ai._claude_program(), "-p", "--safe-mode", "--tools", "Read,Write,Edit,Glob,Grep", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
               "--setting-sources", "", "--permission-mode", "acceptEdits", "--model", ai.CLAUDE_MODEL, "--effort", "medium", "--system-prompt", _RULES,
               "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
    return subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **{**ai._claude_settings(), "cwd": folder})


def _turn(process, lines, message):
    """Claude works on one message; its closing words, or None"""
    process.stdin.write(ai._message(message))
    process.stdin.flush()
    printed, until = [], time.monotonic() + SECONDS
    while time.monotonic() < until:
        if control.is_cancelled():
            raise control.Cancelled
        try:
            line = lines.get(timeout=.1)
        except queue.Empty:
            continue
        if line is None:
            break
        data = json.loads(line) if line.startswith("{") else {}
        if data.get("type") == "assistant":
            for block in data["message"]["content"]:
                if block.get("type") == "tool_use" and block["name"] in ("Write", "Edit"):
                    tasks.step("project_starter", f"{'Writing' if block['name'] == 'Write' else 'Changing'} {os.path.basename(str(block['input'].get('file_path', 'a file')))}")
        elif data.get("type") in ("result", "rate_limit_event"):
            printed.append(line)
            if data["type"] == "result":
                return ai._outcome("".join(printed))
    ai.problem = ai.problem or "it stopped or took too long"
    return None


def _clean_env():
    """The project gets none of JARVIS's keys and passwords"""
    secret = {k.upper() for k in dotenv_values(os.path.join(HERE, ".env"))}
    return {**{k: v for k, v in os.environ.items() if k.upper() not in secret and not re.search(r"KEY|TOKEN|SECRET|PASSWORD|^ANTHROPIC|^CLAUDE|^PYTHON|^VIRTUAL_ENV|^QT", k, re.I)}, "PYTHONUTF8": "1"}


def _do(command, folder, seconds):
    """Run it to its end: what it printed if it failed, else ''"""
    with tempfile.TemporaryFile() as printed:
        process = subprocess.Popen(command, cwd=folder, env=_clean_env(), stdin=subprocess.DEVNULL, stdout=printed, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        until = time.monotonic() + seconds
        try:
            while process.poll() is None and time.monotonic() < until:
                if control.is_cancelled():
                    raise control.Cancelled
                time.sleep(.1)
        finally:
            late = process.poll() is None
            if late:
                agent._end(process)
        printed.seek(0)
        text = printed.read().decode("utf-8", "replace")[-4000:]
    return f"It did not end within {seconds} seconds.\n{text}" if late else "" if process.returncode == 0 else text or f"It ended with code {process.returncode}."


def _packages(folder):
    """(the lines of requirements.txt, what is wrong with them)"""
    path = os.path.join(folder, "requirements.txt")
    if not os.path.isfile(path):
        return [], ""
    with open(path, encoding="utf-8") as f:
        lines = [line for raw in f if (line := raw.split("#")[0].strip())]
    wrong = [line for line in lines if not _PACKAGE.fullmatch(line)]            # no addresses, options or local paths
    return lines, f"requirements.txt may only have package names and versions, not: {wrong[0]}" if wrong else ""


def _broken(folder):
    """What is wrong with the files as they are, without running anything"""
    python = [os.path.join(d, f) for d, inside, files in os.walk(folder) if not inside.__setitem__(slice(None), [i for i in inside if not i.startswith((".", "__"))]) for f in files if f.endswith(".py")]
    for path in python:
        try:
            with open(path, "rb") as f:
                compile(f.read(), os.path.relpath(path, folder), "exec")
        except (SyntaxError, ValueError) as e:
            return f"{os.path.relpath(path, folder)}: {e}"
    if python:
        missing = [] if _start_file(folder) else ["main.py or app.py"]
        return f"{missing[0]} is missing" if missing else _packages(folder)[1]
    return checker.broken_site(os.path.join(folder, "index.html"))


def _start_file(folder):
    return next((f for f in ("app.py", "main.py", "index.html") if os.path.isfile(os.path.join(folder, f))), "")


def _make_run(name, folder, agreed, test=True):
    """Install, test and start it. '' if it runs, what went wrong, or None if you said no"""
    start = _start_file(folder)
    if start == "index.html":
        webbrowser.open("file:///" + os.path.join(folder, start).replace("\\", "/").replace(" ", "%20"))
        return ""
    packages, wrong = _packages(folder)
    if wrong:
        return wrong
    marker, python = os.path.join(folder, ".venv", "installed.txt"), os.path.join(folder, ".venv", "Scripts", "python.exe")
    installed = open(marker, encoding="utf-8").read() if os.path.isfile(marker) else None
    new = [p for p in packages if p not in agreed] if installed != "\n".join(packages) else []
    if (new or test) and not (agreed and not new):
        if not hands._allowed(f"{name} is written. " + (f"Install {', '.join(new)} from the internet into its folder, then test and start it?" if new else "Test and start it?")):
            return None
        agreed.update(new or ["yes"])
    if installed != "\n".join(packages):
        tasks.step("project_starter", "Installing what it needs")
        if not os.path.isfile(python) and (wrong := _do([os.path.join(sys.base_prefix, "python.exe"), "-m", "venv", ".venv"], folder, 180)):
            return wrong
        # ready-made wheels only: building a package from source would run its code during the install
        if packages and (wrong := _do([python, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "-q", "--only-binary", ":all:", *packages], folder, 900)):
            return "Installing the packages failed:\n" + wrong
        with open(marker, "w", encoding="utf-8") as f:
            f.write("\n".join(packages))
    if test and os.path.isfile(os.path.join(folder, "check.py")):
        tasks.step("check", "Testing it")
        if wrong := _do([python, "check.py"], folder, 120):
            return "check.py failed:\n" + wrong
    tasks.step("project_starter", "Starting it")
    if start == "main.py":
        subprocess.Popen(["cmd.exe", "/k", r".venv\Scripts\python.exe main.py"], cwd=folder, env=_clean_env(), creationflags=subprocess.CREATE_NEW_CONSOLE)
        return ""
    _stop(folder)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    log = os.path.join(folder, ".venv", "app.log")
    with open(log, "wb") as out:
        process = _servers[folder] = subprocess.Popen([python, "-m", "streamlit", "run", "app.py", "--server.port", str(port), "--server.address", "127.0.0.1", "--server.headless", "true",
                                                       "--browser.gatherUsageStats", "false"], cwd=folder, env=_clean_env(), stdin=subprocess.DEVNULL, stdout=out, stderr=out, creationflags=subprocess.CREATE_NO_WINDOW)
    until = time.monotonic() + 60
    while process.poll() is None and time.monotonic() < until:
        if control.is_cancelled():
            _stop(folder)
            raise control.Cancelled
        with socket.socket() as s:
            s.settimeout(.3)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                webbrowser.open(f"http://127.0.0.1:{port}")
                return ""
        time.sleep(.2)
    _stop(folder)
    with open(log, encoding="utf-8", errors="replace") as f:
        return "app.py did not start:\n" + f.read()[-3000:]


def _stop(folder):
    process = _servers.pop(folder, None)
    if process:
        agent._end(process)
    return bool(process)


def build(command, say, name="", folder=""):
    """Write a new project, or change the one in `folder`, and make it run. False if Claude isn't there."""
    if why := agent.no_claude("To build that"):
        say(why)
        return False
    if not _one.acquire(blocking=False):
        say("I'm still building another project. Say stop, or wait until it's done.")
        return True
    process, lines, changing = None, queue.Queue(), bool(folder)
    try:
        jarvis_events.emit("intent", name="project_starter")
        name = re.sub(r"[^\w -]", "", name).strip()[:40].title() or "New Project"
        folder = folder or _new_folder(name, command)
        process = _start_claude(folder)

        def read():
            for line in process.stdout:
                lines.put(line)
            lines.put(None)
        threading.Thread(target=read, name="builder reader", daemon=True).start()
        say(f"On it. I'm {'changing' if changing else 'building'} {name}. That takes a few minutes, and I'll tell you when it's ready.")
        talk, agreed = _talk(), set()
        answer = _turn(process, lines, (f"Change the project in this folder. Look at its files first. The user said: {command}" if changing else f"Build this project: {name}. The user's order: {command}")
                       + (f"\n\nWhat was said before it, for what they mean (older or other topics in it don't matter):\n{talk}" if talk else ""))
        if not answer or not _start_file(folder):
            say(f"I couldn't build {name}: {ai.problem or 'nothing usable came back'}.")
            return True
        _keep(name, folder)
        where = f"in your {os.path.basename(os.path.dirname(folder))} folder" if os.path.dirname(folder) != MADE else "in my projects folder"
        for left in (3, 2, 1, 0):
            wrong = _broken(folder) or _make_run(name, folder, agreed)
            if not wrong:
                break
            print(f"[BUILD] {wrong[-600:]}")
            if left:
                tasks.step("project_starter", "Fixing a problem")
                answer = _turn(process, lines, f"JARVIS tried it on the user's PC and this went wrong. Find the real cause and fix it:\n{wrong}\n\nThen answer as before, for the user.") or answer
        if wrong:
            say(f"{name} is {where}, but it doesn't run yet. The last problem was: {wrong.strip().splitlines()[-1][:160]}. Say: fix the project, and I'll try again.")
        elif wrong is None:
            say(f"{name} is written and {where}, but not tested. Say: run the project, when you want it.")
        else:
            say(f"{name} is ready and open. {answer} It's {where}.")
        return True
    except (OSError, ValueError) as e:
        print(f"[BUILD] {type(e).__name__}: {str(e)[:300]}")
        say("Something broke while I was building that. The log has the details.")
        return True
    finally:
        if process:
            agent._end(process)
        if folder and os.path.isdir(folder) and not os.listdir(folder):
            os.rmdir(folder)                          # stopped before the first file
        _one.release()


def handle(c, say):
    """"run my project", "stop the project", "add a dark mode to the project", "fix Smart Search" """
    c = re.sub(r"^(?:(?:hey|ok|okay|jarvis|please|now|and|can you|could you)[, ]+)+|[.!?]+$", "", c.strip(), flags=re.I)
    if not re.match(rf"(?:run|start|open|launch|stop|close|quit|{_FIX})\b", c, re.I) or not (projects := _projects()):
        return False
    # a name of one word ("Notes") is too ordinary by itself
    found = next((p for p in projects if re.search(rf"\b{re.escape(p[0])}\b" + ("" if " " in p[0] else r" (?:project|app|program)\b"), c, re.I)), None)
    if not found and not re.search(rf"\b{_MINE}\b", c, re.I):
        return False
    name, folder = found or projects[0]
    what = rf"(?:{_MINE}|(?:the |my )?{re.escape(name)}(?: project| app)?)(?: again| now| please)*"
    if re.fullmatch(rf"(?:stop|close|quit) {what}", c, re.I):
        say(f"I stopped {name}." if _stop(folder) else f"{name} isn't running from here. If it has its own window, close that.")
        return True
    if re.fullmatch(rf"(?:run|start|open|launch) {what}", c, re.I):
        wrong = _make_run(name, folder, set(), test=False)
        say(f"{name} is open." if wrong == "" else "Okay, I left it." if wrong is None else f"{name} didn't start: {wrong.strip().splitlines()[-1][:160]}. Say: fix the project.")
        return True
    if re.match(rf"(?:{_FIX})\b", c, re.I) and not re.match(r"(?:delete|remove|rename|make|add|update) " + what + r"$", c, re.I):
        return build(c, say, name, folder) or True
    return False
