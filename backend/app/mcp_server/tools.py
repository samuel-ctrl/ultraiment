"""What Claude can do for a tutor.

There is deliberately no delete, unassign or reorder tool: those stay in the
tutor portal. Changes that students would notice, or that overwrite work, go
through needs_confirmation().
"""

import functools
import inspect
import json
import uuid
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Annotated, Any, Literal

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import database  # module ref so tests can patch async_session
from app.config import settings
from app.context import UserContext, set_current_logged_user
from app.mcp_server import videos
from app.mcp_server.safety import CONFIRMATION_REQUIRED, create_once, needs_confirmation, replay
from app.mcp_server.visuals import VISUAL_GUIDE, CheckedVisual, no_text_art
from app.models.book import Book
from app.models.book_assignment import BookAssignment
from app.models.question import Question
from app.models.subject import Subject
from app.models.topic import Topic
from app.models.topic_notes import TopicNotes
from app.models.user import User, UserType
from app.schemas.topic import MAX_VIDEO_SECONDS
from app.services import book as book_service
from app.services import quiz as quiz_service
from app.services import subject as subject_service
from app.services import topic as topic_service
from app.services.activity_log import log_activity, prepare_body_for_log
from app.services.assignment import assign_book_and_notify
from app.services.lookup import get_lookup_options
from app.services.student import list_students as query_students
from app.utils.notes_markdown import markdown_to_notes, notes_to_markdown

# --- Inputs ----------------------------------------------------------------

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
QuizText = Annotated[Text, AfterValidator(no_text_art)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Url = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Id = Annotated[uuid.UUID, Field(description="The id returned by a list or create tool")]
RequestId = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=8, max_length=100),
    Field(description="A new unique id for this create, such as a UUID. Reuse it only to retry the same "
                      "request after an error or timeout, so nothing is created twice."),
]
ConfirmationCode = Annotated[
    str | None,
    Field(description="Leave empty on the first call. Send the returned code only after the tutor agrees to the preview."),
]
Markdown = Annotated[
    str,
    StringConstraints(min_length=1, max_length=100_000),
    Field(description="Markdown with headings, lists, bold, italic, links, images, quotes and code. No tables. "
                      "Notes don't render LaTeX, so write maths in plain text or Unicode, e.g. x², √2, H₂O."),
]
Letter = Literal["A", "B", "C", "D"]
OptionDrawings = Annotated[dict[Letter, CheckedVisual], Field(min_length=1)]


class NewTopic(BaseModel):
    title: Title
    video_url: Url | None = Field(default=None, description="YouTube, Vimeo, public Instagram, Google Drive or direct video link, from the tutor")
    image_url: Url | None = Field(default=None, description="Needed if there is no video")
    video_start_seconds: int | None = Field(default=None, ge=0, le=MAX_VIDEO_SECONDS, description="Show only part of the video: where it starts")
    video_end_seconds: int | None = Field(default=None, gt=0, le=MAX_VIDEO_SECONDS, description="Where that part ends")


class Drawings(BaseModel):
    """The visuals of one question. Rules and examples are in visual_guide."""
    question_visual: CheckedVisual | None = Field(
        default=None, description="Shown while answering: pictures the situation. Must not show or hint at the answer.")
    option_visuals: OptionDrawings | None = Field(
        default=None, description="Only when the options themselves are pictures, such as four graphs. Keyed by letter.")
    explanation_visual: CheckedVisual | None = Field(
        default=None, description="Shown with the answer: pictures why it is right. Expected on every question.")


class NewQuestion(Drawings):
    question: QuizText = Field(description="Plain wording without decorative emojis. Maths may use LaTeX between dollar signs, e.g. $x^2$. Don't use $ for money.")
    option_a: QuizText
    option_b: QuizText
    option_c: QuizText
    option_d: QuizText
    correct_option: Letter = Field(description="The only correct option. Work it out again before sending.")
    explanation: QuizText = Field(description="Why that option is correct, in a sentence or two")
    time_limit_seconds: int = Field(default=60, ge=10, le=300)

    @model_validator(mode="after")
    def _options_differ(self):
        _require_different_options([self.option_a, self.option_b, self.option_c, self.option_d])
        return self


class QuestionDrawings(Drawings):
    question_id: Id

    @model_validator(mode="after")
    def _has_a_drawing(self):
        if not (self.question_visual or self.option_visuals or self.explanation_visual):
            raise ValueError("Send at least one visual for each question.")
        return self


