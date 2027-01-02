"""
Opens the JARVIS desktop robot, without a terminal. If he is already open, this wakes him or puts him to sleep, which
is how the Ctrl+Alt+J desktop shortcut works. Terminal version: python main.py
"""

import faulthandler
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)

own = os.path.join(HERE, ".venv", "Scripts", "pythonw.exe")          # his own packages, inside this folder (see README)
if os.path.exists(own) and not os.path.normcase(sys.prefix).startswith(os.path.normcase(HERE)):
    import subprocess
    subprocess.Popen([own, os.path.join(HERE, "JARVIS.pyw"), *sys.argv[1:]], cwd=HERE)
    sys.exit()

import instance

if not instance.toggle_running():
    if not instance.claim():
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, "JARVIS is already open in a terminal window. Close it first.", "JARVIS", 0x40)
        sys.exit()
    os.makedirs("logs", exist_ok=True)
    crashes = open(os.path.join("logs", "companion_fault.txt"), "w")     # if Windows itself ends him, this names the line of code
    faulthandler.enable(crashes)
    try:
        from companion import app
        qt, companion = app.run()
        qt.exec()
    except Exception:
        import traceback
        with open(os.path.join("logs", "companion_crash.txt"), "w", encoding="utf-8") as f:
            traceback.print_exc(file=f)
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, "JARVIS couldn't open. Details are in logs\\companion_crash.txt", "JARVIS", 0x10)
    os._exit(0)                       # a speech or upload thread must not keep a closed JARVIS alive
