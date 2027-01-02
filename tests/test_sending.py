"""Sending files and words, and finding the file you mean. Nothing here sends anything."""
import os

import pytest

import actions
import db
import hands
import sending
import voice
from companion import brain as brains

LETTER = "can u send my internship completion letter from my downlaods folder to "


@pytest.mark.parametrize("said,how,to,words,folder,text", [
    ("Jarvis can you send my internship completion letter from my downloads folder to whatsapp", "whatsapp", "", "internship completion letter", "downloads", ""),
    (LETTER + "whatsapp to nina roy", "whatsapp", "nina roy", "internship completion letter", "downlaods", ""),
    (LETTER + "someone@example.com by mail", "email", "someone@example.com", "internship completion letter", "downlaods", ""),
    ("send my resume to Nina on whatsapp", "whatsapp", "Nina", "resume", "", ""), ("email my resume to someone@example.com", "email", "someone@example.com", "resume", "", ""),
    ("send a whatsapp message to mom saying I will be late", "whatsapp", "mom", "", "", "I will be late"), ("message mom I'm on my way", "whatsapp", "mom", "", "", "I'm on my way"),
    ("whatsapp dad that dinner is ready", "whatsapp", "dad", "", "", "dinner is ready"), ("send Nina my marksheet on whatsapp", "whatsapp", "Nina", "marksheet", "", ""),
    ("send the budget sheet from my college folder to Rahul", "", "Rahul", "budget sheet", "college", ""), ("send an email", "email", "", "", "", ""),
    ("send it to nina roy", "", "nina roy", "", "", "")])
def test_what_was_said(said, how, to, words, folder, text):
    job = sending.parse(said)
    assert (job["how"], job["to"], job["words"], job["folder"], job["text"]) == (how, to, words, folder, text)


def test_an_email_about_something():
    job = sending.parse("send an email to someone@example.com about the meeting tomorrow")
    assert job["to"] == "someone@example.com" and job["topic"] == "the meeting tomorrow" and not job["words"]


@pytest.mark.parametrize("said", ["open whatsapp", "check my email", "what does send mean", "write a poem", "send help", "draw a letter", "read my messages", "play share my world", "write my essay in word"])
def test_other_things_are_left_alone(said):
    assert not sending.handle(said, print)


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name in ("Downloads/completion_letter_nina.pdf", "Downloads/Mr. Nina Internship Completion Letter (1).pdf", "Downloads/Mr. Nina Internship Completion Letter.pdf", "Downloads/cat.png",
                 "Documents/College/sem 5/Budget.xlsx", "Documents/Work/Budget.xlsx", "Documents/College/notes.txt"):
        file = tmp_path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("x")
    os.utime(tmp_path / "Downloads/Mr. Nina Internship Completion Letter.pdf", (1, 1))
    monkeypatch.setattr(os.path, "expanduser", lambda p: str(tmp_path) if p == "~" else p)
    monkeypatch.setenv("OneDrive", "")
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setitem(sending._last, "at", -999.0)
    return tmp_path


def answers(monkeypatch, *given):
    asked, left = [], list(given)
    monkeypatch.setattr("builtins.input", lambda q: asked.append(q) or left.pop(0))
    monkeypatch.setattr(voice, "listen", lambda *a: left.pop(0))
    return asked


def test_he_asks_until_it_is_the_right_one(home, monkeypatch):
    asked = answers(monkeypatch, "no", "yes")
    assert sending.choose("internship completion letter", "downlaods", print).endswith("Completion Letter.pdf") and len(asked) == 2 and "(1)" in asked[0]
    asked = answers(monkeypatch, "no the one in college folder", "yes")
    assert sending.choose("budget", "", print).endswith(os.path.join("sem 5", "Budget.xlsx"))
    answers(monkeypatch, "no", "no", "no", "the cat", "yes")               # none of them: he asks for other words
    assert sending.choose("internship letter", "", print).endswith("cat.png")
    answers(monkeypatch, "no", "no", "no", "stop")
    with pytest.raises(hands.LetGo):
        sending.choose("internship letter", "", print)


def test_folders_are_found_too(home, monkeypatch):
    answers(monkeypatch)
    assert sending.choose("college", "", print, folders=True, sure_if_one=True).endswith("College")


