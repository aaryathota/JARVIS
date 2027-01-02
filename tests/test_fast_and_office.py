"""Hearing on this PC, one AI request per command, his agents' names, older chats, Word and Excel"""
import types

import numpy as np
import pytest

import ai
import extras
import hands
import intent_router as ir
import long_memory
import office
import tasks
import voice

SOUND = (np.sin(np.arange(16000) / 9) * 9000).astype(np.int16).tobytes()


@pytest.fixture(autouse=True)
def no_limits(monkeypatch):
    monkeypatch.setattr(ai, "_limits", {})


# ---------------------------------------------------------------- hearing
@pytest.mark.parametrize("heard,text", [
    ("Jarvis Stop Jarvis Stop", "Jarvis Stop"), ("Isn't Vera your sub-agent? Isn't Vera your sub-agent? Isn", "Isn't Vera your sub-agent?"),
    ("no no", "no"), ("open chrome and open spotify", "open chrome and open spotify"), ("play bye bye bye", "play bye bye bye"), ("T-T-T-T-T-T-T-T-T", ""), ("Undo that " * 20, "Undo that"), ("Make the roof blue " * 9 + "Make the", "Make the roof blue"),
    ("Athens my son and my son and my son and my son and my son", ""), ("", "")])
def test_a_sentence_written_twice_is_heard_once(heard, text):
    assert voice._once(heard) == text


def test_sound_is_understood_here_and_groq_only_checks_unsure_ones_for_him(monkeypatch):
    asked = []
    client = types.SimpleNamespace(audio=types.SimpleNamespace(transcriptions=types.SimpleNamespace(
        create=lambda **k: asked.append(k["model"]) or types.SimpleNamespace(text="Jarvis, open Claude.", segments=[]))))
    client.with_options = lambda **_: client
    monkeypatch.setattr(ai, "_get_client", lambda: client)
    monkeypatch.setattr(voice, "_whisper", object())
    monkeypatch.setattr(voice, "pressed", False)
    for heard, sure, groq in (("Jarvis, open Chrome.", -.1, 0), ("the other people talk", -.9, 0), ("Jarvis open clot", -.9, 1)):
        asked.clear()
        monkeypatch.setattr(voice, "_read", lambda samples: (heard, sure))
        assert voice.transcribe(SOUND) and len(asked) == groq


def test_a_pause_starts_the_understanding_early(monkeypatch):
    reads = []
    monkeypatch.setattr(voice, "_whisper", object())
    monkeypatch.setattr(voice, "_read", lambda samples: reads.append(1) or ("Jarvis, stop.", -.1))
    voice._understand_early(SOUND)
    assert voice.transcribe(SOUND) == "Jarvis stop" and len(reads) == 1


# ---------------------------------------------------------------- the AI
class Limit(Exception):
    status_code = 429
    response = types.SimpleNamespace(headers={"retry-after": "300"})


def test_a_used_up_model_rests_and_the_next_one_answers(monkeypatch):
    asked = []

    def create(model, **_):
        asked.append(model)
        if model == ai.GROQ_MODELS[0]:
            raise Limit()
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content="<think>hm</think>hello"))])
    client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))
    client.with_options = lambda **_: client
    monkeypatch.setattr(ai, "_get_client", lambda: client)
    assert [ai._ask_groq("hi", 50), ai._ask_groq("hi", 50)] == ["hello"] * 2
    assert asked == [ai.GROQ_MODELS[0], ai.GROQ_MODELS[1], ai.GROQ_MODELS[1]]


def test_the_waiting_claude_is_used_once_and_replaced(monkeypatch):
    ready = types.SimpleNamespace(poll=lambda: None, communicate=lambda q, timeout: ("printed", None))
    again = []
    monkeypatch.setattr(ai, "_waiting", [ready])
    monkeypatch.setattr(ai, "keep_claude_ready", lambda: again.append(1))
    monkeypatch.setattr(ai, "_claude_program", lambda: "claude.exe")
    monkeypatch.setattr(ai.subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout="started", stderr=""))
    assert [ai._run_claude("q", False, True, 5)[0], ai._run_claude("q", False, True, 5)[0]] == ["printed", "started"] and again == [1]


