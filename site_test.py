"""
"Test my site": opens a website at phone, tablet and desktop size in a browser of its own that you don't see, and reports what is broken:
sideways scrolling, text that is cut off or hard to read, small buttons, broken links and pictures, errors, slow files. The report
with screenshots opens in your browser. It only looks: it fills in nothing and clicks nothing.

The looking is done in a second process (python site_test.py <address> <folder>), because a browser needs a window thread of its own.
"""

import html
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
SIZES = {"phone": (390, 844), "tablet": (820, 1180), "desktop": (1440, 900)}
SCREENS = 5                                           # how many screens down a screenshot goes
LINKS = 60

_AUDIT = r"""(() => {
  const W = innerWidth, seen = (e) => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > .05; };
  const words = (e) => (e.innerText || e.getAttribute('aria-label') || e.alt || '').trim().replace(/\s+/g, ' ').slice(0, 60);
  const name = (e) => words(e) ? '“' + words(e) + '”' : '<' + e.tagName.toLowerCase() + (e.id ? '#' + e.id : typeof e.className === 'string' && e.className.trim() ? '.' + e.className.trim().split(/\s+/)[0] : '') + '>';
  const rgb = (c) => { const m = c.match(/[\d.]+/g); return m && /^rgb/.test(c) ? m.map(Number) : null; };
  const light = (c) => { const f = (v) => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; return .2126 * f(c[0]) + .7152 * f(c[1]) + .0722 * f(c[2]); };
  const clipped = (e) => { for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) if (/hidden|clip|auto|scroll/.test(getComputedStyle(p).overflowX)) return true; return false; };
  const all = [...document.body.querySelectorAll('*')].filter(seen).slice(0, 6000), out = { wide: [], small: [], faint: [], tiny: [], cut: [], noalt: 0, unnamed: 0 };
  const texts = all.filter((e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim().length > 1));
  out.sideways = document.documentElement.scrollWidth - W > 2 && !/hidden|clip/.test(getComputedStyle(document.documentElement).overflowX + getComputedStyle(document.body).overflowX);
  if (out.sideways) out.wide = all.filter((e) => e.getBoundingClientRect().right > W + 2 && getComputedStyle(e).position !== 'fixed' && !clipped(e)).map(name).filter((n, i, a) => a.indexOf(n) === i).slice(0, 5);
  for (const e of texts) {
    const s = getComputedStyle(e), size = parseFloat(s.fontSize), r = e.getBoundingClientRect();
    if (size < 12) out.small.push(name(e) + ' ' + size.toFixed(0) + 'px');
    if (/hidden|clip/.test(s.overflowX) && e.scrollWidth - e.clientWidth > 4 && s.textOverflow !== 'ellipsis' && r.width > 20) out.cut.push(name(e));
    let back = null;
    for (let p = e; p; p = p.parentElement) { const q = getComputedStyle(p); if (q.backgroundImage !== 'none' || q.backdropFilter && q.backdropFilter !== 'none') { back = 0; break; } const c = rgb(q.backgroundColor); if (!c) { back = 0; break; } if (c.length < 4 || c[3] > .98) { back = c; break; } if (c[3] > 0.02) { back = 0; break; } if (p !== e && /absolute|fixed/.test(q.position)) { back = 0; break; } }
    if (back === null) back = [255, 255, 255];
    const ink = rgb(s.color);
    if (back && ink && (ink.length < 4 || ink[3] > .98)) {
      const a = light(ink), b = light(back), ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05), big = size >= 24 || size >= 18.6 && +s.fontWeight >= 700;
      if (ratio < (big ? 3 : 4.5)) out.faint.push(name(e) + ' ' + ratio.toFixed(1) + ':1');
    }
  }
  const press = all.filter((e) => e.matches('a[href],button,input:not([type=hidden]),select,textarea,[role=button]'));
  for (const e of press) { const r = e.getBoundingClientRect(); if ((r.width < 24 || r.height < 24) && getComputedStyle(e).display !== 'inline') out.tiny.push(name(e) + ' ' + r.width.toFixed(0) + '×' + r.height.toFixed(0)); if (!words(e) && !e.title && !e.labels?.length && !e.placeholder && !e.querySelector('img[alt]:not([alt=""]),svg title') && !e.getAttribute('aria-labelledby')) out.unnamed++; }
  const pictures = [...document.images];
  out.noalt = pictures.filter((i) => !i.hasAttribute('alt')).length;
  out.broken = pictures.filter((i) => i.complete && !i.naturalWidth && i.currentSrc).map((i) => i.currentSrc).slice(0, 8);
  const nav = performance.getEntriesByType('navigation')[0] || {};
  out.load = Math.round(nav.loadEventEnd || 0);
  out.files = performance.getEntriesByType('resource').map((r) => ({ url: r.name, kb: Math.round((r.encodedBodySize || 0) / 1024), ms: Math.round(r.duration) })).filter((r) => r.kb > 500 || r.ms > 2500).sort((a, b) => b.kb - a.kb).slice(0, 8);
  out.weight = Math.round(performance.getEntriesByType('resource').reduce((n, r) => n + (r.encodedBodySize || 0), nav.encodedBodySize || 0) / 1024);
  out.links = [...new Set([...document.querySelectorAll('a[href]')].map((a) => a.href).filter((h) => /^(https?|file):/.test(h)).map((h) => h.split('#')[0]))];
  out.dead = [...document.querySelectorAll('a[href="#"],a[href=""],a:not([href])')].filter(seen).map(name).slice(0, 8);
  out.title = document.title; out.viewport = !!document.querySelector('meta[name=viewport]'); out.description = !!document.querySelector('meta[name=description]');
  out.headings = document.querySelectorAll('h1').length; out.lang = !!document.documentElement.lang; out.height = document.documentElement.scrollHeight;
  for (const k of ['small', 'faint', 'tiny', 'cut']) { out[k + 'N'] = out[k].length; out[k] = [...new Set(out[k])].slice(0, 5); }
  return JSON.stringify(out);
})()"""


