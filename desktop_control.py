"""
Desktop control - open / close / switch installed apps, sites, folders and Windows settings,
plus window, tab, volume and media keys. No AI call and no network, so it answers instantly.

The app list comes from the Start menu (Get-StartApps), which covers normal programs and Store
apps. It is cached in app_index.json and refreshed in the background each time JARVIS opens.
"""

import ctypes
import difflib
import json
import os
import re
import subprocess
import threading
import time
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
INDEX_FILE = os.path.join(HERE, "app_index.json")
WINDOWS = os.name == "nt"
if WINDOWS:
    ctypes.windll.user32.SetProcessDPIAware()       # real pixel sizes, so screenshots cover the whole screen

_JUNK = re.compile(r"uninstall|卸载|\bhelp\b|documentation|dokumentation|\bfaqs?\b|manual|read ?me|release notes|"
                   r"website|homepage|what is new|updater|error reporter|check for updates|visit |sample ", re.I)

# what you say -> Start menu name
ALIASES = {
    "vs code": "visual studio code", "vscode": "visual studio code", "code editor": "visual studio code",
    "chrome": "google chrome", "edge": "microsoft edge", "opera": "opera browser", "opera gx": "opera gx browser",
    "explorer": "file explorer", "files": "file explorer", "my files": "file explorer",
    "cmd": "command prompt", "powershell": "windows powershell", "ms paint": "paint",
    "teams": "microsoft teams", "store": "microsoft store", "zoom": "zoom workplace",
    **dict.fromkeys(("cloud", "claude code", "claude desktop", "claude session", "claude code session", "claude ai", "claude code desktop"), "claude"),
    "docker": "docker desktop", "calc": "calculator", "wallet": "exodus",
    "exodus wallet": "exodus", "mongodb": "mongodb compass", "fifa": "ea sports fc 26", "ea fc": "ea sports fc 26", "roblox": "roblox player",
}

SITES = {
    "youtube": "https://www.youtube.com", "youtube studio": "https://studio.youtube.com",
    "google": "https://www.google.com", "gmail": "https://mail.google.com", "mail": "https://mail.google.com",
    "email": "https://mail.google.com", "google drive": "https://drive.google.com",
    "drive": "https://drive.google.com", "google docs": "https://docs.google.com",
    "google sheets": "https://sheets.google.com", "google calendar": "https://calendar.google.com",
    "maps": "https://www.google.com/maps", "google maps": "https://www.google.com/maps",
    "google earth": "https://earth.google.com/web/", "instagram": "https://www.instagram.com",
    "facebook": "https://www.facebook.com", "twitter": "https://x.com", "x": "https://x.com",
    "reddit": "https://www.reddit.com", "netflix": "https://www.netflix.com",
    "prime video": "https://www.primevideo.com", "hotstar": "https://www.hotstar.com",
    "github": "https://github.com", "linkedin": "https://www.linkedin.com", "twitch": "https://www.twitch.tv",
    "amazon": "https://www.amazon.in", "flipkart": "https://www.flipkart.com",
    "spotify": "https://open.spotify.com", "discord": "https://discord.com/app", "canva": "https://www.canva.com",
    "chat gpt": "https://chatgpt.com", "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai",
    "gemini": "https://gemini.google.com", "whatsapp": "https://web.whatsapp.com",
    "whatsapp web": "https://web.whatsapp.com", "wikipedia": "https://www.wikipedia.org",
}

_HOME = os.path.expanduser("~")
FOLDERS = {"downloads": "shell:Downloads", "documents": "shell:Personal", "desktop": "shell:Desktop",
           "pictures": "shell:My Pictures", "photos folder": "shell:My Pictures", "videos": "shell:My Video",
           "music folder": "shell:My Music", "recycle bin": "shell:RecycleBinFolder", "home folder": _HOME,
           "jarvis": HERE, "clips": os.path.join(HERE, "clips"), "c drive": "C:\\", "d drive": "D:\\",
           "this pc": "shell:MyComputerFolder", "my computer": "shell:MyComputerFolder"}

SETTINGS = {"wifi": "network-wifi", "wi fi": "network-wifi", "bluetooth": "bluetooth", "display": "display",
            "sound": "sound", "battery": "batterysaver", "storage": "storagesense", "update": "windowsupdate",
            "updates": "windowsupdate", "windows update": "windowsupdate", "network": "network",
            "notification": "notifications", "notifications": "notifications", "location": "privacy-location",
            "apps": "appsfeatures", "mouse": "mousetouchpad", "keyboard": "keyboard",
            "date and time": "dateandtime", "time": "dateandtime", "personalization": "personalization"}

