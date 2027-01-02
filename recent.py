"""
What just happened: the site he opened, what he made, the results he showed, your last command. This is what "search it up",
"play the second one", "open the website you just made", "it doesn't run, check again" and "do that again" refer to.
Nothing extra is saved: what he made is found on the disk, and what was said is in conversation_memory.
"""

import glob
import os
import re
import subprocess
import threading
import time
import webbrowser
from urllib.parse import quote_plus

import conversation_memory
import desktop_control as pc
import hands
import jarvis_events
import tasks

HERE = os.path.dirname(os.path.abspath(__file__))
MADE, REPORTS = os.path.join(HERE, "generated_projects"), os.path.join(HERE, "reports")
SEARCH = {
    "youtube": "https://www.youtube.com/results?search_query=", "google": "https://www.google.com/search?q=",
    "amazon": "https://www.amazon.in/s?k=", "flipkart": "https://www.flipkart.com/search?q=", "reddit": "https://www.reddit.com/search/?q=",
    "github": "https://github.com/search?q=", "spotify": "https://open.spotify.com/search/", "netflix": "https://www.netflix.com/search?q=",
    "wikipedia": "https://en.wikipedia.org/w/index.php?search=", "twitter": "https://x.com/search?q=",
    "pinterest": "https://www.pinterest.com/search/pins/?q=", "steam": "https://store.steampowered.com/search/?term=", "instagram": "https://www.instagram.com/explore/search/keyword/?q=", "maps": "https://www.google.com/maps/search/",
}
FRESH = 5 * 60                      # seconds a site he opened stays the one you mean

_site = ("", 0.0)                   # the site he opened last, and when
weather = ("", 0.0)                 # the place whose weather you asked about last, and when
searched = ("", 0.0)                # what he searched for last, and when
results = []                        # [(name, address or path)] he showed last
last_open = None                    # (name, address or path) he opened last
last_command = ("", "")             # your previous command and what it was for
_local = threading.local()


# ---------------------------------------------------------------- what was said and done
def _listen(kind, data):
    if kind == "say" and getattr(_local, "said", None) is not None:
        _local.said.append(data["text"])


jarvis_events.on(_listen)


def begin():
    _local.said = []


def end(command, intent=""):
    """One command is over: remember it with what he answered and did"""
    global last_command
    said, _local.said = " ".join(getattr(_local, "said", None) or []), None
    if intent == "ignore":
        return
    if not re.search(r"\b(?:again|repeat)\b", command, re.I):
        last_command = (command, intent)
    if said:
        conversation_memory.add_to_memory(command, said[:1500])


def did(text):
    """Something he did without saying it: kept with the answer"""
    if getattr(_local, "said", None) is not None:
        _local.said.append(f"({text})")


# ---------------------------------------------------------------- the browser
def site():
    """The site "search for ..." means now: the one in front of you, or the one he opened a moment ago"""
    return pc.site_in_front(SEARCH) or (_site[0] if time.monotonic() - _site[1] < FRESH else "")


def opened(name, target=""):
    global _site, last_open
    if target:
        last_open = (name, target)
    if name in SEARCH:
        _site = (name, time.monotonic())


def go(url, name=""):
    """Show a page: in the tab that is already on that site, else in a new one"""
    tab = name and pc.browser_tab(name)
    if not (tab and pc.navigate(tab, url)):
        webbrowser.open(url)
    opened(name, url)


def search(query, name):
    """On Google and YouTube he fills in the search box while you watch; elsewhere, or if that fails, the results open directly"""
    global searched
    searched = (query, time.monotonic())
    address = SEARCH[name] + quote_plus(query)
    if name not in hands.BOXES:
        return go(address, name)
    opened(name, address)

    def fill():
        try:
            if hands.type_search(query, name):
                return
        except hands.LetGo:
            return
        except Exception as e:
            print(f"[SEARCH] {type(e).__name__}: {e}")
        print("[SEARCH] Couldn't use the search box, opening the results")
        go(address, name)

    tasks.thread(fill)                                # he can talk meanwhile


_NUMBER = {"first": 0, "1st": 0, "one": 0, "1": 0, "top": 0, "second": 1, "2nd": 1, "two": 1, "2": 1, "third": 2, "3rd": 2, "three": 2, "3": 2}


def pick(c, say):
    """"play the second one": one of the results he just showed"""
    m = re.fullmatch(r"(?:play|open|watch|show|put on|click(?: on)?)(?: me)? (?:the )?(?:(first|second|third|1st|2nd|3rd|top)(?: (?:one|video|result|link|file))?"
                     r"|(?:number|video|result|file) (one|two|three|[123]))", c)
    if not m or not results:
        return False
    number = _NUMBER[m[1] or m[2]]
    if number >= len(results):
        say(f"I only have {len(results)}.")
        return True
    name, target = results[number]
    show(name, target, "youtube" if "youtube.com" in target else "")
    say(f"Playing {name}." if "youtube.com/watch" in target else f"Opening {name}.")
    return True


# ---------------------------------------------------------------- what he made
def _newest(paths):
    return max(paths, key=os.path.getmtime, default=None)


def _page(folder):
    """The page to open of a website he made, or None"""
    return next((p for p in (os.path.join(folder, n) for n in ("index.html", "home.html")) if os.path.isfile(p)), None)


