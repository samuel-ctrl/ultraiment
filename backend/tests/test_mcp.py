"""Claude connector, end to end over HTTP: sign-in, tokens, tools and their guards."""

import asyncio
import base64
import hashlib
import json
import uuid
from urllib.parse import parse_qs, urlsplit

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import func, select, update

from app.mcp_server import videos
from app.mcp_server.server import mcp_app
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.book_assignment import BookAssignment
from app.models.lookup import Standard
from app.models.mcp import McpRequest, OAuthSecret
from app.models.notification import Notification
from app.models.question import Question
from app.models.subject import Subject
from app.models.topic import Topic
from app.models.user import User
from app.services import oauth
from tests.conftest import tutor_headers

CALLBACK = oauth.CLAUDE_CALLBACK
VERIFIER = "v" * 60
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
VIDEO = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture(autouse=True)
async def running(app):
    """Run the MCP server in one task: its task group must open and close in the same one."""
    ready, stop = asyncio.Event(), asyncio.Event()

    async def serve():
        async with mcp_app.run():
            ready.set()
            await stop.wait()

    task = asyncio.create_task(serve())
    await ready.wait()
    yield
    stop.set()
    await task


@pytest_asyncio.fixture
async def content(db, tutor):
    """A class standard and an unassigned book."""
    subject = Subject(name="Physics", icon="atom")
    db.add_all([Standard(name="10", display_order=1), subject])
    await db.flush()
    book = Book(title="Motion", standard="10", subject_id=subject.id)
    db.add(book)
    await db.commit()
    return book


async def register(client, uri=CALLBACK):
    return await client.post("/oauth/register", json={"client_name": "Claude", "redirect_uris": [uri]})


def auth_params(client_id, uri=CALLBACK, **changes):
    return {
        "client_id": client_id, "redirect_uri": uri, "response_type": "code", "state": "xyz",
        "code_challenge": CHALLENGE, "code_challenge_method": "S256", "scope": oauth.SCOPE,
        "resource": "http://test/mcp", **changes,
    }


async def sign_in(client, client_id, login="tutor@test.com", password="Tutor@123", uri=CALLBACK, decision="allow"):
    resp = await client.post("/oauth/authorize", data={
        **auth_params(client_id, uri), "login_id": login, "password": password, "decision": decision})
    # Tests share one SQLite connection, so a background log write that overlaps
    # another session can roll that session back. Let it finish first.
    for task in asyncio.all_tasks():
        if task.get_coro().__name__ == "log_activity":
            await task
    return resp


async def exchange(client, client_id, code, **changes):
    return await client.post("/oauth/token", data={
        "grant_type": "authorization_code", "client_id": client_id, "code": code,
        "redirect_uri": CALLBACK, "code_verifier": VERIFIER, **changes})


def code_from(resp):
    return parse_qs(urlsplit(resp.headers["location"]).query)["code"][0]


async def connect(client):
    client_id = (await register(client)).json()["client_id"]
    tokens = (await exchange(client, client_id, code_from(await sign_in(client, client_id)))).json()
    return client_id, tokens


async def refresh(client, client_id, token):
    return await client.post("/oauth/token", data={
        "grant_type": "refresh_token", "client_id": client_id, "refresh_token": token})


