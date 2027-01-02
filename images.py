"""
Pictures from the web: "copy an image of a red car and paste it in Word". He opens Google Images in your browser, opens the first good
result, copies it and pastes it where you said. fetch() gets one without the browser, for slides. They belong to whoever made them.
"""

import ctypes
import io
import os
import re
import tempfile
import threading
import time
import webbrowser
from urllib.parse import quote_plus

import requests

import clipboard
import desktop_control as pc
import hands
import jarvis_events

_PICTURE = r"(?:images?|pictures?|photos?|pics?|photographs?)"
_ABOUT = rf"(?:(?:an?|the|some|one|me) )*(?:(?:good|nice|hd|google) )?{_PICTURE} (?:of|for|showing) (?P<what>.+?)"
_WHERE = r"(?:in|into|on|onto|to|inside) (?:the |my |a |an )?(?P<where>[\w ]+?)"
_THEN = rf"(?:,? (?:and |then |and then )*(?:copy (?:it|the {_PICTURE}|one|that)(?:,? and| then)* ?)?(?:(?:paste|put|insert|add|place) (?:it|the {_PICTURE}|one|that)?(?: ?{_WHERE}| here| there)?)?)?"
_FROM = r"(?: (?:from|on|in|off) (?:google|the (?:web|internet)|online)(?: images?| search)?)?"
_ASKS = [re.compile(p) for p in (
    rf"(?:copy|find|get|grab|google|search(?: google)?(?: for)?|look for|download|paste|fetch) {_ABOUT}{_FROM}(?:{_THEN}| {_WHERE.replace('where', 'there')}{_FROM})",
    rf"(?:(?:go to|open) )?google(?:,? and| then)?,? (?:search|look)(?: up| for)* (?P<what>.+?)(?:,? and| then)*,? (?:go|open|click|switch|get)(?: (?:in|on|to|into))*(?: the| its)? (?:{_PICTURE})(?: (?:tab|section|page))?{_THEN}",
)]
_SHOW = re.compile(rf"(?:show|open)(?: me)? (?:some |the )?(?:google )?{_PICTURE} of (?P<what>.+?){_FROM}")
_PASTE = re.compile(rf"(?:paste|put|insert) (?:it|this|that|the (?:copied )?{_PICTURE})(?: {_WHERE}| here| there)")
_WHO = {"User-Agent": "desktop-assistant/1.0 (personal use)"}
_STOCK = re.compile(r"alamy|dreamstime|shutterstock|istock|getty|depositphotos|123rf|ftcdn|adobe|vecteezy|freepik", re.I)      # watermarks
_commons_turn = threading.Lock()
_last = {"at": -999.0, "commons busy": 0}                                # when he last copied a picture


def page(what):
    return "https://www.google.com/search?udm=2&q=" + quote_plus(what)


# ---------------------------------------------------------------- without the browser
def _commons(what):
    """Wikimedia Commons: free to use, and no watermarks. One search at a time, and none for ten minutes after it says it's busy."""
    with _commons_turn:
        if time.monotonic() < _last["commons busy"]:
            return []
        answer = requests.get("https://commons.wikimedia.org/w/api.php", headers=_WHO, timeout=8, params={
            "action": "query", "format": "json", "generator": "search", "gsrsearch": what + " filetype:bitmap", "gsrnamespace": 6, "gsrlimit": 6,
            "prop": "imageinfo", "iiprop": "url", "iiurlwidth": 1600})
        found = answer.json() if answer.ok else {"error": answer.status_code}
        if "error" in found:
            print("[IMAGES] Commons is busy, so I use the web for ten minutes")
            _last["commons busy"] = time.monotonic() + 600
    pages = found.get("query", {}).get("pages", {}).values()
    return [(p["imageinfo"][0]["thumburl"], p["imageinfo"][0]["descriptionurl"]) for p in sorted(pages, key=lambda p: p["index"])]


def _web(what):
    from ddgs import DDGS
    return [(r["image"], r.get("url") or "") for r in DDGS(timeout=8).images(what, max_results=12, safesearch="on", backend="bing") if not _STOCK.search(r["image"])]


