"""Make an account from the server's terminal, whatever SIGNUP_MODE says.

When sign-up is invite-only, the first account can't come from an invite
link, since there are no groups yet. So it's made here:

    make make-account                                  (the dev stack)
    ./ssh.sh testing make-account                      (the testing server, Phase D)
    python -m app.tools.make_account                   (inside the API container)

It asks for each field, and for the password twice without showing it, so
the password never appears on a command line or in a log.
"""

import getpass
import sys
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.accounts.making import AccountProblem, make_account
from app.core.db import SessionLocal


def run(
    db: Session,
    ask: Callable[[str], str] = input,
    ask_secret: Callable[[str], str] = getpass.getpass,
    say: Callable[[str], None] = print,
) -> bool:
    """Ask, then make the account. True if it was made."""
    say("A new 3den account. (Ctrl-C to stop.)")
    name = ask("Name: ")
    username = ask("Username: ")
    email = ask("Email: ")
    password = ask_secret("Password: ")
    if ask_secret("Password again: ") != password:
        say("The two passwords don’t match. Nothing was made.")
        return False
    try:
        account = make_account(db, name, username, email, password)
    except AccountProblem as problem:
        say(f"{problem.message} Nothing was made.")
        return False
    db.commit()
    say(f"Made @{account.username}. Sign in on the site or in the app.")
    return True


def main() -> None:
    try:
        with SessionLocal() as db:
            made = run(db)
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Nothing was made.")
        made = False
    sys.exit(0 if made else 1)


if __name__ == "__main__":
    main()
