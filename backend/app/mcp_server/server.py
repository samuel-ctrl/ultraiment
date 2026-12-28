"""The MCP endpoint Claude connects to, at <MCP_PUBLIC_URL>/mcp."""

from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from mcp.server import MCPServer
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp, Receive, Scope, Send

from app import database  # module ref so tests can patch async_session
from app.config import settings
from app.mcp_server.tools import register_tools
from app.services import oauth

INSTRUCTIONS = """\
ultrAIment is a self-study platform. Content is organised as Subject > Book > Topic.
Each topic has a video or image link, optional notes, and an optional multiple-choice quiz.
Topic quizzes also appear in the students' Learning Zone.

- List what exists before creating, so nothing is duplicated.
- Students see a book only once it is assigned to them. Build the whole book first, then assign it.
- Videos can't be generated or uploaded. Ask the tutor for the links, and never invent one.
- Some tools answer with status "confirmation_required" and change nothing. Show the tutor the
  preview, wait for their clear yes, then call again with the confirmation_code.
- Nothing can be deleted here. Send the tutor to the tutor portal to delete, unassign or reorder.
"""


class GrantVerifier:
    async def verify_token(self, token: str) -> AccessToken | None:
        async with database.async_session() as db:
            found = await oauth.find_access(db, token)
        if found is None:
            return None
        secret, grant, user = found
        return AccessToken(
            token=token, client_id=grant.client_id, scopes=grant.scope.split(),
            expires_at=secret.expires_at, resource=settings.mcp_resource_url, subject=str(user.id),
        )


def build_server() -> MCPServer:
    server = MCPServer(
        "ultraiment",
        title="ultrAIment",
        instructions=INSTRUCTIONS,
        token_verifier=GrantVerifier(),
        auth=AuthSettings(
            issuer_url=settings.mcp_base_url,
            resource_server_url=settings.mcp_resource_url,
            required_scopes=[oauth.SCOPE],
            scopes_supported=[oauth.SCOPE],
            validate_token_resource=True,
        ),
    )
    register_tools(server)
    return server


class McpApp:
    """ASGI app whose MCP server lives as long as the backend's lifespan.

    An MCP session manager can run only once, so each start builds a new one.
    """

    def __init__(self) -> None:
        self._app: ASGIApp | None = None

    @asynccontextmanager
    async def run(self):
        if not settings.MCP_PUBLIC_URL:
            yield
            return
        server = build_server()
        app = server.streamable_http_app(
            stateless_http=True,
            json_response=True,
            transport_security=TransportSecuritySettings(
                allowed_hosts=[urlsplit(settings.mcp_base_url).netloc],
                allowed_origins=[settings.mcp_base_url, "https://claude.ai"],
            ),
        )
        async with server.session_manager.run():
            self._app = app
            try:
                yield
            finally:
                self._app = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self._app is None:
            raise RuntimeError("The MCP server is not running")
        await self._app(scope, receive, send)


mcp_app = McpApp()