def fetch(what, seconds=18):
    """(path of a good picture, the page it is on), or ("", "")"""
    from agent import _off_limits
    until = time.monotonic() + seconds
    for source in (_commons, _web):
        try:
            found = source(what)
        except Exception as e:                        # nothing found is an error too, for both
            print(f"[IMAGES] {source.__name__[1:]}: {type(e).__name__}")
            continue
        for url, about in found:
            if time.monotonic() > until:
                return "", ""
            try:
                if _off_limits(url):
                    continue
                data = b""
                with requests.get(url, headers=_WHO, timeout=5, stream=True, allow_redirects=False) as answer:
                    if answer.status_code != 200:
                        continue
                    for part in answer.iter_content(65536):
                        data += part
                        if len(data) > 9_000_000 or time.monotonic() > until:
                            raise ValueError("too big")
                if path := _keep(data):
                    return path, about
            except (requests.RequestException, ValueError, OSError):
                continue
    return "", ""


def _keep(data):
    """A real picture, large enough to show, as a file Office can read; '' if it isn't one"""
    from PIL import Image
    picture = Image.open(io.BytesIO(data))
    if picture.width < 500 or picture.height < 300 or picture.width * picture.height > 40_000_000:
        return ""
    picture.thumbnail((1920, 1920))
    clear = picture.mode in ("RGBA", "LA", "P")
    folder = os.path.join(tempfile.gettempdir(), "JARVIS pictures")
    os.makedirs(folder, exist_ok=True)
    handle, path = tempfile.mkstemp(".png" if clear else ".jpg", dir=folder)
    with os.fdopen(handle, "wb") as f:
        picture.convert("RGBA" if clear else "RGB").save(f, "PNG" if clear else "JPEG", quality=90)
    return path


def copy_file(path):
    """The picture itself on the clipboard, as if you had copied it"""
    import win32clipboard as board
    from PIL import Image
    data = io.BytesIO()
    picture = Image.open(path).convert("RGBA")
    white = Image.new("RGBA", picture.size, "white")
    Image.alpha_composite(white, picture).convert("RGB").save(data, "BMP")
    board.OpenClipboard()
    try:
        board.EmptyClipboard()
        board.SetClipboardData(board.CF_DIB, data.getvalue()[14:])
    finally:
        board.CloseClipboard()


# ---------------------------------------------------------------- in your browser
def _pictures(window):
    """[(left, top, width, height)] of the pictures on the page"""
    api, U = hands._uia()
    ask = api.CreateCacheRequest()
    for what in (30001, 30022):
        ask.AddProperty(what)
    try:
        every = api.ElementFromHandle(window).FindAllBuildCache(U.TreeScope_Descendants, api.CreatePropertyCondition(30003, 50006), ask)
        boxes = [every.GetElement(n) for n in range(min(every.Length, 400))]
        found = [(r.left, r.top, r.right - r.left, r.bottom - r.top) for r in (e.CachedBoundingRectangle for e in boxes if not e.CachedIsOffscreen)]
    except Exception as e:
        print(f"[IMAGES] {type(e).__name__}")
        return []
    return [b for b in found if b[2] >= 110 and b[3] >= 80 and b[1] > 300]


