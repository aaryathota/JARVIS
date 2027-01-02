"""Instant commands: nothing here opens a program, presses a key or uses the network."""
import json

import pytest

import desktop_control as pc
import navigation as nav
import quick_commands as qc

APPS = {"Exodus": "exo", "Uninstall Zoom Workplace": "bad", "Zoom Workplace": "zoom", "Visual Studio Code": "code",
        "Google Chrome": "Chrome", "WhatsApp": "wa", "Opera Browser": "op", "Opera GX Browser": "gx",
        "Microsoft News": "news", "Notepad": "np", "Settings": "set", "Word": "word"}


@pytest.fixture
def did(monkeypatch, tmp_path):
    log = []
    pc._set_index(APPS)
    monkeypatch.setattr(pc, "launch", lambda app: log.append(("app", app[1])))
    monkeypatch.setattr(pc.webbrowser, "open", lambda url, **k: log.append(("web", url)))
    monkeypatch.setattr(pc.os, "startfile", lambda p: log.append(("file", p)), raising=False)
    monkeypatch.setattr(pc, "keys", lambda combo, times=1: log.append(("keys", combo)))
    monkeypatch.setattr(pc, "close_app", lambda n: log.append(("close", n)) or True)
    monkeypatch.setattr(pc, "windows_of", lambda name: [])
    monkeypatch.setattr(pc, "focus_app", lambda n: False)
    monkeypatch.setattr(nav, "PLACES_FILE", str(tmp_path / "places.json"))
    monkeypatch.setattr(nav, "route", lambda a, b: {"distance": "9.0 kilometres", "duration": "20 minutes", "steps": []})
    return log


@pytest.mark.parametrize("command,expected", [
    ("open exodus", ("app", "exo")),
    ("hey jarvis can you open the exodus app please", ("app", "exo")),
    ("open exodis", ("app", "exo")),
    ("launch vs code", ("app", "code")),
    ("open what's app", ("app", "wa")),
    ("open zoom", ("app", "zoom")),
    ("open opera gx", ("app", "gx")),
    ("switch to chrome", ("app", "Chrome")),
    ("open youtube", ("web", "https://www.youtube.com")),
    ("open exodus.com", ("web", "https://exodus.com")),
    ("open downloads", ("file", "shell:Downloads")),
    ("open bluetooth settings", ("file", "ms-settings:bluetooth")),
    ("close exodus", ("close", "exodus")),
    ("close the tab", ("keys", "ctrl+w")),
    ("volume up", ("keys", "volup")),
    ("stop the music", ("keys", "playpause")),
    ("search for cheap flights", ("web", "https://www.google.com/search?q=cheap+flights")),
    ("find petrol pump near me", ("web", nav.nearby_url("petrol pump"))),
    ("directions to gateway of india", ("web", nav.maps_url("gateway of india"))),
    ("take me to dadar by train", ("web", nav.maps_url("dadar", mode="transit"))),
    ("directions from andheri to dadar", ("web", nav.maps_url("dadar", "andheri"))),
])
def test_runs_instantly(did, command, expected):
    assert qc.handle(command, lambda t: None)
    assert did[0] == expected


@pytest.mark.parametrize("command", [
    "start today's youtube workflow with 3 videos", "run today's plan", "start uploading videos", "stop", "goodbye",
    "start a new project", "open study mode", "open the news", "what is a black hole", "play some jazz",
    "make shorts from https://youtube.com/watch?v=abc", "open dashboard", "how far is the moon",
    "my home is very messy", "close the door", "remind me to open exodus", "how long does it take to cook rice",
])
def test_left_for_the_ai(did, monkeypatch, command):
    monkeypatch.setattr(pc, "close_app", lambda n: None)
    assert not qc.handle(command, lambda t: None)
    assert did == []


def test_opens_two_apps(did):
    assert qc.handle("open exodus and notepad", lambda t: None)
    assert did == [("app", "exo"), ("app", "np")]


def test_saved_home(did):
    said = []
    assert qc.handle("take me home", said.append)
    assert did == [] and "my home is at" in said[0]
    assert qc.handle("my home is at Juhu Beach", said.append)
    assert json.load(open(nav.PLACES_FILE)) == {"home": "juhu beach"}
    assert qc.handle("take me home", said.append)
    assert did[0] == ("web", nav.maps_url("juhu beach"))
    assert qc.handle("how far is dadar", said.append)
    assert "9.0 kilometres from home" in said[-1]


def test_time_is_mumbai():
    from geolocation import get_user_location
    assert get_user_location()["timezone"] == "Asia/Kolkata"
    assert qc._clock().utcoffset().total_seconds() == 5.5 * 3600


def test_youtube_and_google_searches(monkeypatch):
    opened, said = [], []
    monkeypatch.setattr(qc.webbrowser, "open", opened.append)
    monkeypatch.setattr(qc, "_top_videos", lambda q: [{"id": "abc", "title": f"Best {q}", "channel": "Chan"}])
    for command in ("search youtube for cats", "youtube search cats", "search cats on youtube"):
        assert qc.handle(command, said.append) and opened[-1].endswith("search_query=cats") and "Best cats" in said[-1]
    assert qc.handle("play blinding lights on youtube", said.append) and opened[-1].endswith("watch?v=abc")
    monkeypatch.setattr(qc.recent, "_site", ("", 0))                  # he had YouTube open until now
    assert qc.handle("search for cats", said.append) and opened[-1] == "https://www.google.com/search?q=cats"
