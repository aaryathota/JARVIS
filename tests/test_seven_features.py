"""The self-check, design critic, website tester, client desk, voice quiz, phone link and the lessons from earlier Shorts"""

import json
import os
import time
from datetime import date, datetime, timedelta

import pytest

import analytics
import clients
import critic
import db
import learned
import phone
import quiz
import selfcheck
import site_test


@pytest.fixture(autouse=True)
def own_database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()


@pytest.fixture
def said():
    return []


@pytest.fixture
def answers(monkeypatch):
    """What you answer, one after the other"""
    import voice
    given = []
    monkeypatch.setattr(voice, "listen", lambda *a: given.pop(0) if given else "")
    return given


@pytest.fixture
def yes(monkeypatch):
    import sending
    asked, replies = [], []
    monkeypatch.setattr(sending, "sure", lambda q: (asked.append(q) or (replies.pop(0) if replies else False), ""))
    return asked, replies


# ---------------------------------------------------------------- self-check
DAY = date(2027, 1, 2)
LOG = """2027-01-02 10:00:00 INFO [You said:] Jarvis open the moon app
2027-01-02 10:00:02 INFO [SPEAK OUT LOUD] I couldn't find moon app...
2027-01-02 10:01:00 INFO [You said:] maximize the quarter
2027-01-02 10:01:00 INFO [IGNORED] Said without his name: maximize the quarter
2027-01-02 10:02:00 INFO [You said:] my friend went home already
2027-01-02 10:02:00 INFO [IGNORED] Not meant for JARVIS
2027-01-02 10:03:00 INFO [You said:] Jarvis play some lofi
2027-01-02 10:03:01 INFO [SPEAK OUT LOUD] Playing lofi...
2027-01-02 10:04:00 INFO [You said:] Jarvis start the big show
2027-01-02 10:04:20 INFO [You said:] Jarvis start a big show
2027-01-02 10:05:00 INFO [OFFICE] AttributeError: nothing there
2027-01-02 10:06:00 INFO [ROUTER] x failed: RateLimitError: Error code: 429
2027-01-01 10:00:00 INFO [You said:] Jarvis open the sun app
2027-01-01 10:00:02 INFO [SPEAK OUT LOUD] I couldn't find sun app...""".splitlines()


def test_the_log_shows_what_went_wrong_that_day():
    found, errors = selfcheck.missed(DAY, LOG)
    assert [f[0] for f in found] == ["Jarvis open the moon app", "maximize the quarter", "Jarvis start the big show"]
    assert errors == {"AttributeError in office": 1}


def test_what_you_meant_is_learned(monkeypatch, said, answers):
    monkeypatch.setattr(selfcheck, "missed", lambda day: ([("Jarvis open the moon app", "x"), ("big show", "y"), ("third thing", "z")], {}))
    answers += ["stop"]
    answers[:0] = ["I meant open Spotify", "skip"]
    assert selfcheck.handle("Jarvis, what went wrong today?", said.append)
    assert learned.skills() == {"third thing": "open Spotify"}       # the newest is asked first; the second was skipped, and at the third you stopped
    assert learned.find("jarvis third thing") == "third thing"


@pytest.mark.parametrize("text,is_it", [("what went wrong today", True), ("check yourself", True), ("go through your logs", True), ("what did you miss yesterday", True), ("what went wrong with my code", False), ("check my email", False)])
def test_when_the_self_check_is_meant(text, is_it):
    assert bool(selfcheck._ASKED.fullmatch(text)) == is_it


# ---------------------------------------------------------------- website tester
def _seen(**more):
    return {"sideways": False, "viewport": True, "title": "T", "description": True, "headings": 1, "lang": True, "noalt": 0, "unnamed": 0, "height": 900} | more


