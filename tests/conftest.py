"""For every test: nothing remembered from the test before, your real browser windows and history left alone, and no AI asked to check anything"""
import os

import pytest

os.environ["GEMINI_API_KEY"] = ""                     # before .env is read: no test asks the real one

@pytest.fixture(autouse=True)
def fresh(monkeypatch, tmp_path):
    import ai
    import checker
    import conversation_memory
    import desktop_control as pc
    import hands
    import jarvis_events
    import recent
    monkeypatch.setattr(conversation_memory, "CONV_FILE", str(tmp_path / "talk.json"))
    empty = conversation_memory.ConversationMemory()
    monkeypatch.setattr(conversation_memory, "get_memory", lambda: empty)
    monkeypatch.setattr(pc, "browser_tab", lambda site: None)
    monkeypatch.setattr(pc, "site_in_front", lambda sites: "")
    monkeypatch.setattr(hands, "BOXES", {})            # searches open directly: no real typing
    monkeypatch.setattr(hands, "windows", lambda: [])
    monkeypatch.setattr(hands.jarvis_events, "editing", -999)
    monkeypatch.setattr(hands, "_worked", ["", -999])
    monkeypatch.setattr(hands, "find_window", lambda name: None)
    monkeypatch.setattr(ai, "stream_claude", lambda *a, **k: iter(()))
    monkeypatch.setattr(jarvis_events, "_listeners", jarvis_events._listeners[:])
    monkeypatch.setattr(checker, "_problems", lambda *a, **k: None)
    for name, value in {"_site": ("", 0.0), "searched": ("", 0.0), "weather": ("", 0.0), "results": [], "last_open": None, "last_command": ("", "")}.items():
        monkeypatch.setattr(recent, name, value)