def _require_different_options(options: list[str]) -> None:
    if len({o.strip() for o in options}) < 4:
        raise ValueError("The four options must all be different.")


# --- Plumbing --------------------------------------------------------------


@asynccontextmanager
async def _tutor():
    """A DB session and the signed-in tutor, with audit fields attributed to them."""
    token = get_access_token()
    if token is None or token.subject is None:
        raise ToolError("Sign in to ultrAIment again.")
    async with database.async_session() as db:
        user = await db.get(User, uuid.UUID(token.subject))
        if user is None or user.user_type != UserType.tutor:
            raise ToolError("Only tutors can use this.")
        set_current_logged_user(UserContext(user_id=str(user.id), name=user.name))
        try:
            yield db, user
        finally:
            set_current_logged_user(None)


def _reader(fn: Callable[..., Awaitable[dict]]):
    @functools.wraps(fn)
    async def run(**kwargs: Any) -> dict:
        async with _tutor() as (db, user):
            try:
                return await fn(db, user, **kwargs)
            except ValueError as e:
                raise ToolError(str(e)) from e
    return run


def _writer(fn: Callable[..., Awaitable[dict]], target_type: str):
    """Like _reader, plus an activity log row for each attempted change.

    Previews and replays change nothing, so they aren't logged.
    """
    @functools.wraps(fn)
    async def run(**kwargs: Any) -> dict:
        started_at = datetime.now(timezone.utc)
        result: dict = {}
        error: Exception | None = None
        async with _tutor() as (db, user):
            actor = {"actor_id": user.id, "actor_name": user.name, "actor_type": user.user_type.value}
            try:
                result = await fn(db, user, **kwargs)
            except Exception as e:  # noqa: BLE001 - logged, then re-raised below
                error = e
        expected = isinstance(error, ValueError)
        if result.get("status") != CONFIRMATION_REQUIRED and not result.get("already_done"):
            body = {k: v for k, v in kwargs.items() if v is not None}
            await log_activity(
                started_at=started_at, action=f"mcp_{fn.__name__}", method="POST", path=f"/mcp/{fn.__name__}",
                target_type=target_type, target_id=result.get("id"), target_name=result.get("title"),
                status_code=200 if error is None else 400 if expected else 500,
                outcome="success" if error is None else "client_error" if expected else "exception",
                error_message=str(error)[:1000] if error else None,
                meta={"request_body": prepare_body_for_log(
                    json.dumps(body, default=_jsonable).encode(), "application/json")},
                **actor,
            )
        if expected:
            raise ToolError(str(error)) from error
        if error:
            raise error
        return result
    return run


def _jsonable(value: Any) -> Any:
    return value.model_dump() if isinstance(value, BaseModel) else str(value)


async def _get(db: AsyncSession, model: type, item_id: uuid.UUID, what: str):
    item = await db.get(model, item_id)
    if item is None:
        raise ValueError(f"{what} not found. List them again to get the right id.")
    return item


async def _assigned_count(db: AsyncSession, book_id: uuid.UUID) -> int:
    return (await db.execute(
        select(func.count()).select_from(BookAssignment).where(BookAssignment.book_id == book_id)
    )).scalar() or 0