def test_the_worst_problems_come_first_and_read_well():
    seen = {"phone": _seen(sideways=True, wide=["“Big”"], faint=["“Pale” 2.0:1"], faintN=1), "desktop": _seen(faint=["“Pale” 2.0:1"], faintN=3, headings=0)}
    found = site_test.problems(seen, [("https://a.test/x", "error 404")])
    assert [f[0] for f in found] == [3, 3, 2, 1]
    assert found[0][2] == ["phone"] and found[1][1] == "1 link leads nowhere" and found[2][1] == "3 texts are hard to read: too little contrast" and found[3][1] == "The page has no main heading"
    assert site_test.problems({"desktop": _seen()}, []) == []


@pytest.mark.parametrize("text,address", [("example dot com", "https://example.com"), ("example.com/shop", "https://example.com/shop"), ("localhost 3000", "http://localhost:3000"), ("http://a.test/b?c=1", "http://a.test/b?c=1")])
def test_a_spoken_address(monkeypatch, text, address):
    import builder
    monkeypatch.setattr(builder, "_projects", lambda: [])
    assert site_test.find(text, False) == (address, "")


def test_his_own_project_is_found_by_name(tmp_path, monkeypatch):
    import builder
    for name in ("Glow Nails", "Smart Notes"):
        (tmp_path / name).mkdir()
    (tmp_path / "Glow Nails" / "index.html").write_text("x")
    monkeypatch.setattr(builder, "_projects", lambda: [("Smart Notes", str(tmp_path / "Smart Notes")), ("Glow Nails", str(tmp_path / "Glow Nails"))])
    address, folder = site_test.find("my glow nails website", False)
    assert address.endswith("Glow%20Nails/index.html") and folder == str(tmp_path / "Glow Nails")


@pytest.mark.parametrize("text,is_it", [("test my site", True), ("test my website at example.com", True), ("check example.com", True), ("test my glow nails website", True), ("check my email", False), ("test me on history", False), ("check the weather", False), ("check the website builder", False)])
def test_when_the_tester_is_meant(monkeypatch, text, is_it):
    monkeypatch.setattr(site_test, "run", lambda *a: None)
    assert site_test.handle(text, print) == is_it


def test_the_report_escapes_what_the_page_says(tmp_path):
    page = site_test._report("https://a.test/<b>", {"desktop": _seen(title="<script>x</script>")}, [(3, "<img src=x>", ["desktop"], ["<svg onload=1>"])], str(tmp_path))
    text = open(page, encoding="utf-8").read()
    assert "<script>x" not in text and "<img src=x>" not in text and "<svg" not in text


# ---------------------------------------------------------------- design critic
@pytest.mark.parametrize("text,is_it", [("review this design", True), ("review my portfolio website", True), ("what's wrong with this page", True), ("what do you think of my design", True), ("critique example.com", True),
                                        ("what do you think of my friend", False), ("review my email", False), ("what's wrong with you", False)])
def test_when_the_critic_is_meant(monkeypatch, text, is_it):
    monkeypatch.setattr(critic, "review", lambda *a: None)
    monkeypatch.setitem(critic.last, "problems", [])
    assert critic.handle(text, print) == is_it


@pytest.mark.parametrize("text,numbers", [("fix the first and third", [1, 3]), ("fix 1 and 2", [1, 2]), ("fix all of them", [1, 2, 3]), ("fix the second one", [2]), ("fix the problems", [1, 2, 3]), ("fix number 3", [3]), ("fix one", [1]), ("fix the last paragraph", None), ("fix the project", None), ("fix 5", None)])
def test_which_problems_to_fix(monkeypatch, said, text, numbers):
    import designer
    orders = []
    monkeypatch.setattr(designer, "work", lambda order, say, design: orders.append((order, design)))
    monkeypatch.setattr(critic, "last", {"at": time.monotonic(), "problems": [{"problem": f"P{n}.", "fix": f"F{n}."} for n in (1, 2, 3)], "design": ("Glow", "key"), "project": None, "name": "Glow"})
    assert critic.handle(text, said.append) == bool(numbers)
    assert [n for n in (1, 2, 3) if orders and f"P{n}." in orders[0][0]] == (numbers or [])