def test_easy_chat_is_answered_by_the_request_that_understood_it(monkeypatch):
    chat = {"intent": "chat", "target": "", "confidence": .9, "hard": False, "search": "", "reply": "Forty two.", "remember": ""}
    monkeypatch.setattr(ir, "_call_groq", lambda prompt: dict(chat))
    assert ir.route("so what is six times seven then")["reply"] == "Forty two."
    chat["hard"] = True
    assert ir.route("so what is six times eight then")["reply"] == ""


def test_what_the_ai_noticed_needs_no_second_request(monkeypatch):
    monkeypatch.setattr(ai, "ask_ai", lambda *a, **k: pytest.fail("asked again"))
    kept = []
    monkeypatch.setattr(long_memory, "remember", lambda fact, *a, **k: kept.append(fact) or True)
    long_memory.learn("i study it at college and i love cricket", "The user loves cricket.")
    long_memory.learn("i study it at college and i love cricket", "")
    assert kept == ["The user loves cricket."]


# ---------------------------------------------------------------- agents
@pytest.mark.parametrize("said,does", [
    ("can you use vera to check others work", "check others work"), ("Sage, research cars", "research cars"), ("ask Penny to remind me at six", "remind me at six"),
    ("tell DJ to play lofi", "play lofi"), ("play dash dance", "play dash dance"), ("what does sage do", "what does sage do"), ("open scout website", "open scout website")])
def test_work_given_to_an_agent(said, does):
    assert tasks.for_agent(said) == does


def test_their_names_are_recognised():
    assert "Vera" in tasks.fix_agents("isn't Veera your sub agent") and tasks.fix_agents("ask saj to research cars") == "ask Sage to research cars"
    assert tasks.fix_agents("call Scott tomorrow about beera") != "" and tasks.fix_agents("the flipper movie") == "the flipper movie"
    for question in ("isnt veera your sub agent", "who is vera", "what does vera do", "do you know vera", "vera"):
        assert "Vera" in tasks.about_agents(question), question
    everyone = tasks.about_agents("who are your agents")
    assert all(name in everyone for name, _, _ in tasks.AGENTS.values())
    assert not any(map(tasks.about_agents, ("run my agents", "is penny coming to dinner", "what is the weather", "stop the agents", "who is the prime minister")))


@pytest.mark.parametrize("said,hers", [("check others work", True), ("check the others' work", True), ("check your work", True), ("are you sure", True), ("check my homework", False), ("check my emails", False)])
def test_vera_checks(said, hers, monkeypatch):
    checked = []
    monkeypatch.setattr(extras.checker, "last_answer", lambda say: checked.append(1))
    extras._sure("", said.replace("'", ""), print)
    assert bool(checked) == hers


# ---------------------------------------------------------------- older chats
def test_older_chats_are_found(monkeypatch):
    log = [{"role": r, "text": t, "created_at": f"2026-12-0{d}T10:00:00"} for d, r, t in (
        (1, "user", "which laptop is best for editing"), (1, "assistant", "The one with more memory."), (2, "user", "play some music"), (2, "assistant", "Playing."))]
    monkeypatch.setattr(long_memory, "chat", lambda n=0: log)
    found = long_memory.past("what did I ask you about the laptop last week")
    assert "more memory" in found and "Playing" not in found
    assert long_memory.past("which laptop is best") == ""


# ---------------------------------------------------------------- Word and Excel
@pytest.mark.parametrize("value,cell", [
    (5, 5), ("Rent", "Rent"), ("=SUM(B2:B5)", "=SUM(B2:B5)"), ("-5", "-5"), ("=cmd|'/c calc'!A1", "'=cmd|'/c calc'!A1"), ("+1+cmd|x", "'+1+cmd|x"),
    ('=WEBSERVICE("http://x")', "'=WEBSERVICE(\"http://x\")"), ("=[other.xlsx]A!A1", "'=[other.xlsx]A!A1"), (None, ""), ({"a": 1}, "")])