async def _count_by_topic(db: AsyncSession, model: type, topic_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    rows = await db.execute(
        select(model.topic_id, func.count()).where(model.topic_id.in_(topic_ids)).group_by(model.topic_id)
    )
    return dict(rows.all())


def _question_out(q: Question) -> dict:
    return {
        "id": str(q.id), "question": q.question_text,
        "options": {"A": q.option_a, "B": q.option_b, "C": q.option_c, "D": q.option_d},
        "correct_option": q.correct_option, "explanation": q.explanation,
        "time_limit_seconds": q.time_limit_seconds,
        "visuals": list(_drawings(q)),
    }


def _drawings(q: Question) -> dict[str, dict]:
    """A question's visuals by slot: question, explanation, or an option's letter."""
    slots = {"question": q.question_visual, "explanation": q.explanation_visual, **(q.option_visuals or {})}
    return {slot: visual for slot, visual in slots.items() if visual}


def _review_url(topic_id: uuid.UUID) -> str:
    return f"{settings.TUTOR_PORTAL_URL.rstrip('/')}/self-study/topics/{topic_id}/questions"


def _subject_out(s: Subject) -> dict:
    return {"id": str(s.id), "title": s.name, "icon": s.icon}


def _book_out(b: Book) -> dict:
    return {
        "id": str(b.id), "title": b.title, "standard": b.standard, "description": b.description,
        "thumbnail_url": b.thumbnail_url, "subject_id": str(b.subject_id),
    }


def _topic_out(t: Topic) -> dict:
    return {
        "id": str(t.id), "title": t.title, "video_url": t.video_url, "image_url": t.image_url,
        "video_start_seconds": t.video_start_seconds, "video_end_seconds": t.video_end_seconds,
    }


# --- Read ------------------------------------------------------------------


async def list_subjects(db: AsyncSession, user: User) -> dict:
    """List every subject, plus the class standards and subject icons that can be used when creating."""
    rows = await db.execute(
        select(Subject, func.count(Book.id)).outerjoin(Book, Book.subject_id == Subject.id)
        .group_by(Subject.id).order_by(Subject.name)
    )
    lookups = await get_lookup_options(db)
    return {
        "subjects": [{**_subject_out(s), "book_count": n} for s, n in rows.all()],
        "standards": [s["value"] for s in lookups["standards"]],
        "icons": sorted(subject_service.VALID_ICONS),
    }


async def list_books(db: AsyncSession, user: User, subject_id: Id) -> dict:
    """List the books in a subject, with how many topics and assigned students each has."""
    await _get(db, Subject, subject_id, "Subject")
    books = (await db.execute(
        select(Book).where(Book.subject_id == subject_id).order_by(Book.created_at)
    )).scalars().all()
    ids = [b.id for b in books]
    topics = await book_service.get_topic_counts(db, ids)
    assigned = dict((await db.execute(
        select(BookAssignment.book_id, func.count()).where(BookAssignment.book_id.in_(ids))
        .group_by(BookAssignment.book_id)
    )).all())
    return {"books": [
        {**_book_out(b), "topic_count": topics.get(b.id, 0), "assigned_students": assigned.get(b.id, 0)}
        for b in books
    ]}


async def get_book(db: AsyncSession, user: User, book_id: Id) -> dict:
    """Show a book with its topics in order: notes, number of questions, and how many lack an explanation visual."""
    book = await _get(db, Book, book_id, "Book")
    topics = await topic_service.list_topics(db, book_id)
    ids = [t.id for t in topics]
    notes, questions = await _count_by_topic(db, TopicNotes, ids), await _count_by_topic(db, Question, ids)
    undrawn = dict((await db.execute(
        select(Question.topic_id, func.count())
        .where(Question.topic_id.in_(ids), Question.explanation_visual.is_(None)).group_by(Question.topic_id)
    )).all())
    return {
        **_book_out(book),
        "assigned_students": await _assigned_count(db, book_id),
        "topics": [
            {
                **_topic_out(t), "has_notes": t.id in notes, "question_count": questions.get(t.id, 0),
                "questions_without_explanation_visual": undrawn.get(t.id, 0),
            } for t in topics
        ],
    }


async def get_notes(db: AsyncSession, user: User, topic_id: Id) -> dict:
    """Read a topic's notes as Markdown."""
    await _get(db, Topic, topic_id, "Topic")
    notes = await topic_service.get_topic_notes(db, topic_id)
    if notes is None:
        return {"has_notes": False}
    return {"has_notes": True, "title": notes.title, "markdown": notes_to_markdown(notes.content)}


async def list_questions(
    db: AsyncSession, user: User, topic_id: Id, page: Annotated[int, Field(ge=1)] = 1,
) -> dict:
    """List a topic's quiz questions with answers, 50 per page. "visuals" names the slots that have a drawing."""
    await _get(db, Topic, topic_id, "Topic")
    questions, total, _, _, pages = await quiz_service.list_questions(db, topic_id=topic_id, page=page, page_size=50)
    return {
        "total": total, "page": page, "total_pages": pages, "review_url": _review_url(topic_id),
        "questions": [_question_out(q) for q in questions],
    }


async def get_visuals(db: AsyncSession, user: User, question_id: Id) -> dict:
    """Read the code of a question's visuals, for example to fix one."""
    question = await _get(db, Question, question_id, "Question")
    _require_topic_question(question)
    return {"id": str(question.id), "question": question.question_text, "visuals": _drawings(question)}


async def visual_guide(db: AsyncSession, user: User) -> dict:
    """How to draw quiz visuals: which slot and type to use, the rules, and worked examples.

    Read it once before the first add_questions or set_visuals of a conversation.
    """
    return {"guide": VISUAL_GUIDE}


async def check_videos(
    db: AsyncSession, user: User, urls: Annotated[list[Url], Field(min_length=1, max_length=30)],
) -> dict:
    """Look up the title of YouTube and Vimeo links. Do this before create_topics or change_topic_video.

    If a title doesn't fit its topic or class, or one video covers several topics, ask the tutor.
    """
    # Nothing here needs the database, so don't hold a connection while waiting.
    await db.commit()
    return {"videos": await videos.look_up(urls)}


async def list_students(
    db: AsyncSession, user: User, standard: str | None = None, section: str | None = None,
    search: str = "", page: Annotated[int, Field(ge=1)] = 1,
) -> dict:
    """List students to assign books to, 100 per page. Filter by class standard, section or name."""
    students, total, _, _, pages = await query_students(
        db, page=page, page_size=100, search=search, sort_by="name", sort_order="asc",
        standard=standard, section=section.strip().upper() if section else None,
    )
    return {
        "total": total, "page": page, "total_pages": pages,
        "students": [
            {"id": str(s.id), "name": s.name, "standard": s.standard, "section": s.section} for s in students
        ],
    }


# --- Create ----------------------------------------------------------------


async def create_subject(
    db: AsyncSession, user: User, name: Title, request_id: RequestId,
    icon: Annotated[str, Field(description="One of the icons from list_subjects")] = "book",
) -> dict:
    """Create a subject, such as Physics."""
    args = [name, icon]
    if done := await replay(db, user, request_id, "create_subject", args):
        return done
    same = (await db.execute(
        select(Subject).where(func.lower(Subject.name) == name.lower()).limit(1)
    )).scalar_one_or_none()
    if same:
        raise ValueError(f"The subject '{same.name}' already exists (id {same.id}). Use that one.")

    async def create() -> dict:
        return _subject_out(await subject_service.create_subject(db, name=name, icon=icon))
    return await create_once(db, user, request_id, "create_subject", args, create)


async def create_book(
    db: AsyncSession, user: User, subject_id: Id, title: Title,
    standard: Annotated[str, Field(description="Class standard, exactly as given by list_subjects")],
    request_id: RequestId, description: Text | None = None, thumbnail_url: Url | None = None,
) -> dict:
    """Create a book in a subject. Students can't see it until it is assigned."""
    args = [str(subject_id), title, standard, description, thumbnail_url]
    if done := await replay(db, user, request_id, "create_book", args):
        return done
    await _get(db, Subject, subject_id, "Subject")
    same = (await db.execute(select(Book).where(
        Book.subject_id == subject_id, Book.standard == standard, func.lower(Book.title) == title.lower(),
    ).limit(1))).scalar_one_or_none()
    if same:
        raise ValueError(f"The book '{same.title}' already exists for this class (id {same.id}). Use that one or pick another title.")

    async def create() -> dict:
        return _book_out(await book_service.create_book(
            db, title=title, subject_id=subject_id, standard=standard,
            description=description, thumbnail_url=thumbnail_url,
        ))
    return await create_once(db, user, request_id, "create_book", args, create)


async def create_topics(
    db: AsyncSession, user: User, book_id: Id,
    topics: Annotated[list[NewTopic], Field(min_length=1, max_length=50)],
    request_id: RequestId,
    same_video_is_intended: Annotated[bool, Field(
        description="True only if the tutor said that several topics should play the same part of one video")] = False,
    confirmation_code: ConfirmationCode = None,
) -> dict:
    """Add topics to the end of a book, in the order given. Each needs a video or image link from the tutor.

    If one video covers several topics, give each its own start and end time.
    Asks for confirmation if the book is already assigned, because students see new topics immediately.
    """
    items = [t.model_dump() for t in topics]
    args = [str(book_id), items]
    if done := await replay(db, user, request_id, "create_topics", args):
        return done
    book = await _get(db, Book, book_id, "Book")
    for item in items:
        for url in filter(None, (item["video_url"], item["image_url"])):
            videos.refuse_placeholder(url)
    if not same_video_is_intended:
        _refuse_repeated_video(await topic_service.list_topics(db, book_id), topics)
    if assigned := await _assigned_count(db, book_id):
        if ask := needs_confirmation(
            user=user, tool="create_topics", change=args, state=None, code=confirmation_code,
            preview={
                "book": book.title, "new_topics": [t.title for t in topics], "assigned_students": assigned,
                "effect": "Students see these topics immediately. Anyone who had finished the book must "
                          "complete them before its test unlocks again.",
            },
        ):
            return ask

    async def create() -> dict:
        created = await topic_service.create_topics(db, book_id, items)
        return {"id": str(book_id), "title": book.title, "topics": [_topic_out(t) for t in created]}
    return await create_once(db, user, request_id, "create_topics", args, create)


def _refuse_repeated_video(existing: list[Topic], new: list[NewTopic]) -> None:
    seen: dict[tuple, str] = {}
    for topic in (*existing, *new):
        if not topic.video_url:
            continue
        part = (videos.video_key(topic.video_url), topic.video_start_seconds or 0, topic.video_end_seconds)
        if topic in new and part in seen:
            raise ValueError(
                f"'{topic.title}' would play exactly the same video as '{seen[part]}'. Ask the tutor for the start and "
                "end time of each topic's part, or for another video. Set same_video_is_intended only if they want this."
            )
        seen.setdefault(part, topic.title)


async def create_notes(db: AsyncSession, user: User, topic_id: Id, title: Title, markdown: Markdown) -> dict:
    """Write notes for a topic that has none. Use replace_notes if it already has some."""
    topic = await _get(db, Topic, topic_id, "Topic")
    content = markdown_to_notes(markdown)
    out = {"id": str(topic.id), "title": topic.title, "notes_title": title}
    existing = await topic_service.get_topic_notes(db, topic_id)
    if existing:
        if existing.title == title and existing.content == content:
            return {**out, "already_done": True}
        raise ValueError("This topic already has notes. Read them with get_notes, then use replace_notes to change them.")
    await topic_service.create_or_update_topic_notes(db, topic_id, user.id, title, content)
    return out


async def add_questions(
    db: AsyncSession, user: User, topic_id: Id,
    questions: Annotated[list[NewQuestion], Field(min_length=1, max_length=50)],
    request_id: RequestId, confirmation_code: ConfirmationCode = None,
) -> dict:
    """Add multiple-choice questions, with their visuals, to the end of a topic's quiz.

    Read visual_guide first. Send 3 to 5 questions per call, because drawings are long. Every question needs an
    explanation_visual; add a question_visual when there is something to picture. Vary which option is correct.
    Asks for confirmation if the book is already assigned, because the quiz changes for students immediately.
    For such a book, add the questions without visuals first, then draw them with set_visuals.
    """
    args = [str(topic_id), [q.model_dump() for q in questions]]
    if done := await replay(db, user, request_id, "add_questions", args):
        return done
    topic = await _get(db, Topic, topic_id, "Topic")
    if assigned := await _assigned_count(db, topic.book_id):
        if ask := needs_confirmation(
            user=user, tool="add_questions", change=args, state=None, code=confirmation_code,
            preview={
                "topic": topic.title, "assigned_students": assigned,
                "questions": [
                    {**q.model_dump(exclude=set(Drawings.model_fields)), "visuals": list(_sent_slots(q))} for q in questions
                ],
                "effect": "The quiz changes for students immediately. If the topic had no quiz before, "
                          "students must now complete it to unlock the next topic.",
            },
        ):
            return ask

    async def create() -> dict:
        created = await quiz_service.bulk_create_questions(db, topic_id=topic_id, questions_data=[
            {("question_text" if k == "question" else k): v for k, v in q.model_dump().items()} for q in questions
        ])
        undrawn = [str(q.id) for q in created if not q.explanation_visual]
        return {
            "id": str(topic_id), "title": topic.title, "added": len(created),
            "question_ids": [str(q.id) for q in created], "review_url": _review_url(topic_id),
            **({
                "without_explanation_visual": undrawn,
                "next_step": "These questions have no drawing that explains the answer. Add one to each with set_visuals.",
            } if undrawn else {}),
        }
    return await create_once(db, user, request_id, "add_questions", args, create)


def _sent_slots(drawings: Drawings) -> dict[str, dict]:
    slots = {
        "question": drawings.question_visual, "explanation": drawings.explanation_visual,
        **(drawings.option_visuals or {}),
    }
    return {slot: visual.model_dump() for slot, visual in slots.items() if visual}


# --- Low-risk edits --------------------------------------------------------


async def update_subject(
    db: AsyncSession, user: User, subject_id: Id, name: Title | None = None, icon: str | None = None,
) -> dict:
    """Change a subject's name or icon. Leave a field out to keep it."""
    subject = await _get(db, Subject, subject_id, "Subject")
    if icon is not None and icon not in subject_service.VALID_ICONS:
        raise ValueError(f"Unknown icon '{icon}'. See list_subjects for the choices.")
    return _subject_out(await subject_service.update_subject(db, subject, name=name, icon=icon))


async def update_book(
    db: AsyncSession, user: User, book_id: Id, title: Title | None = None,
    description: Text | None = None, thumbnail_url: Url | None = None,
) -> dict:
    """Change a book's title, description or thumbnail. Leave a field out to keep it."""
    book = await _get(db, Book, book_id, "Book")
    return _book_out(await book_service.update_book(
        db, book, title=title, description=description, thumbnail_url=thumbnail_url,
    ))


async def rename_topic(db: AsyncSession, user: User, topic_id: Id, title: Title) -> dict:
    """Change a topic's title."""
    topic = await _get(db, Topic, topic_id, "Topic")
    return _topic_out(await topic_service.update_topic(db, topic, title=title))


async def update_explanation(db: AsyncSession, user: User, question_id: Id, explanation: QuizText) -> dict:
    """Change the explanation shown with a question's answer. Doesn't change the question or its answer."""
    question = await _get(db, Question, question_id, "Question")
    _require_topic_question(question)
    return _question_out(await quiz_service.update_question(db, question, {"explanation": explanation}))


def _require_topic_question(question: Question) -> None:
    # Quiz Sets share the questions table but aren't part of this connector.
    if question.topic_id is None:
        raise ValueError("That question belongs to a Quiz Set. Edit it in the tutor portal.")


# --- Confirmed changes -----------------------------------------------------


async def replace_notes(
    db: AsyncSession, user: User, topic_id: Id, title: Title, markdown: Markdown,
    confirmation_code: ConfirmationCode = None,
) -> dict:
    """Overwrite a topic's existing notes. The old version can't be recovered, so this always asks for confirmation."""
    topic = await _get(db, Topic, topic_id, "Topic")
    content = markdown_to_notes(markdown)
    notes = await topic_service.get_topic_notes(db, topic_id)
    if notes is None:
        raise ValueError("This topic has no notes yet. Use create_notes.")
    out = {"id": str(topic.id), "title": topic.title, "notes_title": title}
    if notes.title == title and notes.content == content:
        return {**out, "already_done": True}
    if ask := needs_confirmation(
        user=user, tool="replace_notes", change=[str(topic_id), title, content],
        state=[notes.title, notes.content], code=confirmation_code,
        preview={
            "topic": topic.title,
            "current": {"title": notes.title, "markdown": notes_to_markdown(notes.content)},
            "new": {"title": title, "markdown": notes_to_markdown(content)},
            "effect": "The current notes are permanently overwritten.",
        },
    ):
        return ask
    await topic_service.create_or_update_topic_notes(db, topic_id, user.id, title, content)
    return out


async def change_topic_video(
    db: AsyncSession, user: User, topic_id: Id, video_url: Url,
    video_start_seconds: Annotated[int | None, Field(ge=0, le=MAX_VIDEO_SECONDS)] = None,
    video_end_seconds: Annotated[int | None, Field(gt=0, le=MAX_VIDEO_SECONDS)] = None,
    confirmation_code: ConfirmationCode = None,
) -> dict:
    """Change a topic's video link and which part is shown. Without start and end, the whole video plays.

    Always asks for confirmation.
    """
    topic = await _get(db, Topic, topic_id, "Topic")
    new = [video_url, video_start_seconds, video_end_seconds]
    old = [topic.video_url, topic.video_start_seconds, topic.video_end_seconds]
    if new == old:
        return {**_topic_out(topic), "already_done": True}
    book_service.validate_url(video_url)
    videos.refuse_placeholder(video_url)
    topic_service.validate_video_segment(*new)
    fields = ("video_url", "video_start_seconds", "video_end_seconds")
    if ask := needs_confirmation(
        user=user, tool="change_topic_video", change=[str(topic_id), new], state=old, code=confirmation_code,
        preview={
            "topic": topic.title, "current": dict(zip(fields, old)), "new": dict(zip(fields, new)),
            "assigned_students": await _assigned_count(db, topic.book_id),
        },
    ):
        return ask
    return _topic_out(await topic_service.update_topic(
        db, topic, video_url=video_url,
        video_start_seconds=video_start_seconds, video_end_seconds=video_end_seconds,
    ))


async def change_question(
    db: AsyncSession, user: User, question_id: Id, question: QuizText | None = None,
    option_a: QuizText | None = None, option_b: QuizText | None = None,
    option_c: QuizText | None = None, option_d: QuizText | None = None,
    correct_option: Letter | None = None, explanation: QuizText | None = None,
    time_limit_seconds: Annotated[int | None, Field(ge=10, le=300)] = None,
    confirmation_code: ConfirmationCode = None,
) -> dict:
    """Change a question's text, options, correct answer or time limit. Leave a field out to keep it.

    Always asks for confirmation. Scores of students who already took the quiz are not recalculated.
    Its visuals don't change with it: if they no longer match, redraw them with set_visuals.
    """
    item = await _get(db, Question, question_id, "Question")
    _require_topic_question(item)
    sent = {
        "question_text": question, "option_a": option_a, "option_b": option_b, "option_c": option_c,
        "option_d": option_d, "correct_option": correct_option, "explanation": explanation,
        "time_limit_seconds": time_limit_seconds,
    }
    changes = {k: v for k, v in sent.items() if v is not None and v != getattr(item, k)}
    if not changes:
        return {**_question_out(item), "already_done": True}
    _require_different_options([changes.get(k, getattr(item, k)) for k in ("option_a", "option_b", "option_c", "option_d")])
    before = _question_out(item)
    if ask := needs_confirmation(
        user=user, tool="change_question", change=[str(question_id), changes], state=before, code=confirmation_code,
        preview={
            "current": before, "changes": changes,
            "effect": "Scores of students who already took this quiz are not recalculated.",
        },
    ):
        return ask
    return _question_out(await quiz_service.update_question(db, item, changes))


async def set_visuals(
    db: AsyncSession, user: User, topic_id: Id,
    drawings: Annotated[list[QuestionDrawings], Field(min_length=1, max_length=10)],
    confirmation_code: ConfirmationCode = None,
) -> dict:
    """Draw visuals for questions that are already in a topic's quiz. Slots you leave out stay as they are.

    Read visual_guide first, and list_questions to see what each question asks and which slots are empty.
    Send 3 to 5 questions per call. Asks for confirmation only if a drawing would replace an existing one.
    Visuals can be removed only in the tutor portal.
    """
    topic = await _get(db, Topic, topic_id, "Topic")
    ids = [d.question_id for d in drawings]
    if len(set(ids)) < len(ids):
        raise ValueError("Send each question only once.")
    questions = {q.id: q for q in (await db.execute(
        select(Question).where(Question.id.in_(ids), Question.topic_id == topic_id)
    )).scalars()}
    if missing := [str(i) for i in ids if i not in questions]:
        raise ValueError(f"Not questions of this topic: {', '.join(missing)}. Use ids from list_questions.")

    new = {str(d.question_id): _sent_slots(d) for d in drawings}
    old = {str(q.id): _drawings(q) for q in questions.values()}
    replaced = {
        i: {slot: old[i][slot] for slot, visual in slots.items() if old[i].get(slot, visual) != visual}
        for i, slots in new.items()
    }
    if any(replaced.values()):
        if ask := needs_confirmation(
            user=user, tool="set_visuals", change=[str(topic_id), new], state=replaced, code=confirmation_code,
            preview={
                "topic": topic.title,
                "replaces": [
                    {"question": questions[uuid.UUID(i)].question_text, "visuals": list(slots)}
                    for i, slots in replaced.items() if slots
                ],
                "effect": "The current drawings are permanently overwritten.",
            },
        ):
            return ask
    await quiz_service.update_questions(db, [
        (questions[uuid.UUID(i)], _visual_fields({**old[i], **slots})) for i, slots in new.items()
    ])
    return {
        "id": str(topic.id), "title": topic.title, "review_url": _review_url(topic_id),
        "questions": [{"id": str(i), "visuals": list(_drawings(questions[i]))} for i in ids],
    }


def _visual_fields(slots: dict[str, dict]) -> dict:
    options = {letter: slots[letter] for letter in "ABCD" if letter in slots}
    return {
        "question_visual": slots.get("question"), "option_visuals": options or None,
        "explanation_visual": slots.get("explanation"),
    }


async def assign_book(
    db: AsyncSession, user: User, book_id: Id,
    student_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=500, description="Ids from list_students")],
    confirmation_code: ConfirmationCode = None,
) -> dict:
    """Assign a book to students. They are notified and can open it immediately, so this always asks for confirmation."""
    book = await _get(db, Book, book_id, "Book")
    wanted = list(dict.fromkeys(student_ids))
    students = {s.id: s for s in (await db.execute(
        select(User).where(User.id.in_(wanted), User.user_type == UserType.student)
    )).scalars()}
    if missing := [str(i) for i in wanted if i not in students]:
        raise ValueError(f"These are not students: {', '.join(missing)}. Use ids from list_students.")
    already = set((await db.execute(
        select(BookAssignment.student_id).where(
            BookAssignment.book_id == book_id, BookAssignment.student_id.in_(wanted))
    )).scalars())
    new = [i for i in wanted if i not in already]
    out = {"id": str(book.id), "title": book.title, "already_had_it": len(already)}
    if not new:
        return {**out, "assigned": 0, "already_done": True}

    topics = await topic_service.list_topics(db, book_id)
    if not topics:
        raise ValueError("This book has no topics yet. Add some before assigning it.")
    ids = [t.id for t in topics]
    notes, questions = await _count_by_topic(db, TopicNotes, ids), await _count_by_topic(db, Question, ids)
    content = [
        {"title": t.title, "has_notes": t.id in notes, "question_count": questions.get(t.id, 0)} for t in topics
    ]
    if ask := needs_confirmation(
        user=user, tool="assign_book", change=[str(book_id), sorted(map(str, new))], state=content,
        code=confirmation_code,
        preview={
            "book": book.title, "standard": book.standard, "topics": content,
            "students": [{"name": students[i].name, "standard": students[i].standard, "section": students[i].section} for i in new],
            "already_had_it": len(already),
            "effect": "These students are notified and can open the book immediately. Unassigning is only possible in the tutor portal.",
        },
    ):
        return ask
    created = await assign_book_and_notify(db, book_id=book_id, student_ids=new, tutor=user)
    return {**out, "assigned": len(created)}


