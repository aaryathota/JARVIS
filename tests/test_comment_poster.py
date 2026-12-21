import db
import comment_poster


class FakeUploader:
    youtube = object()

    def __init__(self, public):
        self.public = public
        self.posted = []

    def is_public(self, video_id):
        return self.public.get(video_id)

    def post_pinned_comment(self, video_id, text):
        self.posted.append((video_id, text))
        return True


def test_comment_waits_until_short_is_public(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    db.queue_comment("past_public", "Q1?", "2020-01-01T12:00:00+05:30")
    db.queue_comment("past_private", "Q2?", "2020-01-01T12:00:00+05:30")
    db.queue_comment("future", "Q3?", "2099-01-01T12:00:00+05:30")

    up = FakeUploader({"past_public": True, "past_private": False, "future": True})
    assert comment_poster.post_due_comments(up) == 1
    assert up.posted == [("past_public", "Q1?")]

    # posted once only; the private one is retried later; the future one is never checked early
    assert comment_poster.post_due_comments(up) == 0
    assert [r["video_id"] for r in db.due_comments()] == ["past_private"]


def test_deleted_video_is_dropped(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    db.queue_comment("gone", "Q?", "2020-01-01T00:00:00Z")
    comment_poster.post_due_comments(FakeUploader({}))
    assert db.due_comments() == []
