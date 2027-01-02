"""The crew's workflows, pictures from the web, and the log of 2 January, evening. No real AI, browser, mail or Office."""
import io
import re
import threading
import time

import pytest

import control
import extras
import images
import office
import sending
import tasks
import team
from checker import _problems          # the real one: conftest replaces it for every test


@pytest.mark.parametrize("said,name,topic", [
    ("run research kit about solar power", "research_kit", "solar power"), ("Jarvis, start my study kit on operating systems", "study_kit", "operating systems"), ("trip plan for Goa", "trip_plan", "goa"),
    ("run day start", "day_start", ""), ("start the client pitch workflow for a bakery", "client_pitch", "bakery"), ("presentation kit", "presentation_kit", ""),
    ("jarvis set each agent up to a different task right now", "research_kit", ""), ("but put everybody to a task", "research_kit", ""), ("give all your agents some work", "research_kit", ""),
    ("make a presentation about solar power", "", ""), ("put milk on my list", "", ""), ("how do i plan a trip", "", "")])
def test_which_workflow(said, name, topic):
    assert team.match(said, team.WORKFLOWS) == (name, topic)


@pytest.mark.parametrize("said,topic", [("I want to go to Israel", "Israel"), ("Goa", "Goa"), ("it's about electric cars", "electric cars"), ("I'm studying operating systems", "operating systems"), ("a bakery", "bakery"),
                                        ("let's go to Italy", "Italy"), ("um, it's a dental clinic", "dental clinic"), ("we are going to Iceland", "Iceland"), ("street food in Mumbai", "street food in Mumbai"), ("item tracking", "item tracking"),
                                        ("island hopping", "island hopping"), ("topology", "topology")])
def test_the_topic_without_the_words_around_it(said, topic):
    assert team._LEAD.sub("", said) == topic


def test_a_render_that_failed_once_is_tried_again_with_captions(monkeypatch):
    import caption_burner
    import clip_automation
    import video_clipper
    asked = []
    monkeypatch.setattr(clip_automation.time, "sleep", lambda s: None)
    monkeypatch.setattr(caption_burner, "make_ass", lambda *a, **k: "x.ass")
    monkeypatch.setattr(video_clipper, "create_video_clip", lambda **k: asked.append(k.get("ass_path")) or (len(asked) > 1 and "clip.mp4" or None))
    assert clip_automation._render("s.mp4", 30, True, "hook") == "clip.mp4" and asked == ["x.ass", "x.ass"]


def test_every_workflow_uses_the_crew():
    assert len(team.WORKFLOWS) == 7
    for name, (about, question, stages) in team.WORKFLOWS.items():
        assert {a for s in stages for a, *_ in s} == set(tasks.AGENTS), name
        assert len(team.steps(name)) == 8 and about


def test_scout_only_names_files_that_are_about_it(monkeypatch):
    monkeypatch.setattr(sending, "_candidates", lambda t: ["C:/x/runtime-logo-light.png", "C:/x/Lighthouses notes.docx"])
    assert team._files("lighthouses", {}) == "Lighthouses notes.docx"


def _flow(monkeypatch, stages):
    monkeypatch.setattr(team, "WORKFLOWS", {"research_kit": ("x", "On what?", stages)})
    monkeypatch.setattr(team.jarvis_events, "emit", lambda *a, **k: None)


def test_they_work_at_the_same_time_and_hand_over(monkeypatch):
    both, said = threading.Barrier(2, timeout=3), []
    _flow(monkeypatch, [[("sage", "a {}", lambda t, got: both.wait() is not None and f"facts on {t}"), ("tube", "b", lambda t, got: both.wait() is not None and "video"), ("penny", "c", lambda t, got: 1 / 0)],
                        [("dash", "d", lambda t, got: f"Made from {got['sage']}")]])
    assert team.run("research_kit", "tea", said.append)
    assert said[-1].startswith("Made from facts on tea") and "video" in said[-1]


def test_vera_checks_both_texts_at_once_and_knows_the_date(monkeypatch):
    import checker
    both, asked = threading.Barrier(2, timeout=3), []
    monkeypatch.setattr(checker, "_problems", _problems)
    monkeypatch.setattr(checker.ai, "ask_ai", lambda prompt, *a, **k: asked.append(prompt) or both.wait() is None or '{"mistakes": []}')
    got = {"sage": "facts", "clipper": "Welcome to [business name]", "tube": "video"}
    assert team._check("tea", got) == "checked"
    assert got == {"sage": "facts", "clipper": "Welcome to [business name]", "tube": "video"} and len(asked) == 2
    assert all(time.strftime("%B %Y") in p and "[brackets]" in p for p in asked)


def test_stop_stops_all_of_them(monkeypatch):
    seen = []

    def long(topic, got):
        try:
            tasks.pause(20)
        except control.Cancelled:
            seen.append("stopped")
            raise
    _flow(monkeypatch, [[("sage", "a", long), ("tube", "b", long)]])
    main = tasks.start("kit", lambda: team.run("research_kit", "tea", lambda t: None))
    time.sleep(.3)
    tasks.cancel(main)
    until = time.time() + 3
    while len(seen) < 2 and time.time() < until:
        time.sleep(.02)
    control.clear_cancel()
    assert seen == ["stopped"] * 2


