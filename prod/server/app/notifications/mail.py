"""Notification emails, sent by the worker over SMTP.

On your Mac they go to Mailpit (it keeps them; see them at
http://localhost:8025). On the testing server they go to Amazon SES.

Each email has:
- a subject: the notification's text;
- a plain version and a simple HTML version;
- a button (link) that opens the thing in 3den;
- why you got it, and how to stop;
- a note not to reply, since the address has no inbox.
"""

import html
import smtplib
import ssl
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.core.settings import Settings, get_settings
from app.notifications.models import Notification
from app.notifications.preferences import settings_of

SETTINGS_PAGE = "/#account-notifications"

# The HTML version's look: plain, in the prototype's colors.
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif"
PAGE = f"margin:0;padding:24px;background:#f4f5f7;font-family:{FONT};color:#1f2328"
CARD = "max-width:520px;margin:0 auto;background:#ffffff;border-radius:12px;padding:24px"
BRAND = "margin:0 0 4px;font-size:13px;color:#3366cc;font-weight:600"
TEXT = "margin:0 0 20px;font-size:17px;line-height:1.4"
BUTTON = (
    "display:inline-block;background:#3366cc;color:#ffffff;text-decoration:none;"
    "padding:10px 18px;border-radius:8px;font-weight:600"
)
SMALL = "margin:0;font-size:12px;line-height:1.5;color:#656d76"


def link(notification: Notification, base: str) -> tuple[str, str]:
    """Where the email's button goes, and what it says."""
    base = base.rstrip("/")
    if notification.event_id:
        return f"{base}/#event-{notification.event_id}", "Open the event"
    if notification.task_id and notification.data.get("task_list_id"):
        # The list's Tasks module on the website (web/js/api/tasks-api.js).
        return f"{base}/#module-tasks-{notification.data['task_list_id']}", "Open the list"
    if notification.data.get("module_id"):
        # A Board or Forum's full page on the website (Cycle 13).
        place = "thread" if notification.data.get("thread_id") else "post"
        return f"{base}/#module-{notification.data['module_id']}", f"Open the {place}"
    if notification.kind == "group_invited":
        return f"{base}/#groups", "See the invitation"
    if notification.kind == "join_requested" and notification.space_id:
        return f"{base}/#settings-{notification.space_id}--members", "See who’s asking"
    if notification.space_id:
        return f"{base}/#space-{notification.space_id}", "Open the group"
    return f"{base}/", "Open 3den"


def why(notification: Notification) -> str:
    """Why this person got it."""
    group = notification.data.get("space_name")
    if notification.kind in ("event_invited", "cohost_added"):
        return "You got this because someone added you to an event on 3den."
    if notification.kind == "join_requested" and group:
        return f"You got this because you help run {group} on 3den."
    if notification.kind == "group_invited":
        return "You got this because someone in a group on 3den invited you to join it."
    if notification.kind == "join_accepted":
        return "You got this because you asked to join a group on 3den."
    if notification.kind == "task_due":
        return "You got this because you asked 3den to remind you."
    if notification.kind == "task_assigned":
        return "You got this because someone asked you to do something on 3den."
    if notification.kind == "mentioned":
        return "You got this because someone mentioned you on 3den."
    if notification.kind == "board_comment":
        return "You got this because someone commented on your post on 3den."
    if group:
        return f"You got this because you’re in {group} on 3den."
    return "You got this because of your 3den account."


def build(notification: Notification, account: Account, settings: Settings) -> EmailMessage:
    url, button = link(notification, settings.public_url)
    stop_url = settings.public_url.rstrip("/") + SETTINGS_PAGE
    reason = why(notification)
    text = notification.text

    message = EmailMessage()
    message["Subject"] = text
    message["From"] = settings.mail_from
    message["To"] = Address(display_name=account.name, addr_spec=account.email)
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = make_msgid(domain=settings.mail_from.rsplit("@", 1)[-1].strip("> "))
    # An automatic email: out-of-office replies should leave it alone.
    message["Auto-Submitted"] = "auto-generated"
    message["X-Auto-Response-Suppress"] = "All"

    message.set_content(
        f"{text}\n\n"
        f"{button}: {url}\n\n"
        f"--\n"
        f"{reason}\n"
        f"To stop these emails: Account settings → Notifications, at {stop_url}\n"
        f"Please don’t reply: this address has no inbox.\n"
    )
    e = html.escape
    message.add_alternative(
        f"""<!doctype html>
<html><body style="{PAGE}">
<div style="{CARD}">
<p style="{BRAND}">3den</p>
<p style="{TEXT}">{e(text)}</p>
<p style="margin:0 0 24px"><a href="{e(url)}" style="{BUTTON}">{e(button)}</a></p>
<p style="{SMALL}">{e(reason)}<br>
To stop these emails: <a href="{e(stop_url)}" style="color:#656d76">Account settings →
Notifications</a>.<br>
Please don’t reply: this address has no inbox.</p>
</div></body></html>
""",
        subtype="html",
    )
    return message


def send(db: Session, notification: Notification) -> str:
    """The worker's email sender: "sent", or "skipped" when email isn't set up
    or the person turned it off since. Raises if the mail server fails, so
    the worker tries again later."""
    settings = get_settings()
    if not settings.smtp_host:
        return "skipped"
    account = db.get(Account, notification.account_id)
    if account is None or not account.email:
        return "skipped"
    if settings_of(account.notification_settings).email != "on":
        return "skipped"
    message = build(notification, account, settings)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        if settings.smtp_username:
            # SES: encrypted before signing in (Mailpit on a Mac needs neither).
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)
    return "sent"


def compose(
    to_name: str,
    to_email: str,
    subject: str,
    lines: list[str],
    button: tuple[str, str] | None = None,
    footer: str = "Please don’t reply: this address has no inbox.",
) -> EmailMessage:
    """A plain email in 3den's look, for things that aren't notifications:
    password links, and the admin site's warnings and weekly summary. Each
    line is a paragraph; `button` is (url, label)."""
    settings = get_settings()
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.mail_from
    message["To"] = Address(display_name=to_name, addr_spec=to_email)
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = make_msgid(domain=settings.mail_from.rsplit("@", 1)[-1].strip("> "))
    message["Auto-Submitted"] = "auto-generated"
    message["X-Auto-Response-Suppress"] = "All"
    text = "\n\n".join(lines)
    if button:
        text += f"\n\n{button[1]}: {button[0]}"
    message.set_content(f"{text}\n\n--\n{footer}\n")
    e = html.escape
    paragraphs = "".join(f'<p style="{TEXT}">{e(line)}</p>' for line in lines)
    action = (
        f'<p style="margin:0 0 24px"><a href="{e(button[0])}" style="{BUTTON}">'
        f"{e(button[1])}</a></p>"
        if button
        else ""
    )
    message.add_alternative(
        f"""<!doctype html>
<html><body style="{PAGE}">
<div style="{CARD}">
<p style="{BRAND}">3den</p>
{paragraphs}
{action}
<p style="{SMALL}">{e(footer)}</p>
</div></body></html>
""",
        subtype="html",
    )
    return message


def deliver(message: EmailMessage) -> bool:
    """Send it now. False when email isn't set up here (no SMTP_HOST).
    Raises if the mail server fails."""
    settings = get_settings()
    if not settings.smtp_host:
        return False
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        if settings.smtp_username:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)
    return True
