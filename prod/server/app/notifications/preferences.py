"""Each person's notification settings. Stored in accounts.notification_settings;
a setting that isn't there has its default (so existing accounts get email)."""

from typing import Any, Literal

from pydantic import BaseModel

EmailChoice = Literal["on", "off"]
PushChoice = Literal["needs", "all"]
MessagesChoice = Literal["on", "off"]


class NotificationSettings(BaseModel):
    """How you hear about things.

    `email`: "on" emails things that need you as they happen; "off" sends none.
    `push`: "needs" pushes only things that need you; "all" pushes everything,
    including answers to your events.
    `messages`: "on" pushes messages to you, and @mentions in a group's chat
    (Cycle 14); "off" sends none. Messages never come by email.
    """

    email: EmailChoice = "on"
    push: PushChoice = "needs"
    messages: MessagesChoice = "on"


def settings_of(stored: dict[str, Any] | None) -> NotificationSettings:
    return NotificationSettings.model_validate(stored or {})
