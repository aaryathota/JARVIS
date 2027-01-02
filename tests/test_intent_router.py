import pytest

import ai
import intent_router as ir


@pytest.fixture(autouse=True)
def no_second_opinion(monkeypatch):
    monkeypatch.setattr(ai, "_ask_claude", lambda *a, **k: None)      # the real Claude made these tests random


def _fake(answer):
    ir._cache.clear()
    ir._call_groq = lambda prompt: answer


def test_greetings_and_thanks_need_no_ai_and_never_open_browser():
    ir._call_groq = lambda p: (_ for _ in ()).throw(AssertionError("AI must not be called"))
    for text in ("hello", "Thank you!", "good morning", "how are you"):
        r = ir.route(text)
        assert r["intent"] == "chat" and not r["open_browser"] and r["quick_reply"]


def test_only_big_topics_may_open_browser():
    _fake({"intent": "weather", "confidence": 0.95, "open_browser": True})
    assert ir.route("how hot is it")["open_browser"] is False
    _fake({"intent": "chat", "confidence": 0.95, "open_browser": True})
    assert ir.route("tell me a fun fact")["open_browser"] is False
    _fake({"intent": "research", "confidence": 0.9, "open_browser": True})
    assert ir.route("compare ev batteries in depth")["open_browser"] is True


def test_bad_or_shaky_answers_downgrade_to_chat():
    _fake({"intent": "made_up", "confidence": 0.99, "open_browser": True})
    assert ir.route("blah")["intent"] == "chat"
    _fake({"intent": "todo", "confidence": 0.2})
    assert ir.route("hmm")["intent"] == "chat"
    _fake({"intent": "stop_system", "confidence": 0.7})
    assert ir.route("close the door")["intent"] == "chat"


def test_ignore_needs_to_be_sure_and_never_applies_when_jarvis_is_named():
    _fake({"intent": "ignore", "confidence": 0.95})
    assert ir.route("haan main kal aa raha hun")["intent"] == "ignore"
    assert ir.route("jarvis main kal aa raha hun")["intent"] == "chat"
    _fake({"intent": "ignore", "confidence": 0.7})
    assert ir.route("how do i")["intent"] == "chat"


def test_ai_unavailable_returns_none_so_keywords_take_over(monkeypatch):
    ir._cache.clear()
    monkeypatch.setattr(ir, "_second_opinion", lambda prompt: None)
    ir._call_groq = lambda p: None
    assert ir.route("play some music") is None


def test_target_format_matches_existing_handlers():
    r = {"intent": "weather", "target": "Pune", "confidence": 0.9}
    assert ir.to_intent_data(r, "weather in pune")["target"] == "Pune"
    r = {"intent": "clip_live", "target": "", "confidence": 0.9}
    assert ir.to_intent_data(r, "clip https://youtu.be/x")["target"] == "clip https://youtu.be/x"


@pytest.mark.parametrize("command,intent", [
    ("remind me in 5 minutes to call mom", "reminder"), ("set a 10 minute timer", "reminder"),
    ("what are my reminders", "reminder"), ("cancel the reminder about mom", "reminder"),
    ("Jarvis, translate this to Hindi", "aiml"), ("how do you say thank you in japanese", "aiml"),
    ("is this message spam", "aiml"), ("what's in this picture", "aiml"), ("what's on my screen", "aiml"),
    ("explain this code", "developer"), ("debug this", "developer"), ("make a QR code", "media"),
    ("play twenty questions", "entertainment"),
    # these need the AI to decide
    ("remind me who won the world cup", None), ("what is in this song", None), ("check this out", None),
    ("explain black holes", None), ("i have twenty questions for you", None), ("play some jazz", None),
])
def test_clear_phrases_skip_the_ai(command, intent):
    assert ir._certain(command) == intent