def test_only_safe_formulas_go_into_a_sheet(value, cell):
    assert office._value(value) == cell


@pytest.mark.parametrize("said,app", [
    ("make a budget sheet in excel for my hostel", "Excel"), ("write a leave letter in word", "Word"), ("create an excel sheet of my marks", "Excel"), ("write a report in word about sheet music", "Word"),
    ("make a google sheet of expenses", "Excel"), ("open excel", ""), ("write hello in notepad", ""), ("what is excel", ""), ("make a website", "")])
def test_office_work_is_recognised(said, app, monkeypatch):
    done = []
    monkeypatch.setattr(office, "work", lambda command, say: done.append(office._which(command)))
    monkeypatch.setitem(office._last, "undo", None)
    assert office.handle(said, print) == bool(app) and done == ([app] if app else [])


def test_a_new_file_or_the_open_one():
    assert all(map(office._NEW.search, ("write a leave letter in word", "make me a budget in excel", "a new sheet for marks")))
    assert not any(map(office._NEW.search, ("add a total row", "make a chart of it in excel", "make the second paragraph shorter", "make it formal")))


def test_undo_is_his_only_after_office_work(monkeypatch):
    said, undone = [], []
    book, other = types.SimpleNamespace(FullName="Marks"), types.SimpleNamespace(FullName="Yours")
    monkeypatch.setattr(office, "_app", lambda name, start: types.SimpleNamespace(Workbooks=[other, book]))
    monkeypatch.setattr(office, "_last", {"app": "Excel", "file": "Marks", "undo": undone.append})
    assert office.handle("undo that", said.append) and undone == [book] and said == ["Undone."]
    assert not office.handle("undo that", said.append)


def test_a_change_that_breaks_a_formula_is_taken_back_and_done_again(monkeypatch):
    tried, sheet = [], types.SimpleNamespace(ActiveSheet=None)
    monkeypatch.setattr(office, "change_sheet", lambda book, plan: tried.append(plan) or 1)
    monkeypatch.setattr(office, "_errors", lambda s: ["B5"] if tried and tried[-1] == "bad" else [])
    monkeypatch.setitem(office._last, "undo", lambda book: tried.append("undone"))
    monkeypatch.setattr(office, "_plan_change", lambda *a, **k: "good")
    office._change_and_check(sheet, "bad", "add books")
    assert tried == ["bad", "undone", "good"]


@pytest.mark.parametrize("said,address", [("e1:e7", "E1:E7"), ("$A$1:$B$3", "A1:B3"), ("B2", "B2"), ("A1:B2:C3", ""), ("A:A", ""), ("Sheet2!A1", ""), (None, "")])
def test_ranges_from_the_ai_are_checked(said, address):
    assert office._range(said) == address


def test_a_long_sheet_is_read_to_its_end_and_copied_formulas_once():
    def sheet(rows):
        cells = lambda r, c: types.SimpleNamespace(Address=f"${'ABC'[c - 1]}${r}")
        used = types.SimpleNamespace(Row=1, Column=1, Formula=tuple((f"n{r}", r, f"=B{r}*2") for r in range(1, rows + 1)), FormulaR1C1=tuple((f"n{r}", r, "=RC[-1]*2") for r in range(1, rows + 1)))
        return types.SimpleNamespace(UsedRange=used, Cells=cells)
    text, cut = office._cells_of(sheet(50))
    assert not cut and text.startswith("C1:C50 = =B1*2 (copied down)") and "row 50: A=n50 | B=50" in text and text.count("*2") == 1
    text, cut = office._cells_of(sheet(900))
    assert cut and "row 900:" in text and "row 400:" not in text