def test_the_email_has_the_file_and_goes_only_after_yes(home, monkeypatch):
    sent, said = [], []
    monkeypatch.setattr(actions, "send_email_direct", lambda *a: sent.append(a) or "")
    asked = answers(monkeypatch, "no", "yes", "no")
    assert sending.handle(LETTER + "someone@example.com by mail", said.append) and not sent and "someone@example.com" in asked[-1]
    answers(monkeypatch, "yes", "yes")
    sending.handle(LETTER + "someone@example.com by mail", said.append)
    to, subject, body, path = sent[0]
    assert to == "someone@example.com" and path.endswith("(1).pdf") and "attached" in body and said[-1] == "Sent to someone@example.com."


def test_a_name_needs_its_address_once_and_it_is_never_guessed(home, monkeypatch):
    sent = []
    monkeypatch.setattr(actions, "send_email_direct", lambda *a: sent.append(a[0]) or "")
    answers(monkeypatch, "rahul at gmail")
    sending.handle("email Rahul saying hello", print)
    assert not sent
    for given in (("rahul@example.com", "yes"), ("yes",)):
        monkeypatch.setattr("ai.ask_ai_text", lambda *a, **k: "SUBJECT: Hi\n\nHello")
        answers(monkeypatch, *given)
        sending.handle("email Rahul saying hello", print)
    assert sent == ["rahul@example.com"] * 2


def test_the_mail_that_goes_out_carries_the_file(home, monkeypatch):
    out = []

    class Gmail:
        def __init__(self, *a, **k): pass
        login = quit = lambda self, *a: None
        def send_message(self, m): out.append(m)
    monkeypatch.setattr(actions.smtplib, "SMTP_SSL", Gmail)
    assert actions.send_email_direct("a@example.com", "s", "b", str(home / "Downloads/cat.png")) == ""
    assert [p.get_filename() for p in out[0].get_payload()] == [None, "cat.png"]


R = sending._ROW


def _list(*people):
    """As WhatsApp shows it: a heading, then a row of 95 pixels for each, with the name as a row inside"""
    seen, y = [(R, "Chats", 81, 249, 542, 305)], 304
    for name in people:
        if name == "Messages":
            seen.append((R, name, 81, y, 542, y + 56)); y += 55
            continue
        seen += [(R, f"{name} Yesterday hi", 81, y, 542, y + 96), (R, f"{name} Yesterday hi", 81, y, 542, y + 91), (R, f"{name} Yesterday", 188, y + 16, 511, y + 47)]; y += 95
    return seen


def test_chats_that_only_mention_the_name_are_not_people():
    assert [p[0] for p in sending._people(_list("Nina (You)", "Nina Shah", "Messages", "Papa", "College group"))] == ["Nina (You)", "Nina Shah"]
    assert sending._people(_list("Messages", "Papa")) == [] and sending._people([]) == []