def test_an_old_review_fixes_nothing(monkeypatch):
    monkeypatch.setattr(critic, "last", {"at": time.monotonic() - critic.FRESH - 1, "problems": [{"problem": "P", "fix": "F"}], "design": ("Glow", "key"), "project": None, "name": "Glow"})
    assert not critic.handle("fix all", print)


def test_only_a_proper_review_is_used():
    assert critic._said('Here: {"good": "Colours", "problems": [{"problem": "Tiny text", "fix": "16 px"}, {"problem": "no fix"}]}') == ("Colours", [{"problem": "Tiny text", "fix": "16 px"}])
    assert critic._said('{"good": "Colours", "problems": [{"problem": "Tiny text", "fix": "16 px"}]}') == ("Colours", [{"problem": "Tiny text", "fix": "16 px"}])
    assert critic._said(None) == ("", [])


# ---------------------------------------------------------------- client desk
def test_a_client_from_start_to_finish(said, yes):
    say = said.append
    for text in ("Jarvis, add client nina roy for a cafe website", "Nina owes me 15,000 by yesterday", "I promised Nina the mockup by tomorrow", "the deadline for Nina is 20 January"):
        assert clients.handle(text, say), text
    assert clients.names() == ["Nina Roy"]
    kinds = {i["kind"]: i for i in clients.open_items()}
    assert kinds["payment"]["amount"] == 15000 and kinds["promise"]["text"] == "the mockup" and kinds["promise"]["due"] == (date.today() + timedelta(days=1)).isoformat()
    assert kinds["deadline"]["due"].endswith("-01-20")
    assert clients.handle("who do I need to follow up with", say) and "Nina Roy" in said[-1] and "₹15,000" in said[-1] and "the mockup" in said[-1]
    assert clients.handle("Nina paid me 5k", say) and "₹10,000" in said[-1]
    assert clients.handle("Nina has paid", say) and "all paid up" in said[-1]
    assert clients.handle("I sent Nina the mockup", say) and [i["kind"] for i in clients.open_items()] == ["deadline"]


@pytest.mark.parametrize("text", ["Mum owes me 50", "I promised Mum the recipe", "Rahul paid 500", "what about tomorrow", "tell me about black holes", "I sent mum the photo", "write a message to mum", "what about nina"])
def test_people_who_are_no_clients_are_left_alone(said, text):
    assert not clients.handle(text, said.append) and not said


def test_nothing_is_sent_to_a_client_without_your_yes(monkeypatch, said, yes):
    import sending
    sent = []
    monkeypatch.setattr(sending, "handle", lambda text, say: sent.append(text))
    clients.handle("add client Nina", said.append)
    clients.handle("Nina owes me 500", said.append)
    clients.handle("draft a follow up for Nina", said.append)
    assert not sent and "₹500" in said[-2]
    yes[1][:] = [True]
    clients.handle("draft a reminder for Nina", said.append)
    assert sent[0].startswith("whatsapp Nina saying Hi Nina")


def test_a_client_who_has_not_paid(said):
    clients.handle("add client Nina", said.append)
    clients.handle("Nina owes me 500", said.append)
    assert clients.handle("Nina still hasn't given me the money", said.append) and "₹500" in said[-1]
    assert not clients.handle("Mum still hasn't paid me", said.append)


def test_rupees_and_messages():
    assert [clients._money(n) for n in (500, 1500, 150000, 12345678)] == ["₹500", "₹1,500", "₹1,50,000", "₹1,23,45,678"]
    today = date(2027, 1, 3)
    item = {"kind": "payment", "text": "the logo", "amount": 2000, "due": "2027-01-01"}
    assert "₹2,000 for the logo was due 2 days ago" in clients.message("Nina Roy", [item], today)


# ---------------------------------------------------------------- quiz
def test_wrong_answers_come_back_until_you_know_them():
    q, today = {"question": "Q", "topic": "maths", "answer": "A"}, date(2027, 1, 3)
    quiz.keep(q, True, today)
    assert not quiz.due(all_of_them=True)             # right the first time: done
    quiz.keep(q, False, today)
    for days in (1, 3, 7, 14):
        assert not quiz.due(today=today + timedelta(days=days - 1))
        today += timedelta(days=days)
        back = quiz.due(today=today)
        assert len(back) == 1
        quiz.keep(back[0], True, today)
    assert not quiz.due(all_of_them=True)


