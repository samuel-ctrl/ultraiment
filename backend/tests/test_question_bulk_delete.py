"""POST /api/questions/bulk-delete"""
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.question import Question
from app.models.quiz_set import QuizSet
from app.models.user import User
from tests.conftest import student_headers, tutor_headers

URL = "/api/questions/bulk-delete"


@pytest.fixture
async def question_ids(db: AsyncSession, tutor: User) -> list[str]:
    qs = QuizSet(id=uuid.uuid4(), tutor_id=tutor.id, name="Set")
    questions = [
        Question(
            id=uuid.uuid4(), quiz_set_id=qs.id, question_text=f"Q{i}",
            option_a="a", option_b="b", option_c="c", option_d="d", correct_option="A",
        )
        for i in range(3)
    ]
    db.add_all([qs, *questions])
    await db.commit()
    return [str(q.id) for q in questions]


async def remaining(db: AsyncSession) -> set[str]:
    return {str(i) for i in (await db.execute(select(Question.id))).scalars()}


@pytest.mark.asyncio
class TestBulkDelete:
    async def test_deletes_only_selected(self, client: AsyncClient, db: AsyncSession, tutor: User, question_ids):
        resp = await client.post(URL, json={"question_ids": question_ids[:2]}, headers=tutor_headers(tutor))
        assert resp.status_code == 200
        assert resp.json() == {"deleted": 2}
        assert await remaining(db) == {question_ids[2]}

    async def test_ignores_already_deleted(self, client: AsyncClient, tutor: User, question_ids):
        ids = [question_ids[0], str(uuid.uuid4())]
        resp = await client.post(URL, json={"question_ids": ids}, headers=tutor_headers(tutor))
        assert resp.json() == {"deleted": 1}

    @pytest.mark.parametrize("ids", [[], ["not-an-id"]])
    async def test_rejects_bad_input(self, client: AsyncClient, tutor: User, ids):
        resp = await client.post(URL, json={"question_ids": ids}, headers=tutor_headers(tutor))
        assert resp.status_code == 422

    async def test_student_forbidden(
        self, client: AsyncClient, db: AsyncSession, student: User, question_ids
    ):
        resp = await client.post(URL, json={"question_ids": question_ids}, headers=student_headers(student))
        assert resp.status_code == 403
        assert len(await remaining(db)) == 3