def websites():
    return [p for p in (_page(d) for d in glob.glob(os.path.join(MADE, "*", ""))) if p]


def _codes():
    return [p for p in glob.glob(os.path.join(MADE, "*.*")) if os.path.isfile(p)]


def _short():
    import db
    with db.connect() as c:
        row = c.execute("SELECT title, video_id FROM uploads WHERE video_id != '' ORDER BY id DESC LIMIT 1").fetchone()
    return (row["title"], "https://www.youtube.com/shorts/" + row["video_id"]) if row else None


def _name(path):
    return os.path.basename(os.path.dirname(path)) if path.endswith(".html") and os.path.dirname(path) != MADE else os.path.basename(path)


def made(kind):
    """(name, path or address) of the newest thing of that kind he made, or None"""
    if kind == "short":
        return _short()
    path = _newest({"website": websites, "code": _codes, "project": lambda: websites() + _codes(),
                    "report": lambda: glob.glob(os.path.join(REPORTS, "research_*.md")),
                    "screenshot": lambda: glob.glob(os.path.join(os.path.expanduser("~"), "Pictures", "JARVIS Screenshots", "*.png"))}[kind]())
    return path and (_name(path), path)


_KINDS = [("website", r"web ?sites?|sites?|web ?pages?|web ?apps?"), ("code", r"codes?|scripts?|programs?"), ("report", r"reports?|research"),
          ("screenshot", r"screen ?shots?"), ("short", r"shorts?|videos?|clips?"), ("project", r"projects?|apps?|files?|things?")]
_MADE_IT = r"made|make|created?|generated?|built|build|wrote|uploaded|did"


def _which(c):
    """What "the website you just made" is: (kind, exact name or ''), or None if the command isn't about something he made"""
    m = re.fullmatch(r"(?:open|show|run|launch|view|see|bring up|go to|check|play|start)(?: up)?(?: me)?(?: the| that| this| my| your)? (.+)", c)
    if not m:
        return None
    what = m[1]
    kind = next((k for k, words in _KINDS if re.search(rf"\b(?:{words})\b", what)), None)
    his = re.search(rf"\b(?:you|u|jarvis)\b.*\b(?:{_MADE_IT})\b|\bgenerated projects?\b|\bjust (?:{_MADE_IT})\b", what)
    if his:
        return kind or "project", ""
    if kind in ("website", "project", "code", "report") and re.fullmatch(r"(?:last|latest|newest|recent|previous|generated) (?:\w+ )?\w+", what) and "news " not in what:
        return kind, ""
    if kind in ("website", "project"):                        # "the nails website": by its name
        name = re.sub(r"\W|\b(?:website|site|project|page|app)\b", "", what)
        if len(name) > 2 and (hits := [p for p in websites() if name in _name(p).lower()]):
            return kind, _newest(hits)
    return None


def show(name, target, where=""):
    """Open a page, a website he made, a report or any other file. Programs are only shown in their folder, never started."""
    if target.startswith("http"):
        go(target, where)
    elif target.lower().endswith((".md", ".py", ".js", ".css", ".txt", ".java", ".c", ".cpp", ".sql", ".ts", ".cs", ".json")):
        subprocess.Popen(["notepad.exe", target])
    elif target.lower().endswith((".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".lnk", ".scr", ".reg", ".com", ".hta", ".jar", ".sh", ".pyw", ".wsf", ".jse", ".vbe")):
        subprocess.Popen(["explorer.exe", "/select,", target])
    else:
        os.startfile(target)
    opened(name, target)


def open_made(c, say):
    """"open the website you just created", "the last report", "it doesn't run, check again", "open it" """
    if last_open and re.fullmatch(r"(?:(?:it|that|this)(?:'s| is| has)? ?)?(?:does ?nt|did ?nt|does not|did not|is ?nt|is not|wont|not) (?:run|open|work|load|start|show)(?:ning|ing|ed)?(?: up)?"
                                  r"(?:[, ]+(?:check|try|open)(?: it| that)?(?: again)?)?|(?:check|open) (?:it|that) again", c):
        name, target = last_open
        if not target.startswith("http") and not os.path.exists(target):
            say(f"{name} isn't there any more, so I can't open it.")
            return True
        show(name, target)
        say(f"I opened {name} again. " + ("Is it there now?" if target.startswith("http") else f"The file is fine and it's in {os.path.basename(os.path.dirname(target))}. Is it there now?"))
        return True
    which = _which(c)
    if not which:
        return False
    kind, path = which
    found = (_name(path), path) if path else made(kind)
    if not found:
        say(f"I haven't made a {kind} yet.")
        return True
    show(*found)
    say(f"Opening {found[0]}.")
    return True


def what_happened(c, say):
    """"what did you just do", "what did I ask you" """
    if not re.fullmatch(r"what (?:did|have) (?:you|u|i) (?:just )?(?:do|done|open|opened|make|made|say|said|ask|asked|tell|told)(?: you| me)?(?: just now| before| last| earlier)?|what (?:just )?happened", c):
        return False
    past = conversation_memory.get_memory().history[-3:]
    say("Nothing yet." if not past else " ".join(f"You said: {p['user'].rstrip('.')}. I answered: {p['response'][:160].rstrip('.')}." for p in reversed(past)))
    return True
