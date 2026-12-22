"""
Navigation - directions, distances, nearby places and saved places.

Google Maps opens straight away (it uses your browser's own location as the start). When a start
is known - "from X to Y", or a saved home - JARVIS also speaks the distance, time and first turns,
using OpenStreetMap (Nominatim + OSRM: free, no key; driving times ignore traffic).

Saved places live in places.json, which is git-ignored because this repo is public.
"""

import json
import os
import re
import webbrowser
from functools import lru_cache
from urllib.parse import quote_plus, urlencode

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
PLACES_FILE = os.path.join(HERE, "places.json")
_UA = {"User-Agent": "voice-assistant/1.0"}
MODES = {"driving": "driving", "car": "driving", "drive": "driving", "bike": "two-wheeler",
         "walking": "walking", "walk": "walking", "foot": "walking", "cycling": "bicycling", "bicycle": "bicycling",
         "train": "transit", "bus": "transit", "metro": "transit", "transit": "transit",
         "public transport": "transit", "local": "transit"}
_ALIAS = {"house": "home", "my house": "home", "my home": "home", "office": "work", "my office": "work",
          "my work": "work", "college": "college", "my college": "college", "my school": "school"}


def places():
    try:
        with open(PLACES_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_place(name, address):
    name = _ALIAS.get(name, name)
    data = places()
    data[name] = address
    with open(PLACES_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return name


def expand(place):
    """'home' -> the saved address; anything else unchanged."""
    key = _ALIAS.get(place, place)
    return places().get(key, place)


def is_unsaved(place):
    key = _ALIAS.get(place, place)
    return key in ("home", "work", "college", "school") and key not in places()


def maps_url(destination, origin="", mode=""):
    q = {"api": 1, "destination": destination}
    if origin:
        q["origin"] = origin
    if mode:
        q["travelmode"] = mode
    return "https://www.google.com/maps/dir/?" + urlencode(q)


def nearby_url(what):
    return "https://www.google.com/maps/search/" + quote_plus(what + " near me")


def _lookup(params):
    r = requests.get("https://nominatim.openstreetmap.org/search", params=params, headers=_UA, timeout=6)
    r.raise_for_status()
    return r.json()


@lru_cache(maxsize=200)
def geocode(place):
    """(lat, lon) or None. A well-known place wins (Pune the city); otherwise the match around
    Mumbai is used (Station Road, a shop...). An obscure match far away is a wrong guess: None."""
    from geolocation import get_user_location
    loc = get_user_location()
    lat, lon = loc["latitude"], loc["longitude"]
    base = {"q": place, "format": "json", "limit": 1}
    hits = _lookup(base)
    if not hits or float(hits[0].get("importance") or 0) < 0.45:
        near = _lookup(dict(base, viewbox=f"{lon-0.6},{lat+0.6},{lon+0.6},{lat-0.6}", bounded=1))
        hits = near or [h for h in hits if abs(float(h["lat"]) - lat) + abs(float(h["lon"]) - lon) < 3]
    return (float(hits[0]["lat"]), float(hits[0]["lon"])) if hits else None


def _duration(seconds):
    minutes = max(1, round(seconds / 60))
    hours, minutes = divmod(minutes, 60)
    parts = ([f"{hours} hour{'s' * (hours != 1)}"] if hours else []) + \
            ([f"{minutes} minute{'s' * (minutes != 1)}"] if minutes else [])
    return " ".join(parts)


def _distance(metres):
    return f"{metres / 1000:.0f} kilometres" if metres >= 10000 else \
        f"{metres / 1000:.1f} kilometres" if metres >= 1000 else f"{round(metres, -1):.0f} metres"


def _turn(step):
    m, road = step["maneuver"], step.get("name") or ""
    kind, side = m["type"], (m.get("modifier") or "").replace("uturn", "u-turn")
    if kind in ("depart", "arrive"):
        return f"start on {road}" if kind == "depart" and road else ""
    if kind in ("roundabout", "rotary"):
        text = f"at the roundabout take exit {m.get('exit', 1)}"
    elif side == "straight" or kind == "new name":
        text = "continue straight"
    elif side == "u-turn":
        text = "make a U-turn"
    elif kind in ("merge", "fork", "on ramp", "off ramp"):
        text = f"keep {side}" if side else "keep going"
    else:
        text = f"turn {side}" if side else "continue"
    return text + (f" onto {road}" if road else "")


def route(origin, destination):
    """Driving route as {"distance", "duration", "steps"}, or None."""
    a = geocode(origin)
    b = geocode(destination) if a else None
    if not a or not b:
        return None
    url = f"https://router.project-osrm.org/route/v1/driving/{a[1]},{a[0]};{b[1]},{b[0]}"
    r = requests.get(url, params={"overview": "false", "steps": "true"}, headers=_UA, timeout=8)
    r.raise_for_status()
    best = r.json()["routes"][0]
    steps = []
    for s in best["legs"][0]["steps"]:
        text = _turn(s)
        if text:
            steps.append((text, s["distance"]))
    return {"distance": _distance(best["distance"]), "duration": _duration(best["duration"]), "steps": steps}


def split_mode(text):
    """'dadar by train' -> ('dadar', 'transit')"""
    m = re.search(r"\s+(?:by|on|via)\s+(" + "|".join(sorted(MODES, key=len, reverse=True)) + r")$", text)
    return (text[:m.start()].strip(), MODES[m.group(1)]) if m else (text.strip(), "")


def directions(destination, origin="", mode="", speak=print, open_map=True):
    """Open the route in Google Maps, then speak distance / time / first turns when a start is known."""
    for p in (destination, origin):
        if is_unsaved(p):
            speak(f"I don't know where your {_ALIAS.get(p, p)} is yet. Say: my {_ALIAS.get(p, p)} is at, "
                  "and then the address.")
            return
    spoken = destination
    start = expand(origin) if origin else ""
    dest = expand(destination)
    if open_map:
        webbrowser.open(maps_url(dest, start, mode))
    start = start or places().get("home", "")
    if not start or start == dest or mode not in ("", "driving"):
        speak(f"Directions to {spoken} are on your screen." if open_map else
              "Tell me where you're starting from, or save your home first. Say: my home is at, and then the address.")
        return
    try:
        info = route(start, dest)
    except Exception as e:
        print(f"[MAPS] Spoken route unavailable: {type(e).__name__}: {e}")
        info = None
    if not info:
        speak(f"Directions to {spoken} are on your screen." if open_map else f"I couldn't work out the distance to {spoken}.")
        return
    for i, (text, metres) in enumerate(info["steps"], 1):
        print(f"[MAPS] {i}. {text} ({_distance(metres)})")
    said = f"{spoken} is {info['distance']} from {origin or 'home'}, about {info['duration']} by car without traffic."
    if open_map and info["steps"]:
        said += " First, " + ", then ".join(t for t, _ in info["steps"][:3]) + ". The full route is on your screen."
    speak(said)
