"""
Instant commands - matched by pattern on this PC, before the AI router, so they run in milliseconds.
handle() returns True when it dealt with the command; anything it isn't sure about goes to the AI.
"""

import re
import webbrowser
from datetime import datetime
from urllib.parse import quote_plus

import desktop_control as pc
import hands
import jarvis_events
import navigation as nav
import recent
from system_stats import system_stats

_POLITE = re.compile(r"^(?:(?:hey|ok|okay|hi|hello|yo|no|so|and|now|then)[, ]+)*(?:jarvis[, ]+)?(?:(?:can|could|will|would) you\s+)?(?:please\s+)?")

# whole command -> (keys, times)
_KEYS = [
    (r"(?:open (?:a )?)?new tab", "ctrl+t", 1),
    (r"close (?:the |this )?tab", "ctrl+w", 1),
    (r"(?:reopen|restore|bring back) (?:the )?(?:closed |last )?tab", "ctrl+shift+t", 1),
    (r"(?:go to )?(?:the )?next tab", "ctrl+tab", 1),
    (r"(?:go to )?(?:the )?(?:previous|last) tab", "ctrl+shift+tab", 1),
    (r"go back|back|previous page", "alt+left", 1),
    (r"go forward|forward|next page", "alt+right", 1),
    (r"(?:refresh|reload)(?: (?:the |this )?page)?", "f5", 1),
    (r"scroll(?: down)?(?: (?:this|the)(?: \w+)?)?(?: (?:a bit|a little|more))?", "pgdn", 1),
    (r"scroll up(?: (?:this|the)(?: \w+)?)?(?: (?:a bit|a little|more))?", "pgup", 1),
    (r"scroll (?:down )?to (?:the )?bottom|go to (?:the )?bottom", "end", 1),
    (r"scroll (?:up )?to (?:the )?top|go to (?:the )?top", "home", 1),
    (r"zoom in", "ctrl+plus", 1),
    (r"zoom out", "ctrl+minus", 1),
    (r"(?:full ?screen|exit full ?screen)", "f11", 1),
    (r"(?:show|go to) (?:the |my )?desktop|minimi[sz]e (?:everything|all(?: windows)?)", "win+d", 1),
    (r"(?:snap|move)(?: (?:the |this )?window)? (?:to the )?left", "win+left", 1),
    (r"(?:snap|move)(?: (?:the |this )?window)? (?:to the )?right", "win+right", 1),
    (r"(?:switch|next|change) window|switch windows", "alt+tab", 1),
    (r"(?:show )?(?:all |open )windows|task view", "win+tab", 1),
    (r"(?:turn (?:the )?)?volume up|turn up the volume|louder|turn it up|increase (?:the )?volume", "volup", 5),
    (r"(?:turn (?:the )?)?volume down|turn down the volume|quieter|turn it down|(?:decrease|lower|reduce) (?:the )?volume",
     "voldown", 5),
    (r"(?:mute|unmute)(?: (?:the )?(?:volume|sound|pc|computer))?", "mute", 1),
    (r"(?:pause|resume|stop|play)(?: (?:the )?(?:music|song|spotify|video|playback))|pause", "playpause", 1),
    (r"(?:next|skip)(?: (?:the |this )?(?:song|track))|skip", "next", 1),
    (r"previous (?:song|track)", "prev", 1),
]
_KEYS = [(re.compile(p), k, n) for p, k, n in _KEYS]

_ZONES = {"new york": "America/New_York", "london": "Europe/London", "dubai": "Asia/Dubai", "tokyo": "Asia/Tokyo",
          "los angeles": "America/Los_Angeles", "la": "America/Los_Angeles", "california": "America/Los_Angeles",
          "singapore": "Asia/Singapore", "sydney": "Australia/Sydney", "paris": "Europe/Paris",
          "toronto": "America/Toronto", "chicago": "America/Chicago", "hong kong": "Asia/Hong_Kong",
          "mumbai": "Asia/Kolkata", "india": "Asia/Kolkata", "delhi": "Asia/Kolkata"}


def _clock(tz=None):
    from geolocation import TIMEZONE
    import pytz
    return datetime.now(pytz.timezone(tz or TIMEZONE))


def _spoken_time(now):
    return now.strftime("%I:%M %p").lstrip("0")


