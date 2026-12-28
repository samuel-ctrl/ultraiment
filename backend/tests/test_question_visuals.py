"""Animated visuals on quiz questions: storage, clearing, limits, and keeping
the explanation's visual (and the answer) from students until they finish."""
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.quiz_set import QuizSet
from app.models.quiz_set_assignment import QuizSetAssignment
from app.models.user import User
from app.schemas.quiz import MAX_VISUAL_CHARS
from tests.conftest import student_headers, tutor_headers

SVG = {"type": "svg", "code": "<svg viewBox='0 0 10 10'></svg>"}
MERMAID = {"type": "mermaid", "code": "flowchart LR\n  A --> B"}
HTML = {"type": "html", "code": "<button>Play</button><script>1</script>"}

PAYLOAD = {
    "question_text": "Q?",
    "option_a": "1", "option_b": "2", "option_c": "3", "option_d": "4",
    "correct_option": "B",
    "explanation": "Because",
    "question_image_url": "https://example.com/a.png",
    "question_visual": SVG,
    "option_visuals": {"A": MERMAID, "C": HTML},
    "explanation_visual": HTML,
}


@pytest.fixture
async def quiz_set(db: AsyncSession, tutor: User, student: User) -> QuizSet:
    qs = QuizSet(id=uuid.uuid4(), tutor_id=tutor.id, name="Visual set")
    db.add(qs)
    db.add(QuizSetAssignment(id=uuid.uuid4(), quiz_set_id=qs.id, student_id=student.id))
    await db.commit()
    return qs


async def create(client: AsyncClient, tutor: User, qs: QuizSet, **changes):
    return await client.post(
        f"/api/quiz-sets/{qs.id}/questions", json={**PAYLOAD, **changes}, headers=tutor_headers(tutor)
    )


@pytest.mark.asyncio
class TestQuestionVisuals:
    async def test_create_and_bulk_store_visuals(self, client: AsyncClient, tutor: User, quiz_set: QuizSet):
        single = await create(client, tutor, quiz_set)
        assert single.status_code == 201
        bulk = await client.post(
            f"/api/quiz-sets/{quiz_set.id}/questions/bulk",
            json={"questions": [PAYLOAD]}, headers=tutor_headers(tutor),
        )
        assert bulk.status_code == 201
        for q in (single.json(), bulk.json()[0]):
            assert q["question_visual"] == SVG
            assert q["option_visuals"] == {"A": MERMAID, "C": HTML}
            assert q["explanation_visual"] == HTML

    async def test_visuals_are_optional(self, client: AsyncClient, tutor: User, quiz_set: QuizSet):
        resp = await create(
            client, tutor, quiz_set, question_visual=None, option_visuals={}, explanation_visual=None
        )
        assert resp.status_code == 201
        assert resp.json()["question_visual"] is None
        assert resp.json()["option_visuals"] is None

    @pytest.mark.parametrize("change", [
        {"question_visual": {"type": "flash", "code": "x"}},
        {"question_visual": {"type": "svg", "code": "   "}},
        {"question_visual": {"type": "svg", "code": "x" * (MAX_VISUAL_CHARS + 1)}},
        {"option_visuals": {"E": SVG}},
    ])
    async def test_rejects_bad_visuals(self, client: AsyncClient, tutor: User, quiz_set: QuizSet, change):
        assert (await create(client, tutor, quiz_set, **change)).status_code == 422

    async def test_update_null_clears_and_omitted_keeps(self, client: AsyncClient, tutor: User, quiz_set: QuizSet):
        qid = (await create(client, tutor, quiz_set)).json()["id"]
        resp = await client.put(
            f"/api/questions/{qid}",
            json={"question_visual": None, "question_image_url": None, "question_text": None},
            headers=tutor_headers(tutor),
        )
        assert resp.status_code == 200
        q = resp.json()
        assert q["question_visual"] is None
        assert q["question_image_url"] is None
        assert q["question_text"] == "Q?"  # required, so null is ignored
        assert q["explanation_visual"] == HTML  # not sent, so kept

    async def test_student_gets_explanation_only_after_finishing(
        self, client: AsyncClient, tutor: User, student: User, quiz_set: QuizSet
    ):
        qid = (await create(client, tutor, quiz_set)).json()["id"]
        url, headers = f"/api/quiz-sets/{quiz_set.id}/quiz", student_headers(student)
        assert (await client.post(f"{url}/start", headers=headers)).status_code == 200

        session = (await client.get(url, headers=headers)).json()
        question = session["questions"][0]
        assert question["question_visual"] == SVG
        assert question["option_visuals"]["A"] == MERMAID
        for hidden in ("correct_option", "explanation", "explanation_visual"):
            assert hidden not in question
        assert session["review"] is None

        await client.post(f"{url}/submit", json={"question_id": qid, "selected_option": "B"}, headers=headers)
        assert (await client.post(f"{url}/complete", headers=headers)).status_code == 200

        session = (await client.get(url, headers=headers)).json()
        assert session["progress"]["is_completed"] is True
        assert session["review"][0]["explanation_visual"] == HTML
        assert session["review"][0]["is_correct"] is True