# Too vague to guess an app from a partial name
_VAGUE = {"news", "music", "video", "videos", "app", "apps", "website", "browser", "tab", "window", "tools",
          "microsoft", "windows", "game", "games", "the", "file", "project", "dashboard", "link", "it", "that"}

_index = {}
_index_lock = threading.Lock()


def norm(text):
    return re.sub(r"\s+", " ", re.sub(r"[^\w ]+", " ", (text or "").lower().replace("'", ""))).strip()


# ---------------------------------------------------------------- app index
def _set_index(raw):
    global _index
    fresh = {}
    for name, app_id in raw.items():
        if not _JUNK.search(name):
            fresh.setdefault(norm(name), (name, app_id))
    with _index_lock:
        _index = fresh


def refresh_index():
    """Read every Start-menu app (about a second). Returns how many apps were found."""
    if not WINDOWS:
        return 0
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
              "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, timeout=30,
                             creationflags=subprocess.CREATE_NO_WINDOW).stdout.decode("utf-8", "replace")
        raw = {}
        for item in json.loads(out):
            raw.setdefault(item["Name"], item["AppID"])
        if raw:
            _set_index(raw)
            with open(INDEX_FILE, "w", encoding="utf-8") as f:
                json.dump(raw, f, ensure_ascii=False, indent=0)
    except Exception as e:
        print(f"[APPS] Could not refresh the app list: {type(e).__name__}: {e}")
    return len(_index)


def warm_up():
    """Load the saved list now, refresh it in the background."""
    try:
        with open(INDEX_FILE, encoding="utf-8") as f:
            _set_index(json.load(f))
    except Exception:
        pass
    threading.Thread(target=refresh_index, name="app-index", daemon=True).start()


def find_app(spoken, loose=True):
    """(display name, AppID) of the best installed match, or None."""
    if not _index:
        refresh_index()
    q = norm(spoken)
    q = ALIASES.get(q, q)
    with _index_lock:
        apps = dict(_index)
    if not q:
        return None
    if q in apps:
        return apps[q]
    squashed = q.replace(" ", "")
    for key, app in apps.items():
        if key.replace(" ", "") == squashed:          # "what's app" -> WhatsApp
            return app
    if not loose or q in _VAGUE or len(q) < 3:
        return None
    words = set(q.split())
    partial = [k for k in apps if words <= set(k.split())]
    if partial:
        return apps[min(partial, key=len)]
    close = difflib.get_close_matches(q, list(apps), n=1, cutoff=0.82)   # misheard: "exodis"
    return apps[close[0]] if close else None


on_failed = None       # set by main.py: called with an app's name when it never showed a window


def launch(app):
    before = {w[0] for w in _windows()}
    os.startfile("shell:AppsFolder\\" + app[1])
    threading.Thread(target=_check_opened, args=(app[0], before), daemon=True).start()


def _check_opened(name, before, wait=20):
    """Some broken apps start and quit silently; say so instead of leaving you waiting."""
    end = time.time() + wait
    while time.time() < end:
        time.sleep(0.5)
        if windows_of(name) or {w[0] for w in _windows()} - before:
            return True
    print(f"[APPS] {name} was started but never showed a window")
    if on_failed:
        on_failed(name)
    return False