def _time_and_pc(c, say):
    if re.fullmatch(r"(?:what(?:s| is) the time|what time is it|time|(?:tell me )?the time|current time)(?: now| right now)?", c):
        say(f"It's {_spoken_time(_clock())}.")
    elif re.fullmatch(r"(?:whats|what is) (?:the date|todays date|the date today|today)|what day is it(?: today)?|date|todays date", c):
        now = _clock()
        say(f"It's {now.strftime('%A')}, {now.day} {now.strftime('%B %Y')}.")
    elif m := re.fullmatch(r"(?:what time is it|(?:whats|what is) the time|time) in (.+)", c):
        if m.group(1) not in _ZONES:
            return False
        say(f"It's {_spoken_time(_clock(_ZONES[m.group(1)]))} in {m.group(1).title()}.")
    elif re.fullmatch(r"(?:whats |what is |how much |check )?(?:my |the )?battery(?: (?:level|percentage|status|left))?", c):
        import psutil
        b = psutil.sensors_battery()
        say(f"Battery is at {b.percent:.0f} percent{', charging' if b.power_plugged else ''}." if b
            else "I can't read a battery on this PC.")
    elif re.fullmatch(r"how(?:'?s| is| are|re) (?:my|the|our) (?:youtube )?(?:channel|shorts|youtube|videos)(?: channel| shorts)? (?:doing|going|performing)(?: today| so far)?|(?:show|tell)(?: me)? my (?:youtube |channel |shorts )+(?:stats|numbers|views)|how many views (?:do i have|did i get|have i got|do my shorts have)", c):
        import clip_plan
        say(clip_plan.channel_line())
    elif re.fullmatch(r"how much (?:free )?(?:storage|(?:disk |hard drive )?space|disk)(?: space)? (?:is (?:left|free|available)|do i have(?: left)?|have i got(?: left)?)(?: on (?:my|this|the) (?:pc|laptop|computer|disk|drive))?", c):
        disk = system_stats.get_disk_stats()
        say(f"{disk['free_gb']:.0f} gigabytes are free, out of {disk['total_gb']:.0f}." if disk else "I couldn't read the disk.")
    elif m := re.fullmatch(r"(?:set |turn )?(?:the )?volume (?:to |at )?(\d{1,3})(?: ?percent)?", c):
        pc.set_volume(int(m.group(1)))
    elif re.fullmatch(r"lock (?:my |the |this )?(?:pc|computer|laptop|screen)", c):
        pc.lock_pc()
    elif re.fullmatch(r"(?:take (?:a )?)?screen ?shot", c):
        print(f"[SCREENSHOT] {pc.screenshot()}")
        say("Screenshot saved in your Pictures folder.")
    elif re.fullmatch(r"(?:refresh|update|reload) (?:the |my )?apps?(?: list)?", c):
        say(f"I found {pc.refresh_index()} apps.")
    else:
        return False
    return True


def _navigate(c, say):
    if m := re.fullmatch(r"(?:set |save )?my (home|house|office|work|college|school)(?: address)? (?:is (?:at |in )?|to |as )(.+)", c):
        if len(m.group(2)) < 4 or re.match(r"(?:a|an|so|very|not|too|due|boring|hard|done)\b", m.group(2)):
            return False
        say(f"Saved. Your {nav.save_place(m.group(1), m.group(2))} is {m.group(2)}.")
        return True
    if m := re.fullmatch(r"(?:show |give |get |tell )?(?:me )?(?:the )?(?:directions?|route|navigation|way|navigate|drive|take me)"
                         r"(?: from (.+?))? to (.+)", c):
        origin, dest = m.group(1) or "", m.group(2)
        if not origin and (back := re.fullmatch(r"(.+?) from (.+)", dest)):
            dest, origin = back.groups()
    elif m := re.fullmatch(r"(?:take me|navigate|drive me|directions?) (home)", c):
        origin, dest = "", m.group(1)
    elif m := re.fullmatch(r"how (?:far|long)(?: is it| does it take| will it take| away)?(?: is)?(?: to (?:get|reach|go)(?: to)?| to)? (.+)", c):
        if not re.match(r"how far", c) and not re.search(r" to (?:get|reach|go)", c):
            return False
        dest, origin = m.group(1), ""
        if back := re.fullmatch(r"(.+?) from (.+)", dest):
            dest, origin = back.groups()
        if re.search(r"\b(moon|sun|mars|star|planet|space|galaxy)\b", dest):
            return False
        dest, _ = nav.split_mode(dest)
        nav.directions(dest, _here(origin), speak=say, open_map=False)
        return True
    elif m := re.fullmatch(r"(?:find |show |open |search )?(?:me )?(?:for )?(?:a |an |the |some )?(.+?) (?:near me|nearby|around me|near here)", c) \
            or re.fullmatch(r"(?:where(?:s| is) |find |show me )?(?:the )?(?:nearest|closest) (.+)", c):
        what = re.sub(r"^(?:.*\bme )?(?:(?:the|a|some) )?(?:nearest |closest )?", "", m.group(1))       # "possess me the ...": only what comes after "me"
        webbrowser.open(nav.nearby_url(what))
        say(f"Here are {what} options near you.")
        return True
    elif m := re.fullmatch(r"(?:show|find|open)(?: me)? (.+?) (?:on|in) (?:the |google )?maps?", c):
        webbrowser.open("https://www.google.com/maps/search/" + quote_plus(nav.expand(m.group(1))))
        say(f"Here's {m.group(1)} on the map.")
        return True
    else:
        return False
    dest, mode = nav.split_mode(dest)
    nav.directions(dest, _here(origin), mode, speak=say)
    return True