async def rpc(client, token, method, params=None):
    return await client.post(
        "/mcp", headers={**MCP_HEADERS, **({"Authorization": f"Bearer {token}"} if token else {})},
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


@pytest_asyncio.fixture
async def call(client, tutor):
    """Call a tool as the tutor. Returns its result, or the error text if it failed."""
    _, tokens = await connect(client)

    async def _call(name, /, **arguments):
        resp = await rpc(client, tokens["access_token"], "tools/call", {"name": name, "arguments": arguments})
        assert resp.status_code == 200, resp.text
        result = resp.json()["result"]
        text = result["content"][0]["text"]
        return text if result.get("isError") else json.loads(text)
    return _call


def rid():
    return str(uuid.uuid4())


async def count(db, model):
    return (await db.execute(select(func.count()).select_from(model))).scalar()


QUESTION = {
    "question": "What is $2+2$?", "option_a": "3", "option_b": "4", "option_c": "5", "option_d": "6",
    "correct_option": "B", "explanation": "Two and two make four.",
}


class TestSignIn:
    async def test_discovery_points_to_sign_in(self, client):
        resp = await rpc(client, None, "tools/list")
        assert resp.status_code == 401
        url = "http://test/.well-known/oauth-protected-resource/mcp"
        assert f'resource_metadata="{url}"' in resp.headers["www-authenticate"]
        meta = (await client.get(url)).json()
        assert meta["resource"] == "http://test/mcp"
        server = (await client.get(meta["authorization_servers"][0] + "/.well-known/oauth-authorization-server")).json()
        assert server["issuer"] == "http://test"
        assert server["code_challenge_methods_supported"] == ["S256"]

    async def test_full_sign_in(self, client, tutor):
        _, tokens = await connect(client)
        resp = await rpc(client, tokens["access_token"], "tools/list")
        assert len(resp.json()["result"]["tools"]) == 23

    @pytest.mark.parametrize("uri", [
        "https://evil.example/cb", "https://claude.ai.evil.example/api/mcp/auth_callback",
        "http://localhost.evil.example/callback", "http://localhost@evil.example/callback", "javascript:alert(1)",
    ])
    async def test_only_claude_can_register(self, client, uri):
        assert (await register(client, uri)).status_code == 400

    async def test_claude_code_may_use_any_local_port(self, client, tutor):
        client_id = (await register(client, "http://localhost/callback")).json()["client_id"]
        uri = "http://localhost:3118/callback"
        code = code_from(await sign_in(client, client_id, uri=uri))
        assert (await exchange(client, client_id, code, redirect_uri=uri)).status_code == 200

    async def test_unregistered_redirect_is_never_followed(self, client, tutor):
        client_id = (await register(client)).json()["client_id"]
        resp = await client.get("/oauth/authorize", params=auth_params(client_id, "http://localhost:1/other"))
        assert resp.status_code == 400 and "location" not in resp.headers

    async def test_consent_page_escapes_input_and_cannot_be_framed(self, client):
        client_id = (await register(client)).json()["client_id"]
        resp = await client.get("/oauth/authorize", params=auth_params(client_id, state='"><script>x</script>'))
        assert resp.status_code == 200 and "<script>" not in resp.text
        assert resp.headers["x-frame-options"] == "DENY"

    async def test_pkce_is_required(self, client):
        client_id = (await register(client)).json()["client_id"]
        resp = await client.get("/oauth/authorize", params=auth_params(client_id, code_challenge_method="plain"))
        assert "error=invalid_request" in resp.headers["location"]

    async def test_cancel_returns_to_claude(self, client):
        client_id = (await register(client)).json()["client_id"]
        resp = await sign_in(client, client_id, decision="cancel")
        assert "error=access_denied" in resp.headers["location"] and "state=xyz" in resp.headers["location"]

    @pytest.mark.parametrize("login,password", [
        ("tutor@test.com", "wrong"), ("student@test.com", "Student@123"), ("nobody", "x")])
    async def test_wrong_password_and_students_are_refused(self, client, tutor, student, login, password):
        client_id = (await register(client)).json()["client_id"]
        resp = await sign_in(client, client_id, login, password)
        assert resp.status_code == 401 and "location" not in resp.headers

    async def test_temporary_password_must_be_changed_first(self, client, db, tutor):
        await db.execute(update(User).where(User.id == tutor.id).values(must_change_password=True))
        await db.commit()
        client_id = (await register(client)).json()["client_id"]
        assert (await sign_in(client, client_id)).status_code == 403


class TestTokens:
    async def test_wrong_verifier_is_refused(self, client, tutor):
        client_id = (await register(client)).json()["client_id"]
        code = code_from(await sign_in(client, client_id))
        resp = await exchange(client, client_id, code, code_verifier="w" * 60)
        assert resp.status_code == 400 and resp.json()["error"] == "invalid_grant"

    async def test_reused_code_ends_the_connection(self, client, tutor):
        client_id = (await register(client)).json()["client_id"]
        code = code_from(await sign_in(client, client_id))
        token = (await exchange(client, client_id, code)).json()["access_token"]
        assert (await exchange(client, client_id, code)).json()["error"] == "invalid_grant"
        assert (await rpc(client, token, "tools/list")).status_code == 401

    async def test_refresh_rotates_and_tolerates_a_quick_retry(self, client, tutor):
        client_id, tokens = await connect(client)
        first = await refresh(client, client_id, tokens["refresh_token"])
        retry = await refresh(client, client_id, tokens["refresh_token"])
        for resp in (first, retry):
            assert (await rpc(client, resp.json()["access_token"], "tools/list")).status_code == 200

    async def test_late_refresh_reuse_ends_the_connection(self, client, tutor, db):
        client_id, tokens = await connect(client)
        new = (await refresh(client, client_id, tokens["refresh_token"])).json()
        await db.execute(update(OAuthSecret).where(OAuthSecret.used_at.is_not(None)).values(used_at=1))
        await db.commit()
        assert (await refresh(client, client_id, tokens["refresh_token"])).json()["error"] == "invalid_grant"
        assert (await refresh(client, client_id, new["refresh_token"])).json()["error"] == "invalid_grant"

    async def test_expired_token_is_refused(self, client, tutor, db):
        _, tokens = await connect(client)
        await db.execute(update(OAuthSecret).values(expires_at=1))
        await db.commit()
        assert (await rpc(client, tokens["access_token"], "tools/list")).status_code == 401

    async def test_revoke_and_password_change_disconnect(self, client, tutor):
        _, tokens = await connect(client)
        await client.post("/oauth/revoke", data={"token": tokens["refresh_token"]})
        assert (await rpc(client, tokens["access_token"], "tools/list")).status_code == 401

        _, tokens = await connect(client)
        resp = await client.put("/api/auth/change-password", headers=tutor_headers(tutor),
                                json={"old_password": "Tutor@123", "new_password": "New@12345"})
        assert resp.status_code == 200
        assert (await rpc(client, tokens["access_token"], "tools/list")).status_code == 401

    async def test_connector_and_portal_tokens_are_not_interchangeable(self, client, tutor, content, db):
        _, tokens = await connect(client)
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        assert (await client.delete(f"/api/books/{content.id}", headers=headers)).status_code == 401
        assert await count(db, Book) == 1
        portal = tutor_headers(tutor)["Authorization"].removeprefix("Bearer ")
        assert (await rpc(client, portal, "tools/list")).status_code == 401


class TestCreate:
    async def test_builds_a_book_students_can_use(self, call, client, content, student, db, tutor):
        listed = await call("list_subjects")
        assert listed["standards"] == ["10"]
        book = await call("create_book", subject_id=listed["subjects"][0]["id"], title="Forces", standard="10", request_id=rid())
        made = await call("create_topics", book_id=book["id"], request_id=rid(), topics=[
            {"title": t, "video_url": VIDEO, "video_start_seconds": i * 60, "video_end_seconds": i * 60 + 60}
            for i, t in enumerate(("One", "Two", "Three"))])
        first = made["topics"][0]["id"]
        await call("create_notes", topic_id=first, title="Notes", markdown="# Hi\n\n- a\n- b")
        added = await call("add_questions", topic_id=first, questions=[QUESTION] * 2, request_id=rid())
        assert added["added"] == 2
        assert added["review_url"].endswith(f"/self-study/topics/{first}/questions")

        shown = await call("get_book", book_id=book["id"])
        assert [(t["title"], t["has_notes"], t["question_count"]) for t in shown["topics"]] == [
            ("One", True, 2), ("Two", False, 0), ("Three", False, 0)]
        assert (await call("get_notes", topic_id=first))["markdown"] == "# Hi\n\n- a\n- b"

        ask = await call("assign_book", book_id=book["id"], student_ids=[str(student.id)])
        assert ask["status"] == "confirmation_required"
        assert await count(db, BookAssignment) == 0 and await count(db, Notification) == 0
        done = await call("assign_book", book_id=book["id"], student_ids=[str(student.id)],
                          confirmation_code=ask["confirmation_code"])
        assert done["assigned"] == 1
        assert await count(db, Notification) == 1

        row = (await db.execute(select(Book).where(Book.title == "Forces"))).scalar_one()
        assert row.created_by == str(tutor.id)

    async def test_retry_does_not_create_twice(self, call, content, db):
        args = dict(book_id=str(content.id), topics=[{"title": "A", "video_url": VIDEO}], request_id=rid())
        first, again = await call("create_topics", **args), await call("create_topics", **args)
        assert again == {**first, "already_done": True}
        assert await count(db, Topic) == 1
        args["topics"] = [{"title": "B", "video_url": VIDEO}]
        assert "different request" in await call("create_topics", **args)

    async def test_unfinished_request_is_not_repeated(self, call, content, db):
        args = dict(book_id=str(content.id), topics=[{"title": "A", "video_url": VIDEO}], request_id=rid())
        await call("create_topics", **args)
        await db.execute(update(McpRequest).values(result=None))
        await db.commit()
        assert "stopped midway" in await call("create_topics", **args)
        assert await count(db, Topic) == 1

    async def test_failed_create_saves_nothing_and_can_be_retried(self, call, content, db):
        request_id = rid()
        topics = [{"title": "A", "video_url": VIDEO, "video_end_seconds": 60}, {"title": "B"}]
        assert "Topic 2 ('B')" in await call("create_topics", book_id=str(content.id), topics=topics, request_id=request_id)
        assert await count(db, Topic) == 0
        topics[1]["video_url"] = VIDEO
        assert len((await call("create_topics", book_id=str(content.id), topics=topics, request_id=request_id))["topics"]) == 2

    async def test_duplicates_and_bad_values_are_explained(self, call, content):
        assert "already exists" in await call("create_subject", name="physics", request_id=rid())
        assert "already exists" in await call(
            "create_book", subject_id=str(content.subject_id), title="motion", standard="10", request_id=rid())
        assert "Invalid standard" in await call(
            "create_book", subject_id=str(content.subject_id), title="New", standard="99", request_id=rid())
        assert "not found" in await call("get_book", book_id=rid())

    async def test_question_options_must_differ(self, call, content):
        topic = (await call("create_topics", book_id=str(content.id), request_id=rid(),
                            topics=[{"title": "A", "video_url": VIDEO}]))["topics"][0]["id"]
        assert "must all be different" in await call(
            "add_questions", topic_id=topic, questions=[{**QUESTION, "option_a": "4"}], request_id=rid())

    async def test_adding_to_an_assigned_book_needs_confirmation(self, call, content, student, tutor, db):
        db.add(BookAssignment(book_id=content.id, student_id=student.id, assigned_by=tutor.id))
        await db.commit()
        args = dict(book_id=str(content.id), topics=[{"title": "A", "video_url": VIDEO}], request_id=rid())
        ask = await call("create_topics", **args)
        assert ask["preview"]["assigned_students"] == 1 and await count(db, Topic) == 0
        # A code approves only the change that was shown.
        changed = {**args, "topics": [{"title": "Other", "video_url": VIDEO}]}
        assert (await call("create_topics", **changed, confirmation_code=ask["confirmation_code"]))["status"] == "confirmation_required"
        topic = (await call("create_topics", **args, confirmation_code=ask["confirmation_code"]))["topics"][0]["id"]
        assert (await call("add_questions", topic_id=topic, questions=[QUESTION], request_id=rid()))["status"] == "confirmation_required"


class TestEdit:
    @pytest_asyncio.fixture
    async def topic(self, call, content):
        return (await call("create_topics", book_id=str(content.id), request_id=rid(),
                           topics=[{"title": "A", "video_url": VIDEO, "video_end_seconds": 60}]))["topics"][0]["id"]

    async def test_simple_edits(self, call, content, topic):
        assert (await call("update_subject", subject_id=str(content.subject_id), icon="flask"))["title"] == "Physics"
        assert (await call("update_book", book_id=str(content.id), description="New"))["title"] == "Motion"
        renamed = await call("rename_topic", topic_id=topic, title="B")
        assert renamed["title"] == "B" and renamed["video_end_seconds"] == 60

    async def test_replacing_notes_needs_a_current_code(self, call, topic):
        await call("create_notes", topic_id=topic, title="N", markdown="old")
        assert "already has notes" in await call("create_notes", topic_id=topic, title="N", markdown="new")
        ask = await call("replace_notes", topic_id=topic, title="N", markdown="new")
        assert ask["preview"]["current"]["markdown"] == "old"
        # Someone edits the notes after the preview: the old code no longer applies.
        other = await call("replace_notes", topic_id=topic, title="N", markdown="other")
        await call("replace_notes", topic_id=topic, title="N", markdown="other", confirmation_code=other["confirmation_code"])
        stale = await call("replace_notes", topic_id=topic, title="N", markdown="new", confirmation_code=ask["confirmation_code"])
        assert stale["status"] == "confirmation_required"
        assert (await call("get_notes", topic_id=topic))["markdown"] == "other"

    async def test_changing_a_question(self, call, topic, db):
        question = (await call("add_questions", topic_id=topic, questions=[QUESTION], request_id=rid()))["question_ids"][0]
        assert (await call("update_explanation", question_id=question, explanation="Count."))["explanation"] == "Count."
        ask = await call("change_question", question_id=question, correct_option="A")
        assert ask["status"] == "confirmation_required"
        await call("change_question", question_id=question, correct_option="A", confirmation_code=ask["confirmation_code"])
        assert (await db.execute(select(Question.correct_option))).scalar() == "A"

    async def test_changing_a_video(self, call, topic):
        args = dict(topic_id=topic, video_url="https://vimeo.com/76979871")
        ask = await call("change_topic_video", **args)
        done = await call("change_topic_video", **args, confirmation_code=ask["confirmation_code"])
        assert done["video_url"] == args["video_url"] and done["video_end_seconds"] is None


def drawing(label="Why"):
    return {"type": "svg", "code": f'<svg viewBox="0 0 480 300"><text x="20" y="40" style="fill:var(--ink)">{label}</text></svg>'}


class TestVisuals:
    @pytest_asyncio.fixture
    async def topic(self, call, content):
        return (await call("create_topics", book_id=str(content.id), request_id=rid(),
                           topics=[{"title": "A", "video_url": VIDEO}]))["topics"][0]["id"]

    async def test_questions_are_saved_with_their_visuals(self, call, topic, db):
        options = {letter: drawing(letter) for letter in "ABCD"}
        added = await call("add_questions", topic_id=topic, request_id=rid(), questions=[
            {**QUESTION, "question_visual": drawing("Q"), "option_visuals": options, "explanation_visual": drawing()},
            QUESTION])
        assert added["without_explanation_visual"] == added["question_ids"][1:]
        row = await db.get(Question, uuid.UUID(added["question_ids"][0]))
        assert (row.question_visual, row.option_visuals, row.explanation_visual) == (drawing("Q"), options, drawing())

        listed = (await call("list_questions", topic_id=topic))["questions"]
        assert [q["visuals"] for q in listed] == [["question", "explanation", "A", "B", "C", "D"], []]
        assert (await call("get_visuals", question_id=added["question_ids"][0]))["visuals"]["question"] == drawing("Q")

    async def test_empty_slots_are_filled_and_others_kept(self, call, topic, content):
        ids = (await call("add_questions", topic_id=topic, request_id=rid(), questions=[
            {**QUESTION, "question_visual": drawing("Q")}, QUESTION]))["question_ids"]
        done = await call("set_visuals", topic_id=topic, drawings=[
            {"question_id": ids[0], "explanation_visual": drawing()},
            {"question_id": ids[1], "option_visuals": {"A": drawing("A")}}])
        assert [q["visuals"] for q in done["questions"]] == [["question", "explanation"], ["A"]]
        shown = (await call("get_book", book_id=str(content.id)))["topics"][0]
        assert shown["questions_without_explanation_visual"] == 1

    async def test_replacing_a_visual_needs_confirmation(self, call, topic):
        question = (await call("add_questions", topic_id=topic, request_id=rid(), questions=[
            {**QUESTION, "explanation_visual": drawing("old")}]))["question_ids"][0]
        args = dict(topic_id=topic, drawings=[{"question_id": question, "explanation_visual": drawing("new")}])
        ask = await call("set_visuals", **args)
        assert ask["preview"]["replaces"] == [{"question": QUESTION["question"], "visuals": ["explanation"]}]
        assert (await call("get_visuals", question_id=question))["visuals"]["explanation"] == drawing("old")
        await call("set_visuals", **args, confirmation_code=ask["confirmation_code"])
        assert (await call("get_visuals", question_id=question))["visuals"]["explanation"] == drawing("new")
        assert "status" not in await call("set_visuals", **args)  # the same drawing again replaces nothing

    async def test_set_visuals_refuses_other_topics_and_empty_calls(self, call, topic):
        assert "Not questions of this topic" in await call(
            "set_visuals", topic_id=topic, drawings=[{"question_id": rid(), "explanation_visual": drawing()}])
        assert "at least one visual" in await call("set_visuals", topic_id=topic, drawings=[{"question_id": rid()}])

    async def test_broken_visuals_and_text_art_are_explained(self, call, topic, db):
        broken = {"type": "svg", "code": "<svg viewBox='0 0 480 300'><g></svg>"}
        assert "not well-formed" in await call(
            "add_questions", topic_id=topic, request_id=rid(), questions=[{**QUESTION, "explanation_visual": broken}])
        assert "picture made of characters" in await call(
            "add_questions", topic_id=topic, request_id=rid(), questions=[{**QUESTION, "question": "Balance? 🔴━━━🔺━🔵"}])
        assert await count(db, Question) == 0

    async def test_assigned_book_preview_leaves_out_the_code(self, call, topic, content, student, tutor, db):
        db.add(BookAssignment(book_id=content.id, student_id=student.id, assigned_by=tutor.id))
        await db.commit()
        ask = await call("add_questions", topic_id=topic, request_id=rid(), questions=[
            {**QUESTION, "explanation_visual": drawing()}])
        assert ask["preview"]["questions"][0]["visuals"] == ["explanation"] and "<svg" not in json.dumps(ask)

    async def test_guide_is_available(self, call):
        assert "explanation_visual" in (await call("visual_guide"))["guide"]


class TestVideos:
    async def test_topics_may_not_repeat_the_same_video(self, call, content, db):
        same = [{"title": "A", "video_url": VIDEO}, {"title": "B", "video_url": "https://youtu.be/dQw4w9WgXcQ?si=x"}]
        args = dict(book_id=str(content.id), request_id=rid())
        assert "exactly the same video as 'A'" in await call("create_topics", topics=same, **args)
        parts = [{**same[0], "video_end_seconds": 60}, {**same[1], "video_start_seconds": 60}]
        assert len((await call("create_topics", topics=parts, **args))["topics"]) == 2
        again = dict(book_id=str(content.id), topics=[{"title": "C", "video_url": VIDEO, "video_end_seconds": 60}])
        assert "exactly the same video as 'A'" in await call("create_topics", **again, request_id=rid())
        assert "topics" in await call("create_topics", **again, request_id=rid(), same_video_is_intended=True)

    async def test_example_links_are_refused(self, call, content):
        assert "example link" in await call("create_topics", book_id=str(content.id), request_id=rid(),
                                            topics=[{"title": "A", "video_url": "https://www.example.com/v"}])

    async def test_check_videos(self, call, monkeypatch):
        asked = []

        class Site:
            def __init__(self, **_): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *_): pass

            async def get(self, address, params):
                asked.append(address)
                if "timeout" in params["url"]:
                    raise videos.httpx2.ConnectTimeout("slow")
                if "missing" in params["url"]:
                    return videos.httpx2.Response(400, text="Bad Request")
                return videos.httpx2.Response(200, json={"title": "Motion", "author_name": "Teacher"})
        monkeypatch.setattr(videos.httpx2, "AsyncClient", Site)
        found = (await call("check_videos", urls=[
            VIDEO, "https://youtu.be/missing", "https://vimeo.com/timeout",
            "https://youtube.com.evil.example/x", "https://example.com/v", "http://[broken"]))["videos"]
        assert [v["status"] for v in found] == [
            "found", "not_found", "not_checked", "not_checked", "not_found", "not_found"]
        assert found[0]["title"] == "Motion"
        assert set(asked) == {"https://www.youtube.com/oembed", "https://vimeo.com/api/oembed.json"}


class TestActivityLog:
    async def test_only_changes_are_logged(self, call, content, db, tutor):
        await call("list_subjects")
        await call("get_book", book_id=str(content.id))
        await call("create_subject", name="Biology", request_id=rid())
        await call("create_subject", name="Biology", request_id=rid())  # refused: duplicate
        await asyncio.sleep(0.2)
        rows = (await db.execute(select(ActivityLog).order_by(ActivityLog.started_at))).scalars().all()
        assert [(r.action, r.outcome) for r in rows] == [
            ("mcp_connect", "success"), ("mcp_create_subject", "success"), ("mcp_create_subject", "client_error")]
        assert rows[1].actor_id == tutor.id and rows[1].target_name == "Biology"