# ---------------------------------------------------------------- open
def resolve(target):
    """Turn a spoken thing into (label, function that opens it), or None if we don't know it."""
    t = re.sub(r" (?:(?:which|that) is )?(?:already )?(?:on|in|from) (?:the |my )?(?:task ?bar|desktop|pc|computer|laptop)$", "", norm(target))
    if not t or t.endswith(" mode"):
        return None
    raw = target.strip().lower()
    if re.fullmatch(r"(https?://)?[\w-]+(\.[\w-]+)+(/\S*)?", raw):        # "exodus.com"
        url = raw if raw.startswith("http") else "https://" + raw
        return raw, lambda: webbrowser.open(url)

    web = re.fullmatch(r"(.+?) (?:website|web site|site|on the web|online|in (?:the )?browser)", t)
    if web:
        url = SITES.get(web.group(1))
        return (web.group(1) + " website", lambda: webbrowser.open(url)) if url else None

    m = re.fullmatch(r"(?:(.+?) )?settings?(?: page)?", t)
    if m and (not m.group(1) or m.group(1) in SETTINGS or m.group(1) in ("windows", "system", "pc")):
        page = SETTINGS.get(m.group(1) or "", "")
        return (t, lambda: os.startfile("ms-settings:" + page))

    folder = re.sub(r"^my ", "", re.sub(r" (?:folder|directory)$", "", t))
    path = FOLDERS.get(t) or FOLDERS.get(folder)
    if path and (path.startswith("shell:") or os.path.isdir(path)):
        return t, lambda: os.startfile(path)

    name = re.sub(r"^(?:my|the) ", "", re.sub(r" (?:app|application|program|desktop app)$", "", t))
    app = find_app(t, loose=False) or find_app(name, loose=False)       # t first: "what's app"
    if not app and name in SITES:
        return name, lambda: webbrowser.open(SITES[name])
    app = app or find_app(name)
    if not app:
        return None
    there = None if app[0].lower() == "file explorer" else next(iter(windows_of(app[0])), None)
    return app[0], lambda: there and _to_front(there) or launch(app)          # already open: just show it


def open_things(target):
    """Open one thing, or several joined by 'and'. Returns the labels opened, or None if unknown."""
    whole = resolve(target)
    found = [whole] if whole else [resolve(p) for p in re.split(r"\s+and\s+|\s*,\s*", target) if p.strip()]
    if not found or not all(found):
        return None
    for _, opener in found:
        opener()
    return [label for label, _ in found]


# ---------------------------------------------------------------- windows
def _windows():
    """[(hwnd, title, process name)] of visible top-level windows, front one first."""
    import psutil
    user32, result = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(hwnd, _):
        if user32.IsWindowVisible(ctypes.c_void_p(hwnd)):
            n = user32.GetWindowTextLengthW(ctypes.c_void_p(hwnd))
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(ctypes.c_void_p(hwnd), buf, n + 1)
                pid = ctypes.c_ulong()
                user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
                try:
                    proc = psutil.Process(pid.value).name().lower().removesuffix(".exe")
                except Exception:
                    proc = ""
                if pid.value != os.getpid():
                    result.append((hwnd, buf.value, proc))
        return True

    user32.EnumWindows(each, None)
    return result


_PROCESS = {"visual studio code": "code", "microsoft edge": "msedge", "google chrome": "chrome",
            "word": "winword", "excel": "excel", "powerpoint": "powerpnt", "microsoft teams": "ms-teams",
            "task manager": "taskmgr", "terminal": "windowsterminal"}


def windows_of(name):
    """Windows that belong to an app: same process name, or a title that is / ends with its name."""
    n = norm(name)
    proc = _PROCESS.get(n, n.replace(" ", ""))
    hits = []
    for hwnd, title, process in _windows():
        t = norm(title)
        if process == "explorer" and n != "file explorer":
            continue
        if process.replace(" ", "") == proc or t == n or t.endswith(" " + n):
            hits.append(hwnd)
    return hits


def close_app(name):
    """Ask the app's windows to close (same as clicking X, so it can still ask to save).
    True = asked, False = not open, None = not an app we know."""
    app = find_app(name, loose=True)
    hits = windows_of(app[0] if app else name)
    for hwnd in hits:
        ctypes.windll.user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0010, 0, 0)      # WM_CLOSE
    return True if hits else (False if app else None)


def focus_app(name):
    app = find_app(name)
    hits = windows_of(app[0] if app else name)
    if not hits:
        return False
    _to_front(hits[0])
    return True


def _to_front(hwnd):
    """Returns whether that window really has the keyboard now"""
    user32, hwnd = ctypes.windll.user32, ctypes.c_void_p(hwnd)
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)                                                 # restore
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    if user32.GetForegroundWindow() != hwnd.value:
        keys("alt")                            # Windows only allows a focus change after a key press
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.15)
    return user32.GetForegroundWindow() == hwnd.value


_BROWSERS = {"chrome", "msedge", "firefox", "opera", "brave", "comet", "vivaldi", "arc", "zen"}


def _is_on(title, site):
    """Is this browser title a page of that site? "(3) Lofi - YouTube - Google Chrome" """
    return bool(re.search(rf"(?:^|[-–—|/:] )(?:\(\d+\) )?{re.escape(site)}(?:\.com)?(?: search)?(?= [-–—|/]|$|:)", re.sub(r"[\u200b-\u200f\ufeff]", "", title), re.I))


