"""Doubt visibility by class, submission links, and book progress."""
import uuid
from datetime import datetime, timezone

import pytest

from app.models.book_assignment import BookAssignment
from app.models.doubt import Doubt
from app.models.question import Question
from app.models.quiz_progress import QuizProgress
from app.models.test_set import TestSet, TestSetAssignment
from app.models.topic import Topic
from app.models.user import User, UserType
from app.models.watch_progress import WatchProgress
from tests.conftest import auth_header, student_token, tutor_headers

LINK = "https://drive.google.com/file/d/abc/view"


@pytest.fixture(autouse=True)
def no_background_activity_log(monkeypatch):
    """Tests share one SQLite connection, so a log write running in the
    background can roll back the request that is in progress."""
    monkeypatch.setattr("app.middleware.activity_log.log_activity_background", lambda **kwargs: None)


def headers(user):
    return auth_header(student_token(user))


async def save(db, *objs):
    for obj in objs:
        db.add(obj)
        await db.commit()
    return objs[0]


async def make_student(db, name, standard, section):
    return await save(db, User(
        id=uuid.uuid4(), login_id=f"{name}@test.com", name=name, email=f"{name}@test.com",
        password_hash="x", user_type=UserType.student, standard=standard, section=section,
        must_change_password=False,
    ))


@pytest.fixture
async def doubts(db, book):
    """One book-linked doubt per student, keyed by class."""
    out = {}
    for name, std, sec in [("10A", "10", "A"), ("10B", "10", "B"), ("9A", "9", "A"),
                           ("10none", "10", None), ("none", None, None)]:
        s = await make_student(db, name, std, sec)
        d = await save(db, Doubt(id=uuid.uuid4(), title=name, description="?", student_id=s.id,
                                 book_id=book.id, status="open"))
        out[name] = (s, d)
    return out


@pytest.mark.parametrize("viewer,visible", [
    ("10A", {"10A"}),
    ("10B", {"10B"}),
    ("10none", {"10A", "10B", "10none"}),
])
async def test_student_sees_only_their_class(client, doubts, book, viewer, visible):
    h = headers(doubts[viewer][0])
    # Asking for another section must not widen the result
    for url in ("/api/doubts", "/api/doubts?section=B&standard=9", f"/api/books/{book.id}/doubts"):
        res = await client.get(url, headers=h)
        assert {d["title"] for d in res.json()["items"]} == visible, url

    for name, (_, doubt) in doubts.items():
        expected = name in visible
        res = await client.get(f"/api/doubts/{doubt.id}", headers=h)
        assert res.status_code == (200 if expected else 403), name
        res = await client.post(f"/api/doubts/{doubt.id}/comments", json={"content": "hi"}, headers=h)
        assert res.status_code == (201 if expected else 403), name


async def test_student_without_standard_sees_only_own(client, doubts, book):
    student, own = doubts["none"]
    h = headers(student)
    for url in ("/api/doubts?my_doubts=true", f"/api/books/{book.id}/doubts"):
        res = await client.get(url, headers=h)
        assert [d["title"] for d in res.json()["items"]] == ["none"]
    assert (await client.get(f"/api/doubts/{own.id}", headers=h)).status_code == 200
    assert (await client.get(f"/api/doubts/{doubts['10A'][1].id}", headers=h)).status_code == 403


async def test_tutor_sees_every_doubt(client, doubts, book, tutor):
    h = tutor_headers(tutor)
    for url in ("/api/doubts", f"/api/books/{book.id}/doubts"):
        assert (await client.get(url, headers=h)).json()["total"] == 5
    res = await client.get("/api/doubts?standard=10&section=B", headers=h)
    assert [d["title"] for d in res.json()["items"]] == ["10B"]
    assert (await client.get(f"/api/doubts/{doubts['9A'][1].id}", headers=h)).status_code == 200


async def check_submit_needs_link(client, url, h):
    for body in ({}, {"submission_link": None}, {"submission_link": "   "}):
        assert (await client.put(url, json=body, headers=h)).status_code == 400
    res = await client.put(url, json={"submission_link": f" {LINK} "}, headers=h)
    assert res.json()["has_submitted"] is True
    assert res.json()["submission_link"] == LINK
    # Undo works without a link; submitting again needs one
    res = await client.put(url, json={}, headers=h)
    assert res.status_code == 200 and res.json()["has_submitted"] is False
    assert (await client.put(url, json={}, headers=h)).status_code == 400


async def test_test_set_submission_needs_link(client, db, tutor, student):
    ts = await save(db, TestSet(id=uuid.uuid4(), tutor_id=tutor.id, name="T"))
    await save(db, TestSetAssignment(id=uuid.uuid4(), test_set_id=ts.id, student_id=student.id))
    await check_submit_needs_link(client, f"/api/test-sets/{ts.id}/submit", headers(student))


async def test_book_test_submission_needs_link(client, db, tutor, student, book, assignment):
    topic = await save(db, Topic(id=uuid.uuid4(), book_id=book.id, title="Notes only", position=0))
    assert topic
    res = await client.post(f"/api/books/{book.id}/test", headers=tutor_headers(tutor),
                            json={"title": "T", "drive_link": LINK})
    assert res.status_code in (200, 201), res.text
    await check_submit_needs_link(client, f"/api/books/{book.id}/test/submit", headers(student))


async def test_book_progress_and_completion_rate(client, db, tutor, student, book, assignment):
    async def home_book():
        item = (await client.get("/api/students/books", headers=headers(student))).json()["items"][0]
        return item["trackable_topic_count"], item["completed_topic_count"], item["is_started"]

    async def rate():
        res = await client.get("/api/dashboard/stats", headers=tutor_headers(tutor))
        return res.json()["assignment_completion_rate"]

    assert await home_book() == (0, 0, False)
    assert await rate() == 0

    video, both, plain = (
        Topic(id=uuid.uuid4(), book_id=book.id, title="video", position=0, video_url=LINK),
        Topic(id=uuid.uuid4(), book_id=book.id, title="both", position=1, video_url=LINK),
        Topic(id=uuid.uuid4(), book_id=book.id, title="notes only", position=2),
    )
    await save(db, video, both, plain)
    for i in range(2):  # two questions must not count the topic twice
        await save(db, Question(
            id=uuid.uuid4(), topic_id=both.id, question_text=f"q{i}", option_a="a", option_b="b",
            option_c="c", option_d="d", correct_option="A",
        ))
    # A second student who has done nothing halves the tutor's figure
    other = await make_student(db, "other", "5", None)
    await save(db, BookAssignment(id=uuid.uuid4(), book_id=book.id, student_id=other.id, assigned_by=tutor.id))
    assert await home_book() == (2, 0, False)

    wp = await save(db, WatchProgress(id=uuid.uuid4(), student_id=student.id, topic_id=video.id, watch_percentage=40))
    assert await home_book() == (2, 0, True)
    wp.completed = True
    await save(db, wp)
    assert await home_book() == (2, 1, True)

    # Video watched but quiz not completed: not finished
    await save(db, WatchProgress(id=uuid.uuid4(), student_id=student.id, topic_id=both.id,
                                 watch_percentage=100, completed=True))
    assert await home_book() == (2, 1, True)
    assert await rate() == 25.0

    await save(db, QuizProgress(id=uuid.uuid4(), student_id=student.id, topic_id=both.id, quiz_source="topic",
                                quiz_id=both.id, is_started=True, is_completed=True,
                                started_at=datetime.now(timezone.utc)))
    assert await home_book() == (2, 2, True)
    assert await rate() == 50.0
