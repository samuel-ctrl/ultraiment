"""Sign-in for the Claude connector: discovery, registration, consent and tokens.

Public routes (see AuthMiddleware). Included only when MCP_PUBLIC_URL is set.
"""

import re
from datetime import datetime, timezone
from html import escape
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.dependencies import get_db
from app.models.mcp import OAuthClient
from app.models.user import UserType
from app.routers.auth import _client_ip
from app.services import oauth
from app.services.activity_log import log_activity_background
from app.services.auth import authenticate_user

router = APIRouter(tags=["oauth"], include_in_schema=False)

NO_STORE = {"Cache-Control": "no-store"}
PAGE_HEADERS = {
    **NO_STORE,
    # No form-action: browsers apply it to the redirect back to Claude too.
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


def _error(code: str, description: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": code, "error_description": description}, status_code=status, headers=NO_STORE)


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
async def protected_resource_metadata():
    return {
        "resource": settings.mcp_resource_url,
        "authorization_servers": [settings.mcp_base_url],
        "scopes_supported": [oauth.SCOPE],
        "bearer_methods_supported": ["header"],
        "resource_name": "ultrAIment",
    }


@router.get("/.well-known/oauth-authorization-server")
async def authorization_server_metadata():
    base = settings.mcp_base_url
    return {
        "issuer": base,
        "authorization_endpoint": f"{base}/oauth/authorize",
        "token_endpoint": f"{base}/oauth/token",
        "registration_endpoint": f"{base}/oauth/register",
        "revocation_endpoint": f"{base}/oauth/revoke",
        "scopes_supported": [oauth.SCOPE],
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": ["none"],
        "revocation_endpoint_auth_methods_supported": ["none"],
        "code_challenge_methods_supported": ["S256"],
    }


# ---------------------------------------------------------------------------
# Client registration (RFC 7591)
# ---------------------------------------------------------------------------


class RegistrationRequest(BaseModel):
    redirect_uris: list[str]
    client_name: str | None = None


@router.post("/oauth/register")
async def register(request: Request, db: AsyncSession = Depends(get_db)):
    try:
        body = RegistrationRequest.model_validate_json(await request.body())
    except ValidationError:
        return _error("invalid_client_metadata", "redirect_uris is required.")
    uris = body.redirect_uris
    if not 1 <= len(uris) <= 10 or any(len(u) > 500 or not oauth.is_allowed_redirect(u) for u in uris):
        return _error("invalid_redirect_uri", "Only Claude can connect to this server.")

    client = await oauth.register_client(db, body.client_name or "Claude", uris)
    return JSONResponse(
        {
            "client_id": client.client_id,
            "client_name": client.name,
            "redirect_uris": client.redirect_uris,
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": oauth.SCOPE,
        },
        status_code=201,
        headers=NO_STORE,
    )


# ---------------------------------------------------------------------------
# Sign-in and consent
# ---------------------------------------------------------------------------

STYLE = """
body{font-family:system-ui,sans-serif;background:#f3f4f6;color:#1f2937;margin:0;padding:24px 16px}
main{max-width:400px;margin:4vh auto;background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:24px}
h1{font-size:20px;margin:0 0 12px}p,li{font-size:14px;line-height:1.5}ul{padding-left:20px}
label{display:block;font-size:14px;font-weight:500;margin-top:14px}
input{box-sizing:border-box;width:100%;padding:10px;margin-top:4px;border:1px solid #9ca3af;border-radius:8px;font-size:16px}
.row{display:flex;gap:8px;margin-top:20px}
button{flex:1;padding:11px;border-radius:8px;border:1px solid #9ca3af;background:#fff;color:#1f2937;font-size:15px;cursor:pointer}
button.main{background:#1d4ed8;border-color:#1d4ed8;color:#fff}
.error{background:#fef2f2;color:#991b1b;border-radius:8px;padding:10px;font-size:14px}.muted{color:#4b5563;font-size:13px}
"""


def _page(body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Connect to ultrAIment</title><style>{STYLE}</style></head><body><main>{body}</main></body></html>",
        status_code=status,
        headers=PAGE_HEADERS,
    )


def _consent_page(client: OAuthClient, params: dict[str, str], login_id: str = "", error: str = "", status: int = 200):
    hidden = "".join(
        f'<input type="hidden" name="{escape(k)}" value="{escape(v)}">' for k, v in params.items()
    )
    alert = f'<p class="error" role="alert">{escape(error)}</p>' if error else ""
    host = escape(urlsplit(params["redirect_uri"]).hostname or "")
    return _page(
        f"""<h1>Connect {escape(client.name)} to ultrAIment</h1>{alert}
<p>Signing in lets this app, as you:</p>
<ul><li>See subjects, books, topics, notes, quizzes and student names</li>
<li>Create and edit learning content</li><li>Assign books to students</li></ul>
<p>It can't delete anything or see your password.</p>
<form method="post" action="/oauth/authorize">{hidden}
<label>Login ID or email<input name="login_id" value="{escape(login_id)}" autocomplete="username" required></label>
<label>Password<input name="password" type="password" autocomplete="current-password" required></label>
<div class="row"><button name="decision" value="cancel" formnovalidate>Cancel</button>
<button class="main" name="decision" value="allow">Sign in and allow</button></div></form>
<p class="muted">You'll be sent back to <strong>{host}</strong>. Continue only if you started this from Claude.</p>""",
        status,
    )


def _back(redirect_uri: str, state: str, **values: str) -> RedirectResponse:
    if state:
        values["state"] = state
    joiner = "&" if urlsplit(redirect_uri).query else "?"
    return RedirectResponse(f"{redirect_uri}{joiner}{urlencode(values)}", status_code=303, headers=NO_STORE)


async def _check_request(db: AsyncSession, p: dict[str, str]) -> tuple[OAuthClient | None, Response | None]:
    """Validate an authorization request. Never redirects to an address the client did not register."""
    client = await oauth.get_client(db, p["client_id"])
    if (
        client is None
        or not oauth.is_allowed_redirect(p["redirect_uri"])
        or not oauth.redirect_matches(p["redirect_uri"], client.redirect_uris)
    ):
        return None, _page(
            "<h1>This link isn't valid</h1><p>Go back to Claude and connect ultrAIment again.</p>", 400
        )
    problem = None
    if p["response_type"] != "code":
        problem = ("unsupported_response_type", "Only response_type=code is supported.")
    elif p["code_challenge_method"] != "S256" or not re.fullmatch(r"[A-Za-z0-9_-]{43}", p["code_challenge"]):
        problem = ("invalid_request", "PKCE with S256 is required.")
    elif p["resource"] and p["resource"].rstrip("/") != settings.mcp_resource_url:
        problem = ("invalid_target", "Unknown resource.")
    elif p["scope"] and oauth.SCOPE not in p["scope"].split():
        problem = ("invalid_scope", f"The only scope is {oauth.SCOPE}.")
    if problem:
        return None, _back(p["redirect_uri"], p["state"], error=problem[0], error_description=problem[1])
    return client, None


PARAMS = (
    "client_id", "redirect_uri", "response_type", "code_challenge", "code_challenge_method", "state", "scope", "resource",
)


@router.get("/oauth/authorize")
async def authorize_page(request: Request, db: AsyncSession = Depends(get_db)):
    params = {k: request.query_params.get(k, "") for k in PARAMS}
    client, response = await _check_request(db, params)
    return response or _consent_page(client, params)


@router.post("/oauth/authorize")
async def authorize_submit(request: Request, db: AsyncSession = Depends(get_db)):
    started_at = datetime.now(timezone.utc)
    form = await request.form()
    params = {k: str(form.get(k, "")) for k in PARAMS}
    client, response = await _check_request(db, params)
    if response:
        return response
    if form.get("decision") != "allow":
        return _back(params["redirect_uri"], params["state"], error="access_denied")

    login_id = str(form.get("login_id", "")).strip()
    log = {
        "started_at": started_at, "method": "POST", "path": request.url.path,
        "ip_address": _client_ip(request), "user_agent": request.headers.get("user-agent"),
    }
    signed_in = await authenticate_user(db, login_id, str(form.get("password", "")))
    user = signed_in[1] if signed_in else None
    if user is None or user.user_type != UserType.tutor:
        log_activity_background(
            action="login_failed", actor_name=login_id[:255], status_code=401, outcome="client_error",
            error_message="Claude connector: invalid credentials or not a tutor", **log,
        )
        return _consent_page(client, params, login_id, "Check your login ID or email and password. Only tutors can connect.", 401)
    if user.must_change_password:
        return _consent_page(
            client, params, login_id, "Sign in to the tutor portal and change your password first, then try again.", 403
        )

    code = await oauth.issue_code(
        db, user_id=user.id, client_id=client.client_id,
        redirect_uri=params["redirect_uri"], code_challenge=params["code_challenge"],
    )
    log_activity_background(
        action="mcp_connect", actor_id=user.id, actor_name=user.name, actor_type=user.user_type.value,
        target_type="users", target_id=user.id, target_name=user.name,
        status_code=200, outcome="success", **log,
    )
    return _back(params["redirect_uri"], params["state"], code=code)


# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------


@router.post("/oauth/token")
async def token(
    db: AsyncSession = Depends(get_db),
    grant_type: str = Form(""),
    client_id: str = Form(""),
    code: str = Form(""),
    redirect_uri: str = Form(""),
    code_verifier: str = Form(""),
    refresh_token: str = Form(""),
    resource: str = Form(""),
):
    if resource and resource.rstrip("/") != settings.mcp_resource_url:
        return _error("invalid_target", "Unknown resource.")
    try:
        if grant_type == "authorization_code":
            pair = await oauth.exchange_code(
                db, code=code, client_id=client_id, redirect_uri=redirect_uri, code_verifier=code_verifier,
            )
        elif grant_type == "refresh_token":
            pair = await oauth.refresh(db, refresh_token=refresh_token, client_id=client_id)
        else:
            return _error("unsupported_grant_type", "Use authorization_code or refresh_token.")
    except oauth.InvalidGrant as e:
        return _error("invalid_grant", str(e))
    return JSONResponse(
        {
            "access_token": pair.access_token, "token_type": "Bearer", "expires_in": oauth.ACCESS_TTL,
            "refresh_token": pair.refresh_token, "scope": pair.scope,
        },
        headers=NO_STORE,
    )


@router.post("/oauth/revoke")
async def revoke(db: AsyncSession = Depends(get_db), token: str = Form("")):
    await oauth.revoke_token(db, token)
    return Response(status_code=200, headers=NO_STORE)