# --- Registration ----------------------------------------------------------

READ = [
    (list_subjects, "List subjects"),
    (list_books, "List books"),
    (get_book, "Show a book and its topics"),
    (get_notes, "Read topic notes"),
    (list_questions, "List quiz questions"),
    (get_visuals, "Read a question's visuals"),
    (visual_guide, "How to draw quiz visuals"),
    (list_students, "List students"),
]

# (function, title, activity log target, can it overwrite or affect existing work?)
WRITE = [
    (create_subject, "Create a subject", "subjects", False),
    (create_book, "Create a book", "books", False),
    (create_topics, "Add topics to a book", "books", False),
    (create_notes, "Write topic notes", "topics", False),
    (add_questions, "Add quiz questions", "topics", False),
    (update_subject, "Edit subject name or icon", "subjects", False),
    (update_book, "Edit book details", "books", False),
    (rename_topic, "Rename a topic", "topics", False),
    (update_explanation, "Edit a question's explanation", "questions", False),
    (replace_notes, "Replace topic notes", "topics", True),
    (change_topic_video, "Change a topic's video", "topics", True),
    (change_question, "Change a quiz question", "questions", True),
    (set_visuals, "Draw visuals for quiz questions", "topics", True),
    (assign_book, "Assign a book to students", "books", True),
]


