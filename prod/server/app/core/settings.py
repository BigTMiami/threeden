"""Settings, read from the environment (prod/.env locally)."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    test_database_url: str | None = None
    app_env: str = "development"
    session_secret: str

    # Sessions (docs/architecture.md §8.1)
    session_days: int = 90
    # Origins allowed to make changes besides the site's own (comma-separated).
    extra_allowed_origins: str = ""
    # Multiplies every rate limit (app/core/ratelimit.py). compose.yaml sets 10
    # for local development; the testing server keeps 1.
    rate_limit_scale: float = 1.0
    # Who may make an account (docs/dev_plan_infrastructure.md, Phase C):
    # "open" (anyone; local work and CI) or "invite" (only with a group's
    # live invite link; the testing server).
    signup_mode: Literal["open", "invite"] = "open"

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    @property
    def cookie_secure(self) -> bool:
        # Plain http in development (localhost, and the iPhone over Wi-Fi).
        return not self.is_development

    @property
    def session_cookie_name(self) -> str:
        """Over HTTPS, the __Host- prefix: browsers then insist it's Secure, for
        this host only, on every path. Plain http in development has a name of
        its own: cookies ignore ports, and a browser won't let an http page
        replace a Secure cookie of the same name, so one left by
        https://localhost:8443 (make prod-local) would quietly sign the dev
        stack's page out after every sign-in."""
        return "__Host-threeden_session" if self.cookie_secure else "threeden_dev_session"

    @property
    def allowed_origins(self) -> set[str]:
        return {o.strip().rstrip("/") for o in self.extra_allowed_origins.split(",") if o.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]  (values come from the environment)
