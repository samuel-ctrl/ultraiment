"""OAuth 2.1 grants for the Claude connector.

Tokens are random strings, not JWTs, so the regular API (which only accepts
its own JWTs) rejects them. That is what keeps a connected app away from the
delete endpoints; do not make these tokens valid there.
"""

import base64
import hashlib
import hmac
import secrets
import time
import uuid
from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.mcp import OAuthClient, OAuthGrant, OAuthSecret
from app.models.user import User, UserType

SCOPE = "learning:write"

CODE_TTL = 5 * 60
ACCESS_TTL = 60 * 60
REFRESH_TTL = 60 * 24 * 60 * 60
# A refresh whose response got lost is retried with the same token. Allow that
# briefly; later reuse means the token leaked, and ends the grant.
REFRESH_RETRY_WINDOW = 60

CLAUDE_CALLBACK = "https://claude.ai/api/mcp/auth_callback"
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


class InvalidGrant(Exception):
    pass


@dataclass
class TokenPair:
    access_token: str
    refresh_token: str
    scope: str


def _now() -> int:
    return int(time.time())


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _is_loopback(uri: str) -> bool:
    try:
        parts = urlsplit(uri)
        return (
            parts.scheme == "http"
            and parts.hostname in LOOPBACK_HOSTS
            and parts.username is None
            and not parts.fragment
        )
    except ValueError:
        return False


def is_allowed_redirect(uri: str) -> bool:
    """Only Claude's own callback, or an app on the tutor's own computer (Claude Code)."""
    return uri == CLAUDE_CALLBACK or _is_loopback(uri)


def redirect_matches(uri: str, registered: list[str]) -> bool:
    """Exact match, except that a loopback port may differ (RFC 8252)."""
    if uri in registered:
        return True
    if not _is_loopback(uri):
        return False
    want = urlsplit(uri)
    return any(
        _is_loopback(r)
        and (urlsplit(r).hostname, urlsplit(r).path, urlsplit(r).query) == (want.hostname, want.path, want.query)
        for r in registered
    )


async def register_client(db: AsyncSession, name: str, redirect_uris: list[str]) -> OAuthClient:
    client = OAuthClient(client_id=secrets.token_urlsafe(24), name=name[:255], redirect_uris=redirect_uris)
    db.add(client)
    await db.commit()
    return client


async def get_client(db: AsyncSession, client_id: str) -> OAuthClient | None:
    return (await db.execute(select(OAuthClient).where(OAuthClient.client_id == client_id))).scalar_one_or_none()


async def issue_code(
    db: AsyncSession, *, user_id: uuid.UUID, client_id: str, redirect_uri: str, code_challenge: str,
) -> str:
    grant = OAuthGrant(id=uuid.uuid4(), user_id=user_id, client_id=client_id, scope=SCOPE)
    db.add(grant)
    await db.flush()
    code = secrets.token_urlsafe(32)
    db.add(OAuthSecret(
        secret_hash=_hash(code), kind="code", grant_id=grant.id, expires_at=_now() + CODE_TTL,
        redirect_uri=redirect_uri, code_challenge=code_challenge,
    ))
    await db.commit()
    return code


async def _find(db: AsyncSession, secret: str, kind: str) -> tuple[OAuthSecret, OAuthGrant, User] | None:
    """A secret whose grant is live and still belongs to a tutor. Does not check expiry or use."""
    row = (await db.execute(
        select(OAuthSecret, OAuthGrant, User)
        .join(OAuthGrant, OAuthGrant.id == OAuthSecret.grant_id)
        .join(User, User.id == OAuthGrant.user_id)
        .where(
            OAuthSecret.secret_hash == _hash(secret),
            OAuthSecret.kind == kind,
            OAuthGrant.revoked_at.is_(None),
            User.user_type == UserType.tutor,
        )
    )).first()
    return tuple(row) if row else None


async def _mark_used(db: AsyncSession, secret_hash: str) -> bool:
    """Claim a one-time secret. False if someone else already did."""
    result = await db.execute(
        update(OAuthSecret)
        .where(OAuthSecret.secret_hash == secret_hash, OAuthSecret.used_at.is_(None))
        .values(used_at=_now())
    )
    return result.rowcount == 1


async def _revoke(db: AsyncSession, grant_id: uuid.UUID) -> None:
    await db.execute(update(OAuthGrant).where(OAuthGrant.id == grant_id).values(revoked_at=_now()))
    await db.commit()


async def _issue_pair(db: AsyncSession, grant: OAuthGrant) -> TokenPair:
    now = _now()
    pair = TokenPair(secrets.token_urlsafe(32), secrets.token_urlsafe(32), grant.scope)
    await db.execute(delete(OAuthSecret).where(OAuthSecret.grant_id == grant.id, OAuthSecret.expires_at < now))
    db.add(OAuthSecret(
        secret_hash=_hash(pair.access_token), kind="access", grant_id=grant.id, expires_at=now + ACCESS_TTL,
    ))
    db.add(OAuthSecret(
        secret_hash=_hash(pair.refresh_token), kind="refresh", grant_id=grant.id, expires_at=now + REFRESH_TTL,
    ))
    await db.commit()
    return pair


def _verifier_matches(verifier: str, challenge: str | None) -> bool:
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    return hmac.compare_digest(digest, (challenge or "").encode())


async def exchange_code(
    db: AsyncSession, *, code: str, client_id: str, redirect_uri: str, code_verifier: str,
) -> TokenPair:
    found = await _find(db, code, "code")
    if found is None:
        raise InvalidGrant("The authorization code is not valid.")
    secret, grant, _ = found
    if (
        secret.expires_at < _now()
        or grant.client_id != client_id
        or secret.redirect_uri != redirect_uri
        or not _verifier_matches(code_verifier, secret.code_challenge)
    ):
        raise InvalidGrant("The authorization code is not valid.")
    if not await _mark_used(db, secret.secret_hash):
        # A second use means the code leaked, so end what the first use gave out.
        await _revoke(db, grant.id)
        raise InvalidGrant("The authorization code was already used.")
    return await _issue_pair(db, grant)


async def refresh(db: AsyncSession, *, refresh_token: str, client_id: str) -> TokenPair:
    found = await _find(db, refresh_token, "refresh")
    if found is None:
        raise InvalidGrant("The refresh token is not valid.")
    secret, grant, _ = found
    if secret.expires_at < _now() or grant.client_id != client_id:
        raise InvalidGrant("The refresh token is not valid.")
    if not await _mark_used(db, secret.secret_hash):
        await db.refresh(secret)
        if secret.used_at is None or _now() - secret.used_at > REFRESH_RETRY_WINDOW:
            await _revoke(db, grant.id)
            raise InvalidGrant("The refresh token was already used.")
    return await _issue_pair(db, grant)


async def find_access(db: AsyncSession, token: str) -> tuple[OAuthSecret, OAuthGrant, User] | None:
    found = await _find(db, token, "access")
    if found is None or found[0].expires_at < _now():
        return None
    return found


async def revoke_token(db: AsyncSession, token: str) -> None:
    """End the grant behind an access or refresh token. Unknown tokens are ignored (RFC 7009)."""
    for kind in ("refresh", "access"):
        found = await _find(db, token, kind)
        if found:
            await _revoke(db, found[1].id)
            return


async def revoke_user_grants(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Disconnect every app a user approved. The caller commits."""
    await db.execute(
        update(OAuthGrant)
        .where(OAuthGrant.user_id == user_id, OAuthGrant.revoked_at.is_(None))
        .values(revoked_at=_now())
    )