def test_a_pause_after_for_and_misheard_hey():
    assert voice._UNFINISHED.search("Hey Jarvis search steam for") and not voice._UNFINISHED.search("Jarvis open steam")
    assert voice._tidy("Here's Jarvis, search Steam for") == "Hey Jarvis search Steam for" and voice._tidy("Here's the plan.") == "Here's the plan"
    assert voice._tidy("Can you draw me a nail website on Pint?") == "Can you draw me a nail website on Paint"
    assert voice._tidy("Jarvis, write a leave letter onward.") == "Jarvis write a leave letter on Word"


@pytest.mark.parametrize("reply,claims", [("Searching Steam for you now.", True), ("Sure! I'm opening Spotify for you.", True), ("Okay, let me look that up for you.", True),
                                          ("Playing chess trains your memory.", False), ("The sun is a star.", False), ("Search engines index pages now and then.", False)])
def test_he_never_claims_work_he_did_not_do(reply, claims):
    import main
    assert bool(main._CLAIMS.match(reply)) == claims


def test_the_words_he_offered_need_no_name(monkeypatch):
    for name, value in (("pressed", False), ("began", 130), ("attended", 0), ("called", 0)):
        monkeypatch.setattr(voice, name, value)
    monkeypatch.setattr(voice.utils, "saying", "The top result is Zhong Kui, by IGN. Say play the first one to watch it.")
    monkeypatch.setattr(voice.utils, "ended", 110)
    assert voice.for_him("Play the first one") and not voice.for_him("Play the second one") and not voice.for_him("Please come to me")
    monkeypatch.setattr(voice.utils, "ended", 50)
    assert not voice.for_him("Play the first one")


def test_the_plan_is_used_item_by_item_while_it_is_written(monkeypatch):
    seen = []
    def pieces():
        for piece in ('{"title": "Trip", "ro', 'ws": [["Item", "Am', 'ount"], ["a]", 5', '], ["b", 6]], "say": "Done', '."}'):
            seen.append(piece)
            yield piece
    monkeypatch.setattr(ai, "uses_claude", lambda hard: True)
    monkeypatch.setattr(ai, "stream_claude", lambda p: pieces())
    live = hands.Live("q", "rows", 100)
    rows = iter(live)
    assert next(rows) == ["Item", "Amount"] and len(seen) == 3 and live.made == {"title": "Trip"}
    assert list(rows) == [["a]", 5], ["b", 6]] and live.made["say"] == "Done."
    monkeypatch.setattr(ai, "stream_claude", lambda p: iter(('{"rows": [["a", 1], ["b"',)))
    with pytest.raises(hands.LetGo, match="halfway"):
        list(hands.Live("q", "rows", 100))
    monkeypatch.setattr(ai, "stream_claude", lambda p: iter(()))
    monkeypatch.setattr(hands, "_ask", lambda *a, **k: {"rows": [[1]], "say": "x"})
    assert hands.Live("q", "rows", 100).whole() == {"rows": [[1]], "say": "x"}


@pytest.mark.parametrize("words", ["write a two-day sick leave letter for my teacher", "I need a leave letter in Word", "make me a budget sheet"])
def test_letters_and_sheets_need_no_ai_to_be_understood(monkeypatch, words):
    done = []
    monkeypatch.setattr(office, "work", lambda c, say: done.append(c))
    assert office.handle(words, print) and done == [words]


def test_opening_paint_to_draw_is_a_drawing(monkeypatch):
    done = []
    monkeypatch.setattr(hands, "draw", lambda what, say, onto=False: done.append(what))
    assert hands.handle("can you open paint and draw me a cat", lambda t: None) and done == ["a cat"]