def _copy_in_browser(what):
    """Google Images, the first good result, Copy image. False if that didn't work."""
    webbrowser.open(page(what))
    first = what.lower().split()[0]
    window = hands._wait(lambda: next((w[0] for w in hands.windows() if w[2] in pc._BROWSERS and first in w[1].lower() and "google" in w[1].lower()), None), 10, .2)
    if not window or not pc._to_front(window):
        return False
    results = hands._wait(lambda: _pictures(window), 8, .3)
    if not results:                                   # a page that asks something, such as cookies or "are you a robot": yours to answer
        return False
    mouse = hands._Mouse()
    left, top, wide, high = results[0]
    mouse.click(left + wide // 2, top + min(high, 300) // 2, .25, .5)
    middle = sum(_edges(window)[::2]) / 2
    # the preview opens on the right, above the pictures that are like it
    seen = [None]

    def still():                                      # it slides in, and a sharp one replaces the small one
        seen.append(min((b for b in _pictures(window) if b[0] > middle and b not in results and b[2] >= 180), key=lambda b: b[1], default=None))
        return seen[-1] if seen[-1] and seen[-3:] == [seen[-1]] * 3 else None
    preview = hands._wait(still, 6, .25)
    if not preview:
        print(f"[IMAGES] No preview: {seen[-1]}")
        return False
    left, top, wide, high = preview
    before = ctypes.windll.user32.GetClipboardSequenceNumber()
    mouse.at = mouse.where()
    mouse.go(left + wide // 2, top + min(high, 400) // 2)
    for press in (8, 16):                             # the right button
        ctypes.windll.user32.mouse_event(press, 0, 0, 0, 0)
    copy = hands._wait(lambda: _menu(window, "copy image"), 2, .1)
    if copy:
        mouse.click(*copy)
        if hands._wait(lambda: ctypes.windll.user32.GetClipboardSequenceNumber() != before and clipboard.image() is not None, 4, .15):
            return True
    else:
        print("[IMAGES] No Copy image in the menu")
        pc.keys("esc")
    return False


def _menu(window, name):
    """The middle of that entry in the open right-click menu"""
    api, U = hands._uia()
    entries = api.ElementFromHandle(window).FindAll(U.TreeScope_Descendants, api.CreatePropertyCondition(30003, 50011))
    for n in range(entries.Length):
        if entries.GetElement(n).CurrentName.lower().startswith(name) and "address" not in entries.GetElement(n).CurrentName:
            r = entries.GetElement(n).CurrentBoundingRectangle
            return (r.left + r.right) // 2, (r.top + r.bottom) // 2
    return None


def _edges(window):
    from ctypes import wintypes
    r = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(window), ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


# ---------------------------------------------------------------- pasting
def paste(where, say):
    """Paste the copied picture into that program, or into the window you have in front"""
    import office
    name = re.sub(r"^(?:ms|microsoft) | (?:app|window|file|document|doc|slide|presentation|chat)$", "", where or "").strip()
    kind = "Word" if re.search(r"\bword\b|document|\bdoc\b|letter|report|essay", where or "") else "PowerPoint" if re.search(r"slide|presentation|power ?point", where or "") else ""
    if kind:
        app = office._shown(kind)
        if kind == "Word":
            app.Documents.Count or app.Documents.Add()
            office._front(app)
            app.Selection.Paste()
        else:
            deck = app.ActivePresentation if app.Presentations.Count else app.Presentations.Add(True)
            deck.Slides.Count or deck.Slides.Add(1, 12)
            office._front(app)
            office.fit(deck.Slides(office._shown_slide(app) or 1).Shapes.Paste()(1), deck)
        say(f"It's in {kind}.")
        return True
    if name == "notepad":
        say("Notepad only takes text. Say paste it in Word, or in Paint.")
        return True
    window = hands._get(hands._who(name) if name else "this", hands.find_window(""))
    if not window or not pc._to_front(window):
        say(f"I can't find {name or 'that window'}. The picture is copied, so you can press Ctrl V.")
        return True
    time.sleep(.3)
    pc.keys("ctrl+v")
    say(f"Pasted it in {name}." if name else "Pasted it.")
    return True


def handle(command, say):
    """Returns False if it isn't about a picture from the web"""
    low = re.sub(r"^(?:(?:hey|hi|ok|okay|jarvis|please|now|and|then|can you|could you)[, ]+)+", "", re.sub(r"[^\w, ]", "", command.lower()).strip())
    low = re.sub(r"\s+", " ", low)
    if _PASTE.fullmatch(low) and time.monotonic() - _last["at"] < 1800 and clipboard.image() is not None:
        ask = _PASTE.fullmatch(low)
        what, where, pastes = "", ask["where"] or "", True
    elif ask := _SHOW.fullmatch(low):
        jarvis_events.emit("intent", name="find_file")
        webbrowser.open(page(ask["what"]))
        say(f"Here are pictures of {ask['what']}.")
        return True
    elif ask := next((m for p in _ASKS if (m := p.fullmatch(low))), None):
        found = ask.groupdict()
        what, where = found["what"], found.get("where") or found.get("there") or ""
        pastes = bool(where or re.search(r"\b(?:paste|put|insert|add|place)\b", low))
    else:
        return False
    jarvis_events.emit("intent", name="find_file")
    if not hands._busy.acquire(blocking=False):
        say("I'm still working on your screen. One thing at a time.")
        return True
    try:
        target = hands.find_window("")
        if what:
            with hands._at_work():
                copied = _copy_in_browser(what)
            if not copied:
                print("[IMAGES] Not from the browser, so directly")
                path, _ = fetch(what)
                if not path:
                    say(f"I couldn't copy a picture of {what}. Google Images is open, so you can pick one.")
                    return True
                copy_file(path)
            _last["at"] = time.monotonic()
            if not pastes:
                say(f"I copied a picture of {what}. Say paste it in Word, or wherever you want it.")
                return True
            if not where and target:
                pc._to_front(target)                  # "here": the window you were in
        paste(where, say)
    except hands.LetGo as e:
        if str(e):
            say(str(e))
    except Exception as e:
        print(f"[IMAGES] {type(e).__name__}: {str(e)[:160]}")
        say("That program didn't take it. The picture is copied, so you can press Ctrl V.")
    finally:
        hands._busy.release()
    return True
