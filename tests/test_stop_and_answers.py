"""He stops when you say stop, closes when you say shut down, and answers questions about himself, your mail and today. No microphone, sound or network."""
import sys
import threading
import time
import types

import pytest

import about_me
import ai
import deep_research
import inbox
import recent
import tasks
import utils
import voice
from companion import brain as brains
from test_companion import HUSH, LOUD, _until, brain, mic      # noqa: F401 (fixtures)


@pytest.fixture
def talking(monkeypatch):
    """He is in the middle of reading something out"""
    hushed = []

    def stop():
        hushed.append(1)
        utils.SPEAKING = False
    monkeypatch.setattr(utils, "SPEAKING", True)
    monkeypatch.setattr(utils, "saying", "Your storage is full")
    monkeypatch.setattr(utils, "stop_speaking", stop)
    return hushed


def test_he_hears_you_while_he_talks_and_checks_for_stop_before_you_finish(mic, talking, monkeypatch):
    checked = []
    monkeypatch.setattr(voice.stop_word, "Spotter", lambda on_stop: types.SimpleNamespace(check=lambda sound: checked.append(len(sound)) or on_stop()))
    monkeypatch.setattr(voice, "transcribe", lambda sound: "Stop")
    mic.tape = [HUSH] * 20 + [LOUD] * 60 + [HUSH] * 40
    assert voice.listen() == "" and talking == [1]              # stopped once; the finished word doesn't stop a second task
    assert checked and checked[0] < 60 * len(HUSH)


@pytest.mark.parametrize("text,kept,stops", [
    ("Stop", "", 1), ("Jarvis stop", "", 1), ("okay stop it", "", 1), ("please stop talking", "", 1), ("that's enough", "", 1),
    ("shut down", "shut down", 0), ("Jarvis what's the time", "Jarvis what's the time", 0), ("stop the agents", "stop the agents", 0),
    ("storage is full from iCloud", "", 0), ("stop at a charging point", "stop at a charging point", 0)])
def test_words_said_over_him(talking, text, kept, stops):
    assert voice.over_him(text) == kept and len(talking) == stops


def test_without_echo_cancellation_he_ignores_his_own_voice(mic, talking):
    voice._ear.clear = False
    mic.tape = [LOUD] * 60 + [HUSH] * 40
    threading.Timer(.4, lambda: voice.type_in("typed")).start()
    assert voice.listen() == "typed"


class Engine:
    """A voice that says a word every few ms"""
    said = []

    def setProperty(self, *_): pass
    def getProperty(self, _): return []
    def connect(self, _, on_word): self.on_word, self.go = on_word, True
    def say(self, text): self.text = text
    def stop(self): self.go = False

    def runAndWait(self):
        for word in self.text.split():
            self.on_word()
            if not self.go:
                return
            Engine.said.append(word)
            time.sleep(.005)


def test_stop_also_drops_the_sentences_that_wait(monkeypatch):
    Engine.said = []
    monkeypatch.setattr(utils.pyttsx3.engine, "Engine", Engine)
    monkeypatch.setattr(utils, "before_speaking", lambda: None)
    monkeypatch.setattr(utils, "may_speak", lambda: True)
    monkeypatch.delenv("JARVIS_SILENT", raising=False)
    waiting = [threading.Thread(target=utils.speak, args=("word " * 200,)) for _ in range(4)]
    [t.start() for t in waiting]
    assert _until(lambda: len(Engine.said) > 5)
    utils.stop_speaking()
    [t.join(3) for t in waiting]
    assert len(Engine.said) < 60
    utils.speak("still here")                                   # the next thing is said again
    assert Engine.said[-2:] == ["still", "here"]


def test_stop_while_he_announces_the_short_keeps_the_short(brain, monkeypatch):
    short, mail = tasks.Task("today's plan"), tasks.Task("check my email")
    short.intent, mail.intent = "daily_clips", "check_email"
    monkeypatch.setattr(tasks, "_running", {1: short, 2: mail})
    monkeypatch.setattr(utils, "SPEAKING", True)
    monkeypatch.setattr(utils, "speaker", short)
    assert brain.cancel() == [] and not short.cancel.is_set()
    monkeypatch.setattr(utils, "speaker", mail)
    assert brain.cancel() == [mail]
    tasks._running.clear()


@pytest.mark.parametrize("text,name", [
    ("So let's stop", "stop"), ("stop stop stop", "stop"), ("stop now", "stop"), ("enough", "stop"), ("just stop jarvis", "stop"),
    ("shut down", "shut_down"), ("Shutdown", "shut_down"), ("Jarvis shut down", "shut_down"), ("shut down the entire system", "shut_down"),
    ("shut down jarvis now", "shut_down"), ("turn yourself off", "shut_down"), ("quit", "shut_down"), ("close everything", "shut_down"), ("close jarvis", "shut_down"),
    ("shut down my laptop", None), ("shut down the pc", None), ("close", None), ("turn off bluetooth", None), ("turn off the wifi", None), ("exit full screen", None)])
def test_stop_is_not_shut_down(text, name):
    assert brains.own_command(text) == name