@pytest.mark.parametrize("heard,meant", [("Jarvis, opened the Claude app.", "Jarvis open the Claude app"), ("Open my Claude Gore session", "Open my Claude Code session"), ("Open Clor-", "Open Claude"),
                                         ("Open the Claude Dexcorp app", "Open the Claude desktop app"), ("Jarvis, maximized Chrome", "Jarvis maximize Chrome"), ("Vavius, close Spotify", "Jarvis close Spotify"), ("Jarvis OpenClawed", "Jarvis Open Claude"), ("Travis, can you open Paint", "Jarvis can you open Paint"), ("Travis is here", "Travis is here"), ("change rent to 9,000", "change rent to 9000"), ("addGym1200", "add Gym 1200"), ("ask clod about it", "ask Claude about it"), ("Open MyClaud Code Session", "Open My Claude Code Session"),
                                         ("Jarvis, is the cloud expensive?", "Jarvis is the cloud expensive"), ("Who opened the door?", "Who opened the door")])
def test_misheard_claude_and_open(heard, meant):
    assert voice._tidy(heard) == meant


@pytest.mark.parametrize("text,wait,his", [("Open the Claude desktop app", 30, True), ("Maximize Chrome", 30, True), ("add a row in Excel", 30, True), ("Maximize Chrome", 60, False),
                                           ("He said it was his length and I think", 30, False), ("Please come to me", 30, False)])
def test_a_clear_order_needs_no_name_for_a_while(monkeypatch, text, wait, his):
    for name, value in (("pressed", False), ("began", 100 + wait), ("attended", 100), ("called", 0)):
        monkeypatch.setattr(voice, name, value)
    monkeypatch.setattr(voice.utils, "ended", 90)
    assert voice.for_him(text) == his


def test_claude_is_an_app_and_is_shown_when_it_is_open(monkeypatch):
    pc, did = hands.pc, []
    monkeypatch.setattr(pc, "_index", {"claude": ("Claude", "id")})
    monkeypatch.setattr(pc, "windows_of", lambda name: [7])
    monkeypatch.setattr(pc, "_to_front", lambda h: did.append(h) or True)
    monkeypatch.setattr(pc, "launch", lambda app: did.append("launched"))
    for name in ("claude", "the claude app", "my claude code session", "the claude desktop app on the taskbar", "cloud"):
        assert pc.open_things(name) == ["Claude"]
    assert did == [7] * 5


def test_a_misheard_window_name_means_the_one_in_front(monkeypatch):
    did = []
    monkeypatch.setattr(hands, "find_window", lambda name: 5 if name == "" else None)
    monkeypatch.setattr(hands, "place", lambda w, spot: did.append((w, spot)))
    monkeypatch.setattr(hands.pc, "find_app", lambda name: ("Spotify", "x") if name == "spotify" else None)
    assert hands.handle("maximize the quarter", print) and did == [(5, "maximize")]
    assert not hands.handle("minimize spotify", print) and len(did) == 1          # a real app that just isn't open


def test_the_newest_download_is_deleted_only_after_a_yes(monkeypatch, tmp_path):
    (tmp_path / "Downloads").mkdir()
    file = tmp_path / "Downloads" / "setup.exe"
    file.write_text("x")
    monkeypatch.setattr(extras.os.path, "expanduser", lambda p: str(tmp_path))
    monkeypatch.setattr(extras, "_recycle", lambda path: extras.os.remove(path))
    monkeypatch.setattr(hands, "_allowed", lambda question: "setup.exe" not in question)
    said = []
    assert extras.handle("delete the recent download", said.append) and file.exists() and said == ["Okay, I left it."]
    monkeypatch.setattr(hands, "_allowed", lambda question: True)
    assert extras.handle("delete my latest download", said.append) and not file.exists()


def test_he_asks_before_a_download():
    assert hands._ASK_FIRST.search("Download desktop app")


@pytest.fixture
def open_windows(monkeypatch):
    shown = [(1, "Book1 - Excel", "excel")]
    monkeypatch.setattr(hands, "windows", lambda: shown)
    monkeypatch.setattr(hands.ctypes.windll.user32, "IsIconic", lambda h: 0)
    monkeypatch.setattr(hands, "_worked", ["", -999])
    return shown