def browser_tab(site):
    """A browser window whose visible tab shows that site, or None"""
    return next((hwnd for hwnd, title, process in _windows() if process in _BROWSERS and _is_on(title, site)), None)


def site_in_front(sites):
    """The first of these sites that the window in front shows, or '' """
    front = next(iter(_windows()), None)
    return next((s for s in sites if _is_on(front[1], s)), "") if front and front[2] in _BROWSERS else ""


def navigate(hwnd, url):
    """Go to a page in the tab that window shows. False if the window couldn't be brought to the front."""
    if not _to_front(hwnd):
        return False
    keys("ctrl+l")
    time.sleep(0.15)
    type_text(url)
    keys("delete")                             # drops what the address bar added by itself
    keys("enter")
    return True


def type_text(text):
    """Type into whatever has the keyboard"""
    class Key(ctypes.Structure):
        _fields_ = [("vk", ctypes.c_ushort), ("scan", ctypes.c_ushort), ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                    ("extra", ctypes.c_size_t)]

    class Input(ctypes.Structure):
        _fields_ = [("type", ctypes.c_ulong), ("key", Key), ("_size", ctypes.c_ulong * 2)]      # as large as Windows' own INPUT

    data = text.replace("\n", "\r").encode("utf-16-le")
    for i in range(0, len(data), 2):
        scan = int.from_bytes(data[i:i + 2], "little")
        both = (Input * 2)(Input(1, Key(0, scan, 4, 0, 0)), Input(1, Key(0, scan, 6, 0, 0)))
        ctypes.windll.user32.SendInput(2, both, ctypes.sizeof(Input))
        if i % 60 == 58:
            time.sleep(0.01)


def front_is_his():
    """Does one of his own windows have the keyboard?"""
    user32, pid = ctypes.windll.user32, ctypes.c_ulong()
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.GetWindowThreadProcessId(ctypes.c_void_p(user32.GetForegroundWindow()), ctypes.byref(pid))
    return pid.value == os.getpid()


def close_front_window():
    """Close the active window, unless it is a terminal (it may be the one running JARVIS)."""
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    hwnd = ctypes.c_void_p(user32.GetForegroundWindow())
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    if buf.value in ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "Progman", "WorkerW", "Shell_TrayWnd"):
        return False
    user32.PostMessageW(hwnd, 0x0010, 0, 0)
    return True


# ---------------------------------------------------------------- keys
_VK = {"esc": 0x1B, "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B, "tab": 0x09, "left": 0x25, "up": 0x26,
       "right": 0x27, "down": 0x28, "pgup": 0x21, "pgdn": 0x22, "home": 0x24, "end": 0x23, "f5": 0x74, "enter": 0x0D, "delete": 0x2E,
       "f11": 0x7A, "plus": 0xBB, "minus": 0xBD, "mute": 0xAD, "voldown": 0xAE, "volup": 0xAF,
       "next": 0xB0, "prev": 0xB1, "playpause": 0xB3}
_EXTENDED = {"win", "left", "up", "right", "down", "pgup", "pgdn", "home", "end", "delete", "mute", "voldown", "volup",
             "next", "prev", "playpause"}


def keys(combo, times=1):
    """Press a key combination such as 'ctrl+shift+t'."""
    parts = combo.split("+")
    press = ctypes.windll.user32.keybd_event
    code = [(_VK.get(p) or ord(p.upper()), 1 if p in _EXTENDED else 0) for p in parts]
    for _ in range(times):
        for vk, ext in code:
            press(vk, 0, ext, 0)
        for vk, ext in reversed(code):
            press(vk, 0, ext | 2, 0)
        time.sleep(0.005)


def set_volume(percent):
    percent = max(0, min(100, percent))
    keys("voldown", 50)                 # each step is 2%, so 50 steps always reaches zero
    keys("volup", round(percent / 2))


def lock_pc():
    ctypes.windll.user32.LockWorkStation()


def screenshot():
    from PIL import ImageGrab
    folder = os.path.join(_HOME, "Pictures", "JARVIS Screenshots")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, time.strftime("screenshot_%Y%m%d_%H%M%S.png"))
    ImageGrab.grab(all_screens=True).save(path)
    return path
