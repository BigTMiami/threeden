"""Make someone a site admin, or stop them being one, from the server's
terminal (docs/dev_plan_admin.md, "Who can get in"). The admin site itself
can't, so a stolen admin sign-in can't make more admins.

    make make-admin u=tony                       (the dev stack)
    ./ssh.sh testing make-admin tony             (the testing server)
    python -m app.tools.make_admin tony          (inside the API container)
    python -m app.tools.make_admin --remove tony
    python -m app.tools.make_admin --list
"""

import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts import rules
from app.accounts.models import Account
from app.admin.models import AdminLogEntry
from app.core.db import SessionLocal


def run(db: Session, args: list[str], say=print) -> bool:
    if args == ["--list"]:
        admins = db.scalars(select(Account).where(Account.is_site_admin.is_(True))).all()
        if not admins:
            say("No site admins yet.")
        for a in admins:
            say(f"@{a.username}  {a.name}  {a.email}")
        return True
    remove = "--remove" in args
    names = [a for a in args if a != "--remove"]
    if len(names) != 1:
        say(__doc__ or "")
        return False
    username = rules.normalize_username(names[0])
    account = db.scalar(select(Account).where(Account.username == username))
    if account is None:
        say(f"There’s no @{username}.")
        return False
    if account.is_site_admin != (not remove):
        account.is_site_admin = not remove
        db.add(
            AdminLogEntry(
                admin_id=None,
                admin_name="The server’s terminal",
                action="admin_removed" if remove else "admin_made",
                target_kind="person",
                target_id=account.id,
                target_label=account.name,
            )
        )
        db.commit()
    if remove:
        say(f"@{account.username} is no longer a site admin.")
    else:
        say(f"@{account.username} is a site admin. They sign in on the admin site.")
    return True


def main() -> None:
    with SessionLocal() as db:
        ok = run(db, sys.argv[1:])
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
