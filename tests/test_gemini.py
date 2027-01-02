"""Gemini steps in for Groq, and never learns anything about you. Nothing here asks the real one."""
import json
import types

import pytest

import about_me
import ai
import intent_router as ir
import long_memory


@pytest.fixture
def gemini(monkeypatch):
    sent = []
    reply = types.SimpleNamespace(ok=True, status_code=200, text="", json=lambda: {"choices": [{"message": {"content": reply.says}}]}, says="From Gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(ai.requests, "post", lambda url, **how: sent.append(how["json"]["messages"][0]["content"]) or reply)
    monkeypatch.setattr(ai, "_limits", {})
    monkeypatch.setattr(ai, "chosen", "auto")
    monkeypatch.setattr(ai, "_ask_groq", lambda *a, **k: None)
    monkeypatch.setattr(ai, "_ask_claude", lambda *a, **k: "From Claude")
    monkeypatch.setattr(ai, "uses_claude", lambda hard=False: hard)
    monkeypatch.setattr(ai, "get_context_for_query", lambda q: "SECRET TALK")
    monkeypatch.setattr(about_me, "facts", lambda q="": "SECRET FACTS")
    monkeypatch.setattr(long_memory, "context", lambda q: "SECRET MEMORY")
    reply.sent = sent
    return reply


def test_it_answers_general_questions_without_knowing_you(gemini):
    assert ai.ask_ai_text("how tall is mount everest", general=True) == "From Gemini"
    assert "everest" in gemini.sent[0] and "SECRET" not in gemini.sent[0]


@pytest.mark.parametrize("said", ["what is my name", "what did i do with my money", "summarise my emails", "what does this mean", "I am a scientist", "my sister is called Nina",
                                  "what is on my screen", "call 98765 43210", "is nina@example.com real", "what is the otp for the bank"])
def test_private_questions_go_to_claude(gemini, said):
    assert ai.ask_ai_text(said, general=True) == "From Claude" and not gemini.sent


def test_the_weather_is_no_secret():
    assert ai.may_leave("will it rain in Pune tomorrow") and not ai.may_leave("is it finished") and not ai.may_leave("will it rain at my meeting")


def test_everything_else_never_goes_there(gemini):
    assert ai.ask_ai("the text of a file") == "From Claude" and ai.ask_ai_text("write an invitation") == "From Claude" and not gemini.sent


def test_groq_comes_first(gemini, monkeypatch):
    monkeypatch.setattr(ai, "_ask_groq", lambda *a, **k: "From Groq")
    assert ai.ask_ai_text("how tall is mount everest", general=True) == "From Groq" and not gemini.sent


def test_it_understands_commands(gemini, monkeypatch):
    monkeypatch.setattr(ir, "_call_groq", lambda p: None)
    monkeypatch.setattr(ir, "_recent_context", lambda: "SECRET TALK")
    gemini.says = json.dumps({"intent": "weather", "target": "Pune", "confidence": .95})
    got = ir.route("will I need an umbrella in Pune tomorrow")
    assert got["intent"] == "weather" and got["target"] == "Pune" and "SECRET" not in gemini.sent[0]
    monkeypatch.setattr(ir.tasks, "current", lambda: types.SimpleNamespace(followup=True))      # overheard: may be somebody else
    ir.route("will we need an umbrella in Delhi tomorrow")
    assert len(gemini.sent) == 1


@pytest.mark.parametrize("code,text,rest", [(429, "PerMinute", 60), (429, "PerDay", 3600), (400, "bad key", 3600), (503, "", 0)])
def test_it_is_left_alone_when_the_limit_is_used_up(gemini, code, text, rest):
    gemini.ok, gemini.status_code, gemini.text = False, code, text
    assert ai.ask_ai_text("how tall is mount everest", general=True) == "From Claude"
    left = ai._limits.get(ai.GEMINI_MODEL, 0) - ai.time.monotonic()
    assert left < 0 if not rest else abs(rest - left) < 5
