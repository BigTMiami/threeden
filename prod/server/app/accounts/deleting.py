"""Deleting an account, right away (dev_plan_3.md, Cycle 20; the admin site's
People page uses it first).

What goes with the account (the database's ON DELETE CASCADE): sign-ins,
pushes to its phones, notifications, its own task list, its photo (and the
file, through account_photos' trigger), its activity, and its place in
every group and conversation.

What stays (ON DELETE SET NULL): its messages, posts, replies, files and
events in groups. They show as from a former member.

Groups it owns: if anyone else is in one, the account can't be deleted
until it's handed over or deleted (`OwnsGroups`). A group with only this
account in it is deleted with it.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.accounts.models import Account
from app.spaces import audit
from app.spaces.models import Membership, Space


class OwnsGroups(Exception):
    """The account owns groups that other people are in."""

    def __init__(self, groups: list[Space]) -> None:
        names = ", ".join(g.name for g in groups)
        super().__init__(f"Hand over or delete these groups first: {names}.")
        self.groups = groups


def _others(account_id: uuid.UUID):
    """How many people besides this account are in the group (Space, outside)."""
    other = aliased(Membership)
    return (
        select(func.count())
        .select_from(other)
        .where(other.space_id == Space.id, other.account_id != account_id)
        .correlate(Space)
        .scalar_subquery()
    )


def groups_owned_with_others(db: Session, account_id: uuid.UUID) -> list[Space]:
    others = _others(account_id)
    return list(
        db.scalars(
            select(Space)
            .join(Membership, Membership.space_id == Space.id)
            .where(Membership.account_id == account_id, Membership.role == "owner", others > 0)
            .order_by(func.lower(Space.name))
        )
    )


def groups_only_theirs(db: Session, account_id: uuid.UUID) -> list[Space]:
    """Groups this account is the only member of."""
    others = _others(account_id)
    return list(
        db.scalars(
            select(Space)
            .join(Membership, Membership.space_id == Space.id)
            .where(Membership.account_id == account_id, others == 0)
        )
    )


def delete_account(db: Session, account: Account) -> list[str]:
    """Delete the account (not committed). Returns the names of the groups
    that went with it. Raises OwnsGroups first, changing nothing."""
    blocking = groups_owned_with_others(db, account.id)
    if blocking:
        raise OwnsGroups(blocking)
    gone = []
    for space in groups_only_theirs(db, account.id):
        audit.record(db, space, account.id, "group_deleted")
        gone.append(space.name)
        db.delete(space)
    db.delete(account)
    db.flush()
    return gone