def _here(origin):
    return "" if origin in ("here", "my location", "my current location", "current location") else origin


_NOT_A_SEARCH = re.compile(r"(?:my|our) |(?:(?:the|a) )?(?:files?|e?mails?|inbox|folders?|calendar|notes?|reminders?|memor(?:y|ies))\b")


def _search(c, say):
    """A search on the site you name, else on the one you're looking at or that he just opened, in that same tab"""
    sites, what = "|".join(recent.SEARCH), "(?P<what>.+?)"
    m = (re.fullmatch(rf"(?:search(?: up| for)*|look (?:up|for)|find|pull up) {what} (?:on|in) (?P<site>{sites})", c)
         or re.fullmatch(rf"(?:search )?(?:on )?(?P<site>{sites}) (?:(?:search )?for|search) {what}|search (?:on )?(?P<site2>{sites}) (?P<what2>.+)", c)
         or re.fullmatch(rf"(?P<site>google) {what}", c))
    if m:
        groups = m.groupdict()
        site, what = groups["site"] or groups["site2"], groups["what"] or groups["what2"]
        if what.split()[0] in ("maps", "drive", "docs", "earth", "calendar", "sheets"):
            return False
    else:
        m = re.fullmatch(rf"(?P<verb>search(?: up| for)*|look (?:up|for)|pull up)(?: (?:on |in )?there for)? {what}(?: (?:on|in) (?:there|it|that(?: site| tab)?)| there)?", c)
        if not m or _NOT_A_SEARCH.match(m["what"]):
            return False
        what, site = re.sub(r"^(?:the web|the internet|online) for ", "", m["what"]), recent.site()
        if not site and not m["verb"].startswith("search"):
            return False                       # "look up ...": the AI answers it
        site = site or "google"
    if re.fullmatch(r"(?:it|that|this|them|those)(?: up)?", what):
        return False                           # the AI knows from the conversation what "it" is
    jarvis_events.emit("intent", name="youtube" if site == "youtube" else "quick")
    recent.search(what, site)
    if site != "youtube":
        say(f"Searching {site.title()} for {what}.")
        return True
    found = _remember(_top_videos(what))
    say(f"The top result is {found[0]['title']}, by {found[0].get('channel') or 'an unknown channel'}. Say play the first one to watch it." if found
        else f"Here's YouTube for {what}.")
    return True


def _remember(found):
    if found:
        recent.results[:] = [(v["title"], "https://www.youtube.com/watch?v=" + v["id"]) for v in found]
    return found


def _play(c, say):
    """"play lofi on youtube", or just "play lofi" while YouTube is what you have open"""
    m = re.fullmatch(r"(?:play|watch|put on) (.+) (?:on|in|from) youtube", c)
    if not m and recent.site() == "youtube":
        m = re.fullmatch(r"(?:play|watch|put on) (?!.*\b(?:spotify|songs?|music|games?|trivia|questions|playlist|tag|paper)\b)(.+)", c)
    if not m:
        return False
    jarvis_events.emit("intent", name="youtube")
    found = _remember(_top_videos(m[1]))
    if found:
        recent.go(recent.results[0][1], "youtube")
        say(f"Playing {found[0]['title']}.")
    else:
        recent.search(m[1], "youtube")
        say(f"Here's YouTube for {m[1]}.")
    return True


def _top_videos(query):
    """The first results, without using up the YouTube quota your uploads need"""
    try:
        import yt_dlp
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True, "socket_timeout": 8}) as y:
            return [v for v in y.extract_info(f"ytsearch3:{query}", download=False)["entries"] if v.get("id") and v.get("title")]
    except Exception as e:
        print(f"[YOUTUBE] Search failed: {type(e).__name__}")
        return []


