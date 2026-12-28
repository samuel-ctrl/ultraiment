"""Two guards for tools that write: confirm risky changes, and never create twice."""

import hashlib
import hmac
import json
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.mcp import McpRequest
from app.models.user import User

CONFIRM_TTL = 15 * 60
CONFIRMATION_REQUIRED = "confirmation_required"


def fingerprint(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def _sign(expires: int, user: User, tool: str, change: Any, state: Any) -> str:
    message = f"mcp-confirm:{expires}:{fingerprint(str(user.id), tool, change, state)}"
    return hmac.new(settings.JWT_SECRET.encode(), message.encode(), hashlib.sha256).hexdigest()[:32]


def needs_confirmation(
    *, user: User, tool: str, change: Any, state: Any, code: str | None, preview: dict,
) -> dict | None:
    """None if `code` approves exactly this change; otherwise the preview to show the tutor.

    The code is tied to the user, the change and the current `state`, so it can't
    approve something different, or a change to data that has moved on since.
    """
    now = int(time.time())
    expires_text, _, signature = (code or "").partition(".")
    if expires_text.isdecimal() and len(expires_text) <= 12 and int(expires_text) >= now:
        if hmac.compare_digest(signature.encode(), _sign(int(expires_text), user, tool, change, state).encode()):
            return None

    expires = now + CONFIRM_TTL
    result = {
        "status": CONFIRMATION_REQUIRED,
        "message": (
            "Nothing has changed yet. Show this preview to the tutor. Only after they clearly agree, "
            "call the tool again with the same values and this confirmation_code."
        ),
        "preview": preview,
        "confirmation_code": f"{expires}.{_sign(expires, user, tool, change, state)}",
    }
    if code:
        result["message"] = "That code is expired or no longer matches the change. " + result["message"]
    return result


async def replay(db: AsyncSession, user: User, request_id: str, tool: str, args: Any) -> dict | None:
    """The saved result, if this request already succeeded."""
    row = await db.get(McpRequest, (user.id, request_id))
    if row is None:
        return None
    if row.fingerprint != fingerprint(tool, args):
        raise ValueError("This request_id was used for a different request. Use a new one.")
    if row.result is None:
        raise ValueError(
            "An earlier attempt with this request_id is still running or stopped midway. "
            "List the content to see what was saved, then use a new request_id for anything missing."
        )
    return {**row.result, "already_done": True}


async def create_once(
    db: AsyncSession, user: User, request_id: str, tool: str, args: Any, create: Callable[[], Awaitable[dict]],
) -> dict:
    """Run `create` unless this request_id already did. Call `replay` first."""
    key = (McpRequest.user_id == user.id) & (McpRequest.request_id == request_id)
    # Retries happen within minutes; drop this tutor's old rows while we're here.
    await db.execute(delete(McpRequest).where(
        McpRequest.user_id == user.id, McpRequest.created_at < datetime.now(timezone.utc) - timedelta(days=30),
    ))
    db.add(McpRequest(user_id=user.id, request_id=request_id, fingerprint=fingerprint(tool, args)))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ValueError("The same request is already being processed. List the content to see the result.")

    try:
        result = await create()
    except Exception:
        # Each create is a single commit, so a failure saved nothing: allow a retry.
        await db.rollback()
        await db.execute(delete(McpRequest).where(key))
        await db.commit()
        raise
    await db.execute(update(McpRequest).where(key).values(result=result))
    await db.commit()
    return result
