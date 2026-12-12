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
    # Listen for live changes (app/live/hub.py). The tests turn it off.
    live_listen: bool = True
    # Who may make an account (docs/dev_plan_infrastructure.md, Phase C):
    # "open" (anyone; local work and CI) or "invite" (only with a group's
    # live invite link; the testing server).
    signup_mode: Literal["open", "invite"] = "open"

    # Notifications (docs/dev_plan_notifications.md). With no SMTP host or no
    # Apple key, the worker marks those jobs "skipped" instead of sending.
    # The site's address, for links in emails.
    public_url: str = "http://localhost:8080"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    mail_from: str = "3den <notifications@threeden.com>"
    # Apple's push key (a .p8 file's text), its Key ID, and the team's ID.
    apns_key: str = ""
    apns_key_id: str = ""
    apns_team_id: str = ""
    apns_topic: str = "com.threeden.Threeden"  # the app's bundle ID

    # Files (docs/dev_plan_files.md). With no bucket, Files says it isn't set
    # up here (make prod-local). On the Mac, compose.yaml points these at
    # SeaweedFS; on the testing server, at the S3 bucket (files_setup.sh).
    files_bucket: str = ""
    # Where this environment's files go in the bucket ("testing/").
    files_prefix: str = ""
    # The stand-in's address inside Docker; empty for Amazon S3 itself.
    files_endpoint: str = ""
    # "same-origin": sign links for the address the request came to, which
    # Caddy passes on to the stand-in. Empty: S3's own address.
    files_public_url: str = ""
    files_access_key_id: str = ""
    files_secret_access_key: str = ""
    aws_region: str = "us-east-1"

    # The admin site (docs/dev_plan_admin.md).
    # Its address, for links in the warning and weekly emails.
    admin_url: str = "http://localhost:8090"
    # The switch at the top of the admin site: "Testing=https://…,Production=https://…".
    admin_sites: str = ""
    # Charts' days and the weekly email (Mondays at 8:00) use this time zone.
    admin_time_zone: str = "America/New_York"
    # How long an admin sign-in lasts.
    admin_session_hours: int = 8
    # A read-only AWS key for the Infrastructure page (admin_setup.sh). With
    # none, the page shows what the server knows by itself, and says AWS
    # isn't connected.
    admin_aws_access_key_id: str = ""
    admin_aws_secret_access_key: str = ""
    # What it looks at in AWS.
    backup_bucket: str = ""
    admin_instance_name: str = ""  # the EC2 instance's Name tag, "3den testing"
    budget_usd: float = 30.0
    # The certificate's address (empty: no HTTPS here, as on a Mac). Caddy
    # is asked as "web:443", by this name.
    site_address: str = ""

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
    def admin_cookie_name(self) -> str:
        """The admin site's own sign-in cookie: separate from the 3den
        site's, so signing in to one never signs you in to the other."""
        return "__Host-threeden_admin" if self.cookie_secure else "threeden_dev_admin"

    @property
    def allowed_origins(self) -> set[str]:
        return {o.strip().rstrip("/") for o in self.extra_allowed_origins.split(",") if o.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]  (values come from the environment)
