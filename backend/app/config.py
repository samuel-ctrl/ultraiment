from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql+asyncpg://edutrack:edutrack123@postgres:5432/edutrack_db"
    JWT_SECRET: str = "change_me"
    JWT_EXPIRY_HOURS: int = 24
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:3001"
    ADMIN_BASIC_USER: str = ""
    ADMIN_BASIC_PASS: str = ""
    # Public address of this backend, e.g. https://api.example.com. Turns on the
    # Claude connector at <address>/mcp. Empty = connector off.
    MCP_PUBLIC_URL: str = ""
    # Where Claude sends tutors to review what it made.
    TUTOR_PORTAL_URL: str = "https://staff-ultraiment.pages.dev"

    @property
    def mcp_base_url(self) -> str:
        return self.MCP_PUBLIC_URL.rstrip("/")

    @property
    def mcp_resource_url(self) -> str:
        return f"{self.mcp_base_url}/mcp"

    class Config:
        env_file = ".env"


settings = Settings()