@pytest.mark.parametrize("said,what,where", [
    ("copy an image of a red car and paste it in word", "a red car", "word"), ("Jarvis, go to google search for iphone go in the images tab copy the image and paste it in paint", "iphone", "paint"),
    ("google search iphone 17 and go to images and copy it", "iphone 17", ""), ("find a picture of the eiffel tower from google and put it in my presentation", "the eiffel tower", "presentation"),
    ("copy a photo of a cat", "a cat", ""), ("get me an image of mars and paste it here", "mars", "")])
def test_copying_a_picture(monkeypatch, said, what, where):
    got, told = [], []
    monkeypatch.setattr(images, "_copy_in_browser", lambda w: got.append(w) or True)
    monkeypatch.setattr(images, "paste", lambda w, say: got.append(w))
    assert images.handle(said, told.append)
    assert got[0] == what and got[1:] == ([where] if re.search("paste|put", said) else []), got


@pytest.mark.parametrize("said", ["copy that", "find my resume", "what is in this picture", "take a picture", "search google for iphone", "add an image of an iphone to slide 2", "paste it in word", "send a photo of me to nina"])
def test_what_is_no_picture_from_the_web(said, monkeypatch):
    monkeypatch.setitem(images._last, "at", -9999)
    assert not images.handle(said, print)


def test_paste_it_later(monkeypatch):
    monkeypatch.setitem(images._last, "at", time.monotonic())
    monkeypatch.setattr(images.clipboard, "image", lambda: "picture")
    got = []
    monkeypatch.setattr(images, "paste", lambda w, say: got.append(w))
    assert images.handle("now paste it in word", print) and images.handle("paste the image here", print) and got == ["word", ""]


def test_a_busy_commons_is_left_alone_for_a_while(monkeypatch):
    asked = []
    monkeypatch.setitem(images._last, "commons busy", 0)
    monkeypatch.setattr(images.requests, "get", lambda *a, **k: asked.append(1) or type("A", (), {"ok": False, "status_code": 429})())
    assert images._commons("tea") == images._commons("milk") == [] and len(asked) == 1


def test_only_real_large_pictures_are_kept(tmp_path, monkeypatch):
    from PIL import Image
    monkeypatch.setattr(images.tempfile, "gettempdir", lambda: str(tmp_path))
    for size, kept in (((1200, 800), True), ((90, 90), False)):
        data = io.BytesIO()
        Image.new("RGB", size, "red").save(data, "PNG")
        assert bool(images._keep(data.getvalue())) is kept
    with pytest.raises(OSError):
        images._keep(b"<html>not a picture</html>")


def test_slides_that_move_go_to_powerpoint(monkeypatch):
    got = []
    monkeypatch.setattr(office, "work", lambda command, *a, **k: got.append(command))
    for said in ("animate the slides use colors and also add images of the iphone", "add pictures to my presentation", "add a transition to all slides"):
        assert office.handle(said, print), said
    assert office._transition(None, "disco") == 0 and office._animate(None, None) == 0


@pytest.mark.parametrize("said,to", [("email mockup.html to nina roy05 at gmail.com", "ninaroy05@gmail.com"), ("email my resume to nina dot roy at gmail dot com", "nina.roy@gmail.com"), ("email my resume to nina@example.com", "nina@example.com")])
def test_an_address_said_aloud(said, to):
    job = sending.parse(said)
    assert job["to"] == to and job["how"] == "email" and job["heard"] is ("@" not in said) and job["words"] in ("mockup.html", "resume")


def test_an_address_he_misheard(monkeypatch, tmp_path):
    monkeypatch.setattr(sending.db, "DB_PATH", str(tmp_path / "t.db"))
    sending._known("nina", "ninaroy05@gmail.com")
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail(q))
    assert sending._as_heard("minaroy05@gmail.com", print) == "ninaroy05@gmail.com"        # the one you used before
    given = iter(["no", "omar@example.com"])
    monkeypatch.setattr("builtins.input", lambda q: next(given))
    assert sending._as_heard("umar@gmail.com", print) == "omar@example.com"


def test_a_folder_by_its_name(monkeypatch):
    got = []
    monkeypatch.setattr(extras, "_show_it", lambda n, p, e, folder, say: got.append((n, p, folder)))
    assert extras.handle("open my college folder", print) and got == [("college", "", True)]
    assert not extras._files("", "open my downloads folder", print)        # the quick way already knows that one


@pytest.mark.parametrize("said,name,place", [("Jarvis find mockup.html", "mockup.html", ""), ("find mockup.html in my downloads folder", "mockup.html", "downloads"), ("where is report dot pdf", "report.pdf", "")])
def test_a_file_by_its_full_name(monkeypatch, said, name, place):
    got = []
    monkeypatch.setattr(extras, "_show_it", lambda n, p, *a: got.append((n, p)))
    assert extras.handle(said, print) and got == [(name, place)]
