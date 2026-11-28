"""The audit log: writing an entry, and reading one back as a sentence."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.spaces import permissions
from app.spaces.models import AuditEntry, Space

ROLE_WORDS = {"owner": "the owner", "admin": "an admin", "member": "a member"}
JOINING_WORDS = {
    "open": "anyone can join",
    "request": "people ask to join",
    "invite": "members invite people",
    "admins": "only admins add people",
}
EXPIRY_WORDS = {
    "never": "never expire",
    "1d": "last a day",
    "7d": "last a week",
    "30d": "last 30 days",
}


def record(
    db: Session,
    space: Space,
    actor_id: uuid.UUID | None,
    action: str,
    *,
    target_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditEntry(
            space_id=space.id,
            space_name=space.name,
            actor_id=actor_id,
            action=action,
            target_id=target_id,
            details=details or {},
        )
    )


def _permission_label(permission_id: str) -> str:
    found = next((p for p in permissions.table()["permissions"] if p["id"] == permission_id), None)
    return found["label"] if found else permission_id


def _who_can(role: str) -> str:
    return {"owner": "only the owner", "admin": "admins and the owner"}.get(role, "every member")


def sentence(entry: AuditEntry) -> str:
    """ "Maya made Leo an admin" """
    actor = entry.actor.name if entry.actor else "Someone"
    target = entry.target.name if entry.target else "someone"
    d = entry.details
    match entry.action:
        case "role_changed":
            return f"{actor} made {target} {ROLE_WORDS.get(d.get('to', ''), d.get('to', ''))}"
        case "ownership_transferred":
            return f"{actor} handed the group to {target}"
        case "member_removed":
            return f"{actor} removed {target}"
        case "group_deleted":
            return f"{actor} deleted the group"
        case "permission_changed":
            label = _permission_label(d.get("permission", ""))
            return f"{actor} changed “{label}” to {_who_can(d.get('to', ''))}"
        case "access_changed":
            parts = []
            if "visibility" in d:
                parts.append(f"made the group {d['visibility']['to']}")
            if "joining" in d:
                parts.append(f"changed joining to “{JOINING_WORDS[d['joining']['to']]}”")
            if "invite_expiry" in d:
                parts.append(f"made new invite links {EXPIRY_WORDS[d['invite_expiry']['to']]}")
            return f"{actor} " + " and ".join(parts) if parts else f"{actor} changed the settings"
        case "invite_link_reset":
            return f"{actor} made a new invite link"
        case "invite_link_turned_off":
            return f"{actor} turned off the invite link"
        case _:
            return f"{actor}: {entry.action}"