def handle(command, say):
    """Run an instant command. `say(text)` speaks. Never raises."""
    try:
        text = _POLITE.sub("", (command or "").lower().strip()).strip(" .!?")
        text = re.sub(r"\s+(?:please|for me|jarvis)$", "", text)
        c = re.sub(r"\s+", " ", re.sub(r"[^\w\s,/&.-]+", "", text)).strip()
        if not c:
            return False
        from keyword_intents import detect
        if detect(c)["intent"] in ("daily_clips", "channel_management") or "http" in c:
            return False                       # clipping commands always go to their own workflow

        for pattern, combo, times in _KEYS:
            if pattern.fullmatch(c):
                pc.keys(combo, times)
                print(f"[QUICK] {combo}")
                return True
        if re.fullmatch(r"(?:how (?:long|much time) (?:have i|did i|was i|am i) .*(?:youtube|video|watch|netflix|stud|cod(?:e|ing)|instagram|reddit|social media|scroll).*|(?:my |what(?:s| is|'s) my )?screen time(?: today)?|what have i been doing(?: today| all day)?)", c):
            from companion.habits import today
            say(today.told(c))
            return True
        if _time_and_pc(c, say) or _navigate(c, say):
            return True
        # one show or film on Netflix: search it there, and click it
        if m := re.fullmatch(r"(?:open|launch|go to) netflix and (?:then )?(?:(?:open|play|find|put on|watch) )?((?:(?! and ).)+?) (?:on|in|within|inside) (?:it|netflix)"
                             r"|(?:open|launch|go to) netflix and (?:then )?(?:open|play|find|put on|watch) ((?:(?! and ).)+)"
                             r"|(?:open|play|put on|watch|start|find) (?:up )?((?:(?! and ).)+?) (?:on|in|within|inside|from) netflix", c):
            what = m[1] or m[2] or m[3]
            say(f"Opening {what} on Netflix.")
            recent.search(what, "netflix")
            if not hands.open_result(what, "netflix"):
                say(f"I searched Netflix for {what}, but couldn't click it. Netflix may be asking who's watching.")
            return True
        plain = c.replace("'", "")
        if recent.pick(plain, say) or recent.open_made(plain, say) or recent.what_happened(plain, say) or _play(c, say) or _search(c, say) or hands.handle(c, say):
            return True

        if re.fullmatch(r"close (?:this|the|current|this window|the window|current window|window)", c):
            if not pc.close_front_window():
                say("The window in front is a terminal or the desktop, so I left it open.")
            return True
        if m := re.fullmatch(r"(?:close|quit|exit) (?:the |my )?(.+?)(?: app| window)?", c):
            name = re.sub(r" tab$", "", m.group(1))
            done = None if c.endswith(" tab") else pc.close_app(name)
            if not done and hands.close_tab(name):
                say(f"Closed {name}.")
                return True
            if done is None:
                return False
            say(f"Closing {m.group(1)}." if done else f"{m.group(1)} isn't open.")
            return True
        if m := re.fullmatch(r"(?:switch|change|go back) to (?:the |my )?(.+?)(?: app| window)?", c):
            if pc.focus_app(m.group(1)):
                return True
            c = "open " + m.group(1)
        if m := re.fullmatch(r"(?:open|launch|start|run|go to|bring up|visit)(?: up)? (.+)", c):
            verb, target = c.split()[0], m.group(1)
            if verb in ("start", "run", "go") and not (
                    pc.find_app(target, loose=False) or pc.norm(target) in pc.SITES or pc.norm(target) in pc.FOLDERS):
                return False                   # "start a project", "go to dadar": let the AI decide
            site = pc.norm(target)
            if site in recent.SEARCH and (tab := pc.browser_tab(site)) and pc._to_front(tab):
                recent.opened(site, pc.SITES.get(site, ""))
                say(f"{target.title()} is already open. Here it is.")
                return True
            opened = pc.open_things(target)
            if opened:
                recent.opened(pc.norm(opened[-1]), pc.SITES.get(pc.norm(opened[-1]), ""))
                print(f"[QUICK] Opened {', '.join(opened)}")
                say(f"Opening {' and '.join(opened)}.")
                return True
        return False
    except Exception as e:
        print(f"[QUICK] {type(e).__name__}: {e} - using the normal route")
        return False
