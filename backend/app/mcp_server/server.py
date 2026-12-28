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

# Claude Code cuts instructions and tool descriptions off at 2,000 characters.
INSTRUCTIONS = """\
ultrAIment is a self-study platform for school students. Content is Subject > Book > Topic. Each topic has a
video or image link, optional notes, and an optional multiple-choice quiz.

Before creating:
- List what exists, so nothing is duplicated.
- Tutors are often brief or make mistakes. If the class, the topics or the links are missing, or something
  contradicts (wrong fact or answer, topic not fitting the class, link that isn't the topic's video), ask about
  all of it in one short message with a suggested answer for each. Choose the rest yourself and say what you chose.
- Never invent a link. Run check_videos on the tutor's links. If one video covers several topics, ask for the
  start and end time of each part.

Quizzes:
- Students learn from pictures. Draw visuals for every quiz without being asked: read visual_guide, then give each
  question an explanation_visual, and a question_visual when there is something to picture.
- Emojis and text pictures are not visuals. Write questions, options and notes without decorative emojis.
- Solve each question again before saving it.

Finishing:
- Check with get_book that nothing is missing, then give the tutor the review_url to check answers and drawings.
- Students see a book only once it is assigned. Build it fully, and assign it only when the tutor asks.
- "confirmation_required" means nothing changed. Show the preview, wait for a clear yes, then call again with the code.
- Deleting, unassigning and reordering are possible only in the tutor portal.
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