def test_a_quiz(monkeypatch, said, answers):
    monkeypatch.setattr(quiz, "make", lambda topic, many, known=(): ([{"question": f"Q{n}", "answer": f"A{n}", "topic": topic} for n in range(3)], []))
    monkeypatch.setattr(quiz, "mark", lambda q, answer: (answer == "good", "Hm."))
    answers += ["good", "I don't know", "stop the quiz"]
    assert quiz.handle("Jarvis quiz me on operating systems", said.append)
    assert said[-1].startswith("1 out of 2") and [q["question"] for q in quiz.due(all_of_them=True)] == ["Q1"]


@pytest.mark.parametrize("text,topic", [("quiz me on databases", "databases"), ("quiz me from my notes on databases", "databases"), ("give me a quiz about the Mughal empire please", "Mughal empire"), ("test me on history", "history"), ("ask me some questions about Python", "Python")])
def test_the_subject_of_a_quiz(monkeypatch, text, topic):
    got = []
    monkeypatch.setattr(quiz, "run", lambda t, say, *a: got.append(t))
    assert quiz.handle(text, print) and got == [topic]


def test_marking_without_an_ai(monkeypatch):
    monkeypatch.setattr(quiz.ai, "ask_ai", lambda *a, **k: None)
    q = {"question": "What is a deadlock?", "answer": "Processes waiting forever for each other's resources"}
    assert quiz.mark(q, "when processes are waiting for resources of each other")[0] and not quiz.mark(q, "a kind of hair")[0]


# ---------------------------------------------------------------- phone
@pytest.fixture
def telegram(monkeypatch):
    sent = []
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setattr(phone, "_call", lambda method, wait=15, files=None, **data: sent.append((method, data)) or {"username": "x_bot"})
    monkeypatch.setattr(phone, "start", lambda: None)
    monkeypatch.setattr("webbrowser.open", lambda url: True)
    phone._pairing.update(code="", until=0, tries=0)
    phone._offered.update(files=[], at=-999)
    return sent


def _from(who, text, kind="private"):
    phone._message({"from": {"id": who}, "chat": {"id": who if kind == "private" else -5, "type": kind}, "text": text})


def test_only_the_paired_phone_is_answered(telegram, said, monkeypatch):
    _from(7, "hello")
    assert not telegram                               # nobody is paired: silence
    phone.handle("connect my phone", said.append)
    telegram.clear()
    code = phone._pairing["code"]
    _from(7, code, "group")
    assert not phone.owner()
    _from(7, code[:3] + " " + code[3:])
    assert phone.owner() == 7 and "Connected" in telegram[-1][1]["text"]
    telegram.clear()
    _from(8, code), _from(8, "help"), _from(7, "help", "group")
    assert not telegram and phone.owner() == 7
    _from(7, "help")
    assert len(telegram) == 1
    _from(7, "disconnect")
    assert not phone.owner()


def test_guessing_the_code_ends_the_pairing(telegram, said):
    phone.handle("connect my phone", said.append)
    code = phone._pairing["code"]
    for n in range(phone.TRIES):
        _from(8, "000000" if code != "000000" else "111111")
    _from(8, code)
    assert not phone.owner() and not phone._pairing["code"]
    phone.handle("connect my phone", said.append)
    phone._pairing["until"] = time.monotonic() - 1
    _from(8, phone._pairing["code"])
    assert not phone.owner()