def test_the_next_change_needs_no_app_name(open_windows, monkeypatch):
    done = []
    monkeypatch.setattr(office, "work", lambda c, say, name="": done.append((c, name)))
    for words in ("now make the header blue", "delete the row for travel", "add a total row", "sort it by amount"):
        assert office.handle(words, print) and done[-1] == (words, "Excel")
    for words in ("add milk to my shopping list", "make a website for a bakery", "change your voice", "add a reminder for 6", "what is a total", "delete the recent download"):
        assert not office.handle(words, print), words
    open_windows[:] = [(2, "YouTube - Google Chrome", "chrome"), (1, "Book1 - Excel", "excel")]
    assert not office.handle("add a total row", print)                  # something else is in front, and he did nothing there
    hands.worked("Excel")
    assert office.handle("add a total row", print)


def test_while_you_work_together_changes_need_no_jarvis(open_windows, monkeypatch):
    now = voice.time.monotonic()
    for name, value in (("pressed", False), ("began", now), ("attended", now - 50), ("called", 0)):
        monkeypatch.setattr(voice, name, value)
    monkeypatch.setattr(voice.jarvis_events, "editing", now - 50)
    assert voice.for_him("Now make the header blue") and voice.for_him("Undo that") and not voice.for_him("I think it was his length")
    monkeypatch.setattr(voice.jarvis_events, "editing", now - 200)
    assert not voice.for_him("Now make the header blue")


def test_changes_go_into_the_same_drawing(open_windows, monkeypatch):
    done = []
    open_windows[:] = [(9, "Untitled - Paint", "mspaint")]
    monkeypatch.setattr(hands, "find_window", lambda name: 9)
    monkeypatch.setattr(hands, "drawing", (9, "a house"))
    monkeypatch.setattr(hands, "draw", lambda what, say, onto=False: done.append((what, onto)))
    for words, same in (("add a tree next to the house", True), ("draw a dog beside it", True), ("make the roof blue", True), ("remove the sun", True), ("draw a cat", False)):
        assert hands.handle(words, lambda t: None) and done[-1][1] == same, words
    open_windows[:] = []
    assert hands.handle("draw a dog beside it", lambda t: None) and done[-1] == ("a dog beside it", False)          # that Paint is closed


def test_the_bucket_gets_one_click_for_every_area():
    house = {"box": [20, 40, 40, 40], "color": "black", "fill": "yellow"}
    door = {"box": [35, 60, 10, 20], "color": "black", "fill": "brown"}
    clicks = hands._areas([house, door, {"line": [[70, 20], [80, 30], [75, 35]], "color": "red", "fill": "red"}])
    assert sorted(c for *_, c in clicks) == ["brown", "red", "yellow"]
    x, y = next((x, y) for x, y, c in clicks if c == "yellow")
    assert 20 < x < 60 and 40 < y < 80 and not (35 < x < 45 and y > 60)          # in the wall, not in the door
    assert hands._areas([{**house, "fill": ""}]) == []


def test_filling_and_colouring_go_into_his_drawing(open_windows, monkeypatch):
    done = []
    open_windows[:] = [(9, "Untitled - Paint", "mspaint")]
    monkeypatch.setattr(hands, "find_window", lambda name: 9)
    monkeypatch.setattr(hands, "drawing", (9, "a lily"))
    monkeypatch.setattr(hands, "draw", lambda what, say, onto=False: done.append(onto))
    for words in ("use the bucket icon to fill in the petals", "now you fill the colors in yourself fill in red colors in the lily", "the lily you see on screen i want it filled with pink color"):
        assert hands.handle(words, lambda t: None) and done.pop(), words
    for words in ("what color is it", "draw a cat filled with black", "change the color of my wallpaper"):
        assert not hands._in_the_drawing(words), words


def test_every_key_he_presses_is_known():
    import re
    for file in ("hands.py", "office.py", "quick_commands.py", "recent.py"):
        for combo in re.findall(r"""pc\.keys\("([^"]+)""", open(file, encoding="utf-8").read()):
            assert all(k in hands.pc._VK or len(k) == 1 for k in combo.split("+")), combo