# ---------------------------------------------------------------- the second process
def _look(address, folder):
    """Writes look.json and <size>.png into the folder"""
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--mute-audio --autoplay-policy=user-gesture-required")
    from PySide6.QtCore import QEventLoop, Qt, QTimer, QUrl
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication
    from PIL import Image
    app = QApplication(sys.argv[:1])
    errors, found = {}, {}

    class Page(QWebEnginePage):
        size = ""

        def javaScriptConsoleMessage(self, level, message, line, source):
            if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
                errors.setdefault(self.size, []).append(f"{message[:200]} ({os.path.basename(urlsplit(source).path) or 'page'}:{line})")

        def javaScriptAlert(self, *_):                # a box would stop everything
            pass

        def javaScriptConfirm(self, *_):
            return False

        def javaScriptPrompt(self, *_):
            return False, ""

        def chooseFiles(self, *_):
            return []

        def createWindow(self, _):
            return None

    def wait(ms):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def run(script, ms=8000):
        loop, got = QEventLoop(), []
        view.page().runJavaScript(script, lambda value: (got.append(value), loop.quit()))
        QTimer.singleShot(ms, loop.quit)
        loop.exec() if not got else None
        return got[0] if got else None
    profile = QWebEngineProfile(app)                  # nothing is kept, and you are signed in nowhere
    for size, (width, height) in SIZES.items():
        view, page = QWebEngineView(), None
        page = Page(profile, view)
        page.size = size
        view.setPage(page)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.ShowScrollBars, False)
        view.setAttribute(Qt.WA_DontShowOnScreen)
        view.resize(width, height)
        view.show()
        loop, loaded = QEventLoop(), []
        page.loadFinished.connect(lambda ok, loop=loop, loaded=loaded: (loaded.append(ok), loop.quit()))
        QTimer.singleShot(25000, loop.quit)
        view.load(QUrl(address))
        loop.exec()
        if loaded == [False]:
            found[size] = {"failed": True}
            break
        wait(1200)
        shots, tall = [], int(run("document.documentElement.scrollHeight") or height)
        screens = min(SCREENS, max(1, -(-tall // height)))
        for n in range(screens):                      # going down also loads what only loads when it is seen
            run(f"window.scrollTo({{top: {n * height}, behavior: 'instant'}})")
            wait(650)
            top = int(run("Math.round(scrollY)") or 0)
            file = os.path.join(folder, f"{size}{n}.png")
            view.grab().save(file)
            shots.append((top, file))
        run("window.scrollTo({top: 0, behavior: 'instant'})")
        wait(300)
        found[size] = json.loads(run(_AUDIT) or "{}")
        first = Image.open(shots[0][1])
        scale = first.width / width
        whole = Image.new("RGB", (first.width, int(shots[-1][0] * scale) + first.height), "white")
        for top, file in shots:
            with Image.open(file) as part:
                whole.paste(part.convert("RGB"), (0, int(top * scale)))
        first.close()
        whole.save(os.path.join(folder, f"{size}.png"))
        for _, file in shots:
            os.remove(file)
        view.close()
    for size, said in errors.items():
        found.setdefault(size, {})["errors"] = list(dict.fromkeys(said))[:8]
    with open(os.path.join(folder, "look.json"), "w", encoding="utf-8") as f:
        json.dump(found, f)
    sys.stdout.flush()
    os._exit(0)                                       # Qt's own goodbye can hang


def look(address, folder, seconds=110):
    """{size: what was found}, with the screenshots in the folder; {} if it can't be opened"""
    import control
    program = os.path.join(os.path.dirname(sys.executable), "python.exe")
    process = subprocess.Popen([program if os.path.exists(program) else sys.executable, os.path.abspath(__file__), address, folder], cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
    until = time.monotonic() + seconds
    try:
        while process.poll() is None and time.monotonic() < until:
            if control.is_cancelled():
                raise control.Cancelled
            time.sleep(.1)
    finally:
        if process.poll() is None:
            process.kill()
    try:
        with open(os.path.join(folder, "look.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------- links
def _dead(url):
    """Why this link doesn't work, or ''"""
    import requests
    if url.startswith("file:"):
        from urllib.request import url2pathname
        return "" if os.path.exists(url2pathname(urlsplit(url).path)) else "missing file"
    head = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140.0 Safari/537.36"}
    try:
        answer = requests.head(url, headers=head, timeout=8, allow_redirects=True)
        if answer.status_code >= 400:                 # many sites only answer a real visit
            with requests.get(url, headers=head, timeout=10, stream=True) as answer:
                pass
        return f"error {answer.status_code}" if answer.status_code in (404, 410) or answer.status_code >= 500 and answer.status_code != 999 else ""      # 401, 403 and 429: it is there, but not for robots
    except requests.exceptions.ConnectionError:
        return "no such site"
    except requests.RequestException:
        return ""


def problems(seen, dead):
    """[(how bad 3-1, what, where, [details])] the worst first"""
    found, sizes = [], [s for s in SIZES if s in seen]

    def add(bad, what, key, only=sizes):
        at = [s for s in only if seen[s].get(key)]
        if at:
            value = next((seen[s][key] for s in at if isinstance(seen[s][key], list)), [])
            found.append((bad, what.format(n=max(seen[s].get(key + "N", 0) for s in at) or len(value) or seen[at[0]][key]), at, [v if isinstance(v, str) else f"{v['url']} ({v['kb']} KB, {v['ms'] / 1000:.1f} s)" for v in value]))
    wide = [s for s in sizes if seen[s].get("sideways")]
    if wide:
        found.append((3, "The page scrolls sideways: something is wider than the screen", wide, next((seen[s]["wide"] for s in wide if seen[s].get("wide")), [])))
    if dead:
        found.append((3, f"{len(dead)} link{'s' if len(dead) > 1 else ''} lead{'' if len(dead) > 1 else 's'} nowhere", [], [f"{url} ({why})" for url, why in dead[:10]]))
    add(3, "{n} picture(s) don't load", "broken")
    add(3, "{n} error(s) in the page's code", "errors")
    add(2, "{n} text(s) are cut off", "cut")
    add(2, "{n} text(s) are hard to read: too little contrast", "faint")
    add(2, "{n} text(s) are smaller than 12 pixels", "small", [s for s in sizes if s == "phone"])
    add(2, "{n} button(s) or field(s) are too small for a finger", "tiny", [s for s in sizes if s == "phone"])
    add(2, "{n} big or slow file(s)", "files")
    one = seen[sizes[-1]] if sizes else {}
    add(1, "{n} link(s) have no address yet", "dead", sizes[-1:])
    for bad, missing, what in ((2, not one.get("viewport"), "The viewport tag is missing, so phones show the desktop page shrunk"), (1, one.get("noalt"), f"{one.get('noalt')} picture(s) have no description (alt text)"),
                               (1, one.get("unnamed"), f"{one.get('unnamed')} button(s) or field(s) have no name for a screen reader"), (1, not one.get("title"), "The page has no title"),
                               (1, not one.get("description"), "The description for Google is missing"), (1, one.get("headings") != 1, "The page has no main heading" if not one.get("headings") else f"There should be one main heading, and there are {one.get('headings')}"), (1, not one.get("lang"), "The page doesn't say which language it is in")):
        if one and missing:
            found.append((bad, what, [], []))
    plural = lambda text: re.sub(r"^1 (.+?)\(s\)(.*?)\b(are|have|don't)\b", lambda m: f"1 {m[1]}{m[2]}{ {'are': 'is', 'have': 'has', 'don' + chr(39) + 't': 'doesn' + chr(39) + 't'}[m[3]]}", text).replace("(s)", "s" if not text.startswith("1 ") else "")
    return [(bad, plural(what), at, details) for bad, what, at, details in sorted(found, key=lambda f: -f[0])]


_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>
:root{{color-scheme:light dark;--ink:#1b2a26;--soft:#566661;--paper:#f4f6f1;--card:#fff;--line:#d5dcd3;--bad:#a92f1d;--mid:#8a5a00;--low:#476256}}
@media(prefers-color-scheme:dark){{:root{{--ink:#e7ede6;--soft:#a3b1aa;--paper:#141b18;--card:#1c2521;--line:#33403a;--bad:#ff9a86;--mid:#f0bd62;--low:#a5c4b4}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 "Segoe UI",system-ui,sans-serif}}
main{{max-width:1080px;margin:0 auto;padding:clamp(24px,5vw,64px) clamp(16px,4vw,40px)}}h1{{font:600 clamp(28px,5vw,46px)/1.1 Georgia,serif;margin:0 0 10px;text-wrap:balance;overflow-wrap:anywhere}}
h2{{font:600 24px/1.2 Georgia,serif;margin:52px 0 16px}}p{{margin:0;color:var(--soft);overflow-wrap:anywhere}}a{{color:inherit}}
ol{{list-style:none;margin:36px 0 0;padding:0;border-top:1px solid var(--line)}}li{{display:grid;grid-template-columns:92px 1fr;gap:4px 20px;padding:18px 0;border-bottom:1px solid var(--line)}}
b{{font-weight:600}}.l3{{color:var(--bad)}}.l2{{color:var(--mid)}}.l1{{color:var(--low)}}small{{color:var(--soft);font-size:14px}}
ul{{grid-column:2;margin:6px 0 0;padding-left:18px;color:var(--soft);font-size:14px;overflow-wrap:anywhere;min-width:0}}
.shots{{display:grid;grid-template-columns:390fr 820fr 1440fr;gap:20px;align-items:start}}figure{{margin:0;min-width:0}}figcaption{{font-size:14px;color:var(--soft);margin-bottom:8px}}
img{{display:block;width:100%;border:1px solid var(--line);border-radius:6px;background:var(--card)}}a:focus-visible{{outline:3px solid var(--mid);outline-offset:3px}}
@media(max-width:640px){{li{{grid-template-columns:1fr}}ul{{grid-column:1}}.shots{{grid-template-columns:1fr}}}}
</style><main><h1>{title}</h1><p>{facts}</p><ol>{items}</ol><h2>How it looks</h2><div class="shots">{shots}</div></main></html>"""


def _report(address, seen, found, folder):
    e, one = html.escape, seen[next(reversed(seen))]
    items = "".join(f'<li><b class="l{bad}">{ {3: "Broken", 2: "Fix", 1: "Polish"}[bad]}</b><div><b>{e(what)}</b> <small>{e("on " + " and ".join(at)) if at and len(at) < 3 else ""}</small></div>'
                    + (f"<ul>{''.join(f'<li style=display:list-item;padding:0;border:0>{e(d)}</li>' for d in details)}</ul>" if details else "") + "</li>" for bad, what, at, details in found) or "<li><b class=l1>Good</b><div>Nothing is broken.</div></li>"
    shots = "".join(f'<figure><figcaption>{size.title()}, {SIZES[size][0]} pixels wide</figcaption><a href="{size}.png"><img src="{size}.png" alt="The page at {size} size" loading="lazy"></a></figure>' for size in SIZES if os.path.exists(os.path.join(folder, size + ".png")))
    page = os.path.join(folder, "report.html")
    with open(page, "w", encoding="utf-8") as f:
        f.write(_PAGE.format(title=e(one.get("title") or _spoken(address)), facts=f"{e(address)}<br>{datetime.now():%d %B %Y, %H:%M}. Loaded in {one.get('load', 0) / 1000:.1f} seconds, {one.get('weight', 0) / 1024:.1f} MB.", items=items, shots=shots))
    return page


# ---------------------------------------------------------------- which site
_DOMAIN = r"(?:https?://\S+|localhost(?:[: ](?:port )?\d{2,5})?(?:/\S*)?|(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?(?:/\S*)?)"


def in_front():
    """The address of the page in the browser in front, or ''"""
    import hands
    import desktop_control as pc
    import screen_reader
    front = next((w for w in hands.windows() if w[2] in pc._BROWSERS), None)
    if not front or screen_reader.private_window():
        return ""
    try:
        api, U = hands._uia()
        box = api.ElementFromHandle(front[0]).FindFirst(U.TreeScope_Descendants, api.CreateAndCondition(api.CreatePropertyCondition(30003, 50004), api.CreatePropertyCondition(30005, "Address and search bar")))
        address = box.GetCurrentPattern(10002).QueryInterface(U.IUIAutomationValuePattern).CurrentValue.strip()
    except Exception:                                 # another browser, or its bar is hidden
        return ""
    return "" if not address or " " in address and not address.startswith("file:") else address if "://" in address else "https://" + address


def find(said, browser=True):
    """(address, its folder if he built it) of the site in these words: an address, one of his projects, or the page in front"""
    import builder
    text = re.sub(r"\s+(?:dot|\.)\s*(?=[a-z])", ".", said.strip(), flags=re.I)
    if m := re.search(_DOMAIN, text, re.I):
        address = re.sub(r"localhost (?:port )?", "localhost:", m[0].rstrip(".,?!"), flags=re.I)
        return address if "://" in address else ("http://" if address.startswith("localhost") else "https://") + address, ""
    sites = [(name, folder) for name, folder in builder._projects() if os.path.exists(os.path.join(folder, "index.html"))]
    for name, folder in sites:
        if re.search(rf"\b{re.escape(name)}\b", text, re.I):
            return Path(folder, "index.html").as_uri(), folder
    if browser and (address := in_front()):
        folder = next((f for _, f in sites if address.lower().replace("\\", "/").startswith(Path(f).as_uri().lower())), "")
        return address, folder
    return (Path(sites[0][1], "index.html").as_uri(), sites[0][1]) if sites else ("", "")


def _spoken(address):
    parts = urlsplit(address)
    return parts.netloc.removeprefix("www.") or os.path.basename(os.path.dirname(parts.path)).replace("%20", " ")


def folder_for(address):
    folder = os.path.join(HERE, "reports", "sites", re.sub(r"[^\w.-]+", "-", _spoken(address))[:50] + f"-{datetime.now():%Y%m%d-%H%M%S}")
    os.makedirs(folder)
    return folder


def test(address):
    """(what was found, the report's path); ([], '') if the page can't be opened"""
    folder = folder_for(address)
    seen = look(address, folder)
    if not seen or any(s.get("failed") or not s.get("height") for s in seen.values()):
        return [], ""
    links = list(dict.fromkeys(urljoin(address, link) for s in seen.values() for link in s.get("links", [])))[:LINKS]
    with ThreadPoolExecutor(8) as pool:
        dead = [(url, why) for url, why in zip(links, pool.map(_dead, links)) if why]
    found = problems(seen, dead)
    return found, _report(address, seen, found, folder)


_WHAT = r"(?:web ?site|site|web ?page|landing page|page)"
_TEST = re.compile(rf"(?:test|check|audit|try out)(?: out)? (?:(?:my|the|this|that|our) (?P<name>.*?) ?{_WHAT}|(?P<url>{_DOMAIN}|\S+ dot \S+.*))(?: (?:at|on|for) (?P<at>.+))?", re.I)


def handle(c, say):
    c = re.sub(r"^(?:(?:hey|ok|okay|jarvis|please|now|and|can you|could you)[, ]+)+|[.!? ]+$", "", c.strip(), flags=re.I)
    m = _TEST.fullmatch(c)
    if m:
        run(f"{m['url'] or ''} {m['name'] or ''} {m['at'] or ''}", say)
    return bool(m)


def run(words, say):
    """Test the site these words name, else the one in the browser"""
    import hands
    import jarvis_events
    import sending
    import tasks
    jarvis_events.emit("intent", name="site_test")
    address, _ = find(words)
    try:
        if not address:
            address, _ = find(sending._hear("Which site? Say its address, like example dot com.", say), False)
    except hands.LetGo as e:
        say(str(e))
        return
    if not address:
        say("I need the address of the site for that.")
        return
    say(f"On it. I'm looking at {_spoken(address)} on a phone, a tablet and a desktop.")
    tasks.step("site_test", f"Testing {_spoken(address)}")
    found, page = test(address)
    if not page:
        say(f"I couldn't open {address}. Is the address right, and is the site running? Some sites also refuse automatic visits.")
        return
    import webbrowser
    webbrowser.open(Path(page).as_uri())
    import recent
    recent.last_open = ("the test report", Path(page).as_uri())
    bad = [f for f in found if f[0] > 1]
    say((f"I found {len(bad)} thing{'s' if len(bad) > 1 else ''} to fix on {_spoken(address)}. " + " ".join(f"{n}. {what}{f' on the {at[0]}' if len(at) == 1 else ''}." for n, (_, what, at, _) in enumerate(bad[:4], 1)) if bad else f"{_spoken(address)} is in good shape: nothing is broken.")
        + " The report with screenshots is open.")


if __name__ == "__main__":
    _look(sys.argv[1], sys.argv[2])