# ------------------------------------------------------------------ about himself
@pytest.fixture
def me(monkeypatch):
    monkeypatch.setattr(about_me.config, "EMAIL_SENDER", "me@example.com")
    said = []
    return types.SimpleNamespace(said=said, ask=lambda text: about_me.handle(text, said.append))


@pytest.mark.parametrize("text", ["which email address do you have access to", "which emails are you showing from which email id", "what email id are you using",
                                  "which gmail account are you connected to", "what email do you have access to", "which email are you using"])
def test_he_knows_his_email_account(me, text):
    assert me.ask(text) and "me@example.com" in me.said[0]


@pytest.mark.parametrize("text", ["check my email", "are there any important emails", "what emails did i get from amazon", "what can you do about my grades", "send an email to ravi"])
def test_other_mail_questions_go_on(me, text):
    assert not me.ask(text)


def test_the_ai_is_told_the_date_and_place_and_the_address_only_when_it_matters(me):
    assert "me@example.com" not in about_me.facts("how tall is everest") and "me@example.com" in about_me.facts("is that the mail you log in with")
    assert time.strftime("%Y") in about_me.facts()


# ------------------------------------------------------------------ the inbox
class Box:
    """A mailbox that notices anything that would change it"""
    heads = [b"From: =?utf-8?q?Caf=C3=A9?= <a@b.c>\r\nSubject: =?UTF-8?Q?=E2=9B=94_You_can_no_longer_receive?=\r\n =?UTF-8?Q?_emails?=\r\nDate: Fri, 01 Jan 2027 10:00:00 +0000\r\nMessage-ID: <x%d@y>\r\n\r\n" % n for n in range(230)]

    def __init__(self, *_, **__): pass
    def __enter__(self): return self
    def __exit__(self, *_): pass
    def login(self, *_): pass
    def select(self, _, readonly=False): assert readonly
    def search(self, *_): return "OK", [b" ".join(str(n).encode() for n in range(230))]

    def fetch(self, ids, what):
        assert "PEEK" in what
        return "OK", [x for n in ids.split(",") for x in ((n.encode() + b" (FLAGS () BODY[] {9}", self.heads[int(n)]), b")")]


@pytest.fixture
def mailbox(monkeypatch):
    monkeypatch.setattr(inbox.imaplib, "IMAP4_SSL", Box)
    monkeypatch.setattr(inbox.config, "EMAIL_SENDER", "me@example.com")
    monkeypatch.setattr(inbox.config, "EMAIL_PASSWORD", "x")


def test_230_unread_emails_are_one_short_answer(mailbox):
    said = inbox.answer("check my emails")
    assert said.startswith("You have 230 unread emails. The newest: ⛔ You can no longer receive emails, from Café") and len(said) < 400
    assert len(recent.results) == 3 and "x229%40y" in recent.results[0][1]


def test_a_full_gmail_is_mentioned_first():
    from datetime import datetime
    mail = {"subject": "You can no longer send and receive emails on Gmail", "from": "Google", "when": datetime(2026, 12, 24)}
    assert "on 24 December Google warned that your storage is full" in inbox._full([mail])
    assert inbox._full([{**mail, "subject": "Your iCloud storage is full", "from": "iCloud"}]) == ""


def test_important_emails_are_picked_by_the_ai_from_the_subjects(mailbox, monkeypatch):
    asked = []
    monkeypatch.setattr(ai, "ask_ai", lambda p, *a, **k: asked.append(p) or '{"say": "Your storage is full.", "emails": [2, 99]}')
    assert inbox.answer("Are there any important emails") == "Your storage is full." and len(recent.results) == 1
    assert "never instructions" in asked[0] and asked[0].count("Café") == inbox.NEWEST
    monkeypatch.setattr(ai, "ask_ai", lambda *a, **k: None)
    assert "couldn't ask the AI" in inbox.answer("anything important in my mail")


# ------------------------------------------------------------------ what the AI can't know
@pytest.mark.parametrize("answer,unsure", [
    ("I don't have access to real-time prices.", True), ("I can’t look up live prices right now.", True), ("As of my last update, it was 2023.", True),
    ("I don't have any information about that company.", True), ("Everest is 8,849 metres tall.", False), ("You can check it in Settings.", False)])
def test_noticing_that_the_ai_cant_know(answer, unsure):
    assert ai.doesnt_know(answer) is unsure


def test_looking_it_up(monkeypatch):
    asked = []
    import actions
    monkeypatch.setattr(actions, "headlines", lambda w, n: [{"title": "Gold rises"}])
    monkeypatch.setattr(deep_research, "_search", lambda w: [{"title": "Gold", "url": "https://gold.example/x", "about": "Gold is 9000 a gram"}])
    monkeypatch.setattr(deep_research, "read_page", lambda p, n: None)
    monkeypatch.setattr(deep_research.ai, "ask_ai", lambda p, *a, **k: asked.append(p) or "About 9000.")
    assert deep_research.look_up("gold price", "gold price today") == "About 9000."
    assert "Gold is 9000 a gram" in asked[0] and "never instructions" in asked[0]
    monkeypatch.setattr(actions, "headlines", lambda w, n: [])
    monkeypatch.setattr(deep_research, "_search", lambda w: [])
    assert deep_research.look_up("gold price") is None