def register_tools(server: MCPServer) -> None:
    for fn, title in READ:
        _add(server, fn, _reader(fn), title, ToolAnnotations(read_only_hint=True, open_world_hint=False))
    _add(server, check_videos, _reader(check_videos), "Check video links",
         ToolAnnotations(read_only_hint=True, open_world_hint=True))
    for fn, title, target, destructive in WRITE:
        _add(server, fn, _writer(fn, target), title, ToolAnnotations(
            read_only_hint=False, destructive_hint=destructive, idempotent_hint=True, open_world_hint=False,
        ))


def _add(server: MCPServer, fn: Callable, run: Callable, title: str, annotations: ToolAnnotations) -> None:
    # Hide db and user from the signature the tool schema is built from.
    signature = inspect.signature(fn)
    run.__signature__ = signature.replace(  # type: ignore[attr-defined]
        parameters=[
            p.replace(kind=inspect.Parameter.KEYWORD_ONLY)
            for name, p in signature.parameters.items() if name not in ("db", "user")
        ],
    )
    del run.__wrapped__  # type: ignore[attr-defined]
    run.__annotations__ = {k: v for k, v in fn.__annotations__.items() if k not in ("db", "user")}
    server.tool(name=fn.__name__, title=title, annotations=annotations, structured_output=False)(run)