def test_files_for_the_phone(telegram, monkeypatch, tmp_path):
    import sending
    monkeypatch.setattr(os.path, "expanduser", lambda p: p.replace("~", str(tmp_path)))
    downloads = tmp_path / "Downloads"
    (downloads / "my secrets").mkdir(parents=True)
    for name in ("mockup.png", "mockup old.png", ".env", "passwords mockup.txt", "my secrets/mockup.txt"):
        (downloads / name).write_text("x")
    everything = [(str(p), p.is_dir()) for p in tmp_path.rglob("*")]
    monkeypatch.setattr(sending, "_everything", lambda *a: everything)
    listed = phone.answer("send me the mockup from my laptop", 7)
    assert "mockup.png" in listed and "password" not in listed and "secrets" not in listed
    number = next(line[0] for line in listed.splitlines() if "mockup.png" in line)
    assert phone.answer(number, 7) == "" and telegram[-1][0] == "sendDocument"
    assert phone.answer("9", 7).startswith("Pick")
    assert phone._allowed(str(downloads / ".env")) and phone._allowed(phone.__file__) and phone._allowed(r"C:\Windows\win.ini")


@pytest.mark.parametrize("text", ["delete my downloads", "shut down the pc", "open chrome", "whatsapp mum hello", "run my workflow", "pay 500"])
def test_the_phone_cannot_control_the_pc(telegram, text):
    assert phone.answer(text, 7).startswith("I don't do that")


def test_the_token_is_never_printed(monkeypatch, capsys):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abcSECRET")

    def fail(url, **_):
        raise phone.requests.ConnectionError(f"can't reach {url}")
    monkeypatch.setattr(phone.requests, "post", fail)
    assert phone._call("getMe") is None and "SECRET" not in capsys.readouterr().out


# ---------------------------------------------------------------- lessons from earlier Shorts
def _short(n, hook, length, views, hours=100):
    at = datetime.now().astimezone() - timedelta(hours=hours)
    with db.connect() as c:
        c.execute("INSERT INTO sources (video_id, channel_id, channel_name, title, url, published_at, duration_seconds, discovered_at) VALUES (?, 'c', 'n', 't', 'u', 'p', 1, 'd')", (f"s{n}",))
        clip = c.execute("INSERT INTO clips (source_video_id, start_seconds, end_seconds, hook_text) VALUES (?, 0, ?, ?)", (f"s{n}", length, hook)).lastrowid
        c.execute("INSERT INTO uploads (video_id, clip_id, title, hook, publish_time, source_channel) VALUES (?, ?, ?, ?, ?, 'One')", (f"v{n}", clip, f"Title {n}", hook, at.isoformat()))
        for seen in (1, views):
            c.execute("INSERT INTO metrics (video_id, captured_at, views, window) VALUES (?, ?, ?, 'plan')", (f"v{n}", (datetime.now().astimezone() + timedelta(seconds=seen)).isoformat(), seen))


def test_lessons_need_enough_shorts_and_a_clear_difference(said):
    for n in range(4):
        _short(n, "Why did he do it?", 30, 300)
    _short(50, "Too new?", 30, 9999, hours=5)
    assert analytics.guidance() == "" and analytics.handle("what works on my channel", said.append) and "Too early" in said[-1] and said[-1].startswith("Too early to say. 4")
    for n in range(4, 8):
        _short(n, "He did it again", 31, 100)
    text = analytics.guidance()
    assert "a question at the start than a statement at the start (3.0 times the views)" in text and "seconds" not in text
    assert analytics.handle("which shorts did best", said.append) and "3.0 times" in said[-1]


@pytest.mark.parametrize("text", ["what works best", "what did I do", "which restaurant is best"])
def test_other_questions_are_not_about_shorts(said, text):
    assert not analytics.handle(text, said.append)


# ---------------------------------------------------------------- they don't take each other's commands, or anybody else's
@pytest.mark.parametrize("text", ["open chrome", "what's the weather", "play some music", "draw a house in paint", "send my resume to Nina on whatsapp", "fix the project", "run trip plan workflow", "check my email", "remind me to call mum", "who are your agents",
                                  "make a website for a cafe", "what do you think of this song", "find my phone number", "add milk to my list", "tell me a joke", "test"])
def test_ordinary_commands_go_past_them(said, text, monkeypatch):
    monkeypatch.setitem(critic.last, "problems", [])
    assert not any(part.handle(text, said.append) for part in (selfcheck, critic, site_test, clients, quiz, phone, analytics)) and not said