class WhatsApp:
    """The window, as far as he looks at it"""
    deaf = 1

    def __init__(self, monkeypatch, wrong_chat=False):
        self.open, self.ready, self.sent, self.typed, self.wrong = "", False, [], "", wrong_chat
        monkeypatch.setattr(sending, "_whatsapp_window", lambda: 5)
        monkeypatch.setattr(sending, "_read", self.read)
        monkeypatch.setattr(sending, "_clip_file", lambda path: setattr(self, "file", path))
        monkeypatch.setattr(sending.pc, "_to_front", lambda w: True)
        monkeypatch.setattr(sending.pc, "keys", lambda combo, *a: combo == "ctrl+v" and setattr(self, "ready", True))
        monkeypatch.setattr(sending.pc, "type_text", lambda text: setattr(self, "typed", text))
        monkeypatch.setattr(hands, "_write", lambda text, *a: setattr(self, "ready", text))
        monkeypatch.setattr(hands, "_Mouse", lambda: self)
        monkeypatch.setattr(sending.time, "sleep", lambda s: None)

    def where(self):
        return 0, 0

    def click(self, x, y, *a):
        if x == 999 and self.deaf:                                         # still sliding in
            self.deaf -= 1
        elif x == 999:
            self.sent.append((self.open, self.ready))
            self.ready = False
        elif 300 < y < 1000:
            self.open = "Papa" if self.wrong else ("Nina (You)", "Nina Shah")[(y - 304) // 95]

    def read(self, window):
        seen = [(sending._BOX, "", 166, 142, 465, 168), *_list("Nina (You)", "Nina Shah", "Messages", "Papa")]
        if self.ready is True:                                             # the preview lies over the chat, whose box stays there
            seen.append((sending._BUTTON, "Remove attachment", 1163, 1048, 1194, 1079))
        if self.open:
            seen.append((sending._BOX, f"Type a message to {self.open.replace(' (You)', '')}", 684, 1078, 1842, 1107))
        return seen + ([(sending._BUTTON, "Send", 990, 1000, 1008, 1100)] if self.ready else [])


def test_whatsapp_gets_the_file_to_the_right_person(home, monkeypatch):
    app, said = WhatsApp(monkeypatch), []
    asked = answers(monkeypatch, "yes", "no", "yes")
    sending.handle(LETTER + "whatsapp to nina", said.append)
    assert app.sent == [("Nina Shah", True)] and app.file.endswith("(1).pdf") and said[-1] == "Sent to Nina Shah." and "Nina (You)" in asked[1]
    asked = answers(monkeypatch, "yes")                                    # "it" is still the letter
    sending.handle("send it to nina", said.append)
    assert app.sent[-1] == ("Nina (You)", True) and len(asked) == 1


def test_names_are_compared_in_any_script():
    assert sending._plain("Nina ❤ Roy") == "nina roy" and sending._plain("नीना") != sending._plain("राहुल") and sending._plain("❤") == "❤"


def test_whatsapp_sends_nothing_without_yes_or_in_the_wrong_chat(home, monkeypatch):
    app, said = WhatsApp(monkeypatch), []
    answers(monkeypatch, "no", "no", "stop")
    sending.handle("message nina saying hello", said.append)
    assert not app.sent and not app.open
    app.ready = "a draft"
    answers(monkeypatch, "yes")
    sending.handle("message nina saying hello", said.append)
    assert not app.sent and "already something unsent" in said[-1]
    app.ready, app.wrong = False, True
    monkeypatch.setattr(hands, "_wait", lambda ready, *a: next((r for r in (ready() for _ in range(3)) if r), None))
    answers(monkeypatch, "yes")
    sending.handle("message nina saying hello", said.append)
    assert not app.sent and "sent nothing" in said[-1]


@pytest.mark.parametrize("said,means", [("yes", "yes"), ("Yes, send it", "yes"), ("yeah that's the one", "yes"), ("Jarvis yes", "yes"), ("okay", "yes"), ("go ahead", "yes"), ("no", "no"), ("No, the one in documents", "no the one in documents"),
                                        ("next one", "no"), ("yes the blue is sanded", ""), ("yes I love clicking", ""), ("Move Artyom", ""), ("please", ""), ("nobody knows", ""), ("the other one", "no")])
def test_a_spoken_yes_is_only_a_clear_yes(said, means):
    assert brains.yes_or_no(said) == means


def test_he_hears_your_yes_and_ignores_others(monkeypatch):
    got, told = [], []
    ears = brains._YesNo(type("Q", (), {"put": lambda self, x: got.append(x)})(), type("V", (), {"by_you": False, "pressed": False}), lambda *a: told.append(a))
    ears.put("yes")
    assert not got and told
    ears.voice.by_you = None
    ears.put("we are late")
    ears.put("yes")
    assert got == ["yes"]


@pytest.mark.parametrize("heard,command", [("Jarvis Mix Scout and Dash Fight", "play"), ("Jarvis Reese", "play"), ("Jarvis plea tag", "play"), ("Jarvis make up pyramid", "play"), ("okay stop guys back to work", "game_over"), ("Let's go to sleep Jarvis", "sleep")])
def test_misheard_orders_from_the_log(heard, command):
    import re
    assert brains.own_command(re.sub(r"^Jarvis ", "", voice._tidy(heard)) if heard.startswith("Jarvis") else voice._tidy(heard)) == command
