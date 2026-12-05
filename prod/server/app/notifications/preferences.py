"""Each person's notification settings. Stored in accounts.notification_settings;
a setting that isn't there has its default (so existing accounts get email)."""

from typing import Any, Literal

from pydantic import BaseModel

EmailChoice = Literal["on", "off"]
PushChoice = Literal["needs", "all"]


class NotificationSettings(BaseModel):
    """How you hear about things.

    `email`: "on" emails things that need you as they happen; "off" sends none.
    `push`: "needs" pushes only things that need you; "all" pushes everything,
    including answers to your events.
    """

    email: EmailChoice = "on"
    push: PushChoice = "needs"


def settings_of(stored: dict[str, Any] | None) -> NotificationSettings:
    return NotificationSettings.model_validate(stored or {})
