"""Pushes to the iPhone app, through Apple (the worker's push sender).

Our server never talks to the phone. It asks Apple's push service (APNs),
and Apple delivers. Each request carries:

    POST https://api.push.apple.com/3/device/<the phone's token>
    authorization: bearer <a pass signed with our push key (a JWT, ES256)>
    apns-topic:    com.threeden.Threeden
    {"aps": {"alert": {"body": "Maya added “Potluck” to …"}, "badge": 2, …},
     "id": "…", "event_id": "…", "space_id": "…", "kind": "event_added"}

- The pass is made fresh every 40 minutes. Apple wants it renewed at least
  every 60 minutes, and refuses one renewed more often than every 20.
- Apps run from Xcode get tokens for Apple's sandbox server; TestFlight and
  the App Store use the main one. The app says which (Device.environment).
- If the app was deleted, Apple answers 410 (or 400 BadDeviceToken), and
  that phone is forgotten.
- The push key comes from Parameter Store as one line: the .p8 file's
  middle, without its BEGIN/END lines (fetch_secrets writes one value per
  line). key_pem() puts the lines back.
"""

import json
import logging
import textwrap
import time
from datetime import UTC, datetime

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.auth.models import AuthSession
from app.chat import people as chat_people
from app.core.settings import Settings, get_settings
from app.notifications import bell
from app.notifications.models import Device, Notification
from app.notifications.preferences import settings_of

log = logging.getLogger("worker")

SERVERS = {
    "production": "https://api.push.apple.com",
    "sandbox": "https://api.sandbox.push.apple.com",
}
RENEW_PASS_AFTER = 40 * 60  # seconds
# Apple's answers that mean this phone won't take pushes any more.
GONE = {"BadDeviceToken", "DeviceTokenNotForTopic", "Unregistered"}
# Apple's answers that mean our pass is wrong or old: make a new one.
BAD_PASS = {"ExpiredProviderToken", "InvalidProviderToken"}

_pass: tuple[str, float] | None = None  # (the pass, when it was made)
_client: httpx.Client | None = None


def is_set_up(settings: Settings) -> bool:
    return bool(settings.apns_key and settings.apns_key_id and settings.apns_team_id)


def key_pem(key: str) -> str:
    """The push key as a PEM file's text, from either one line or the file."""
    if "-----BEGIN" in key:
        return key
    body = "".join(key.split())
    lines = "\n".join(textwrap.wrap(body, 64))
    return f"-----BEGIN PRIVATE KEY-----\n{lines}\n-----END PRIVATE KEY-----\n"


def provider_pass(settings: Settings) -> str:
    """The signed pass Apple asks for, reused for 40 minutes."""
    global _pass
    now = time.time()
    if _pass is None or now - _pass[1] > RENEW_PASS_AFTER:
        token = jwt.encode(
            {"iss": settings.apns_team_id, "iat": int(now)},
            key_pem(settings.apns_key),
            algorithm="ES256",
            headers={"kid": settings.apns_key_id},
        )
        _pass = (token, now)
    return _pass[0]


def forget_pass() -> None:
    global _pass
    _pass = None


def client() -> httpx.Client:
    """One HTTP/2 connection to Apple, kept open between pushes, as Apple asks."""
    global _client
    if _client is None:
        _client = httpx.Client(http2=True, timeout=20)
    return _client


def payload(notification: Notification, badge: int) -> dict:
    aps: dict = {"alert": {"body": notification.text}, "badge": badge, "sound": "default"}
    if notification.data.get("conversation_id"):
        aps["thread-id"] = notification.data["conversation_id"]  # one conversation's, together
    elif notification.space_id:
        aps["thread-id"] = str(notification.space_id)  # grouped on the lock screen
    return {
        "aps": aps,
        # For the app: what to open when it's tapped, and what to mark read.
        "id": str(notification.id),
        "kind": notification.kind,
        **({"event_id": str(notification.event_id)} if notification.event_id else {}),
        **({"task_id": str(notification.task_id)} if notification.task_id else {}),
        **(
            {"task_list_id": notification.data["task_list_id"]}
            if notification.data.get("task_list_id")
            else {}
        ),
        **({"space_id": str(notification.space_id)} if notification.space_id else {}),
        # A Board post or Forum thread (Cycle 13), or a conversation (Cycle 14).
        **{
            key: notification.data[key]
            for key in ("module_id", "post_id", "thread_id", "conversation_id")
            if notification.data.get(key)
        },
    }


def badge(db: Session, account_id) -> int:
    """The number on the app's icon: unread lines in the bell, plus unread
    messages (Cycle 14)."""
    return bell.unread_count(db, account_id) + chat_people.total_unread(db, account_id)


def phones(db: Session, account_id) -> list[Device]:
    """The person's phones whose sign-in is still live."""
    return list(
        db.scalars(
            select(Device)
            .join(AuthSession, AuthSession.id == Device.session_id)
            .where(
                AuthSession.account_id == account_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > datetime.now(UTC),
            )
        )
    )


def send(db: Session, notification: Notification) -> str:
    """The worker's push sender: "sent", or "skipped" when push isn't set up,
    the person has no phone, or they turned these pushes off since. Raises if
    Apple can't take it, so the worker tries again later."""
    settings = get_settings()
    if not is_set_up(settings):
        return "skipped"
    account = db.get(Account, notification.account_id)
    if account is None:
        return "skipped"
    wants = settings_of(account.notification_settings)
    if notification.kind == "message" and wants.messages == "off":
        return "skipped"
    if not notification.needs_you and wants.push != "all":
        return "skipped"
    devices = phones(db, notification.account_id)
    if not devices:
        return "skipped"

    body = json.dumps(payload(notification, badge(db, notification.account_id)))
    headers = {
        "apns-topic": settings.apns_topic,
        "apns-push-type": "alert",
        "apns-priority": "10",
    }
    if notification.group_key:
        # A newer push about the same thing replaces the older one.
        headers["apns-collapse-id"] = notification.group_key[:64]

    sent, problems = 0, []
    for device in devices:
        answer = client().post(
            f"{SERVERS[device.environment]}/3/device/{device.token}",
            content=body,
            headers={**headers, "authorization": f"bearer {provider_pass(settings)}"},
        )
        if answer.status_code == 200:
            sent += 1
            continue
        reason = _reason(answer)
        if answer.status_code == 410 or reason in GONE:
            log.info("phone %s is gone (%s); forgetting it", device.id, reason)
            db.delete(device)
            continue
        if reason in BAD_PASS:
            forget_pass()
        problems.append(f"{answer.status_code} {reason}")

    if problems and not sent:
        raise RuntimeError("Apple said: " + "; ".join(problems))
    if problems:
        log.warning("some phones didn't take a push: %s", "; ".join(problems))
    return "sent" if sent else "skipped"


def _reason(answer: httpx.Response) -> str:
    try:
        return str(answer.json().get("reason", ""))
    except ValueError:
        return ""
