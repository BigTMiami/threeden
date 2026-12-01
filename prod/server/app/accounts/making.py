"""Making an account: the checks and the new row, shared by sign-up
(app/auth/routes.py) and the server command (app/tools/make_account.py)."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.accounts import rules
from app.accounts.models import Account
from app.auth import passwords


class AccountProblem(Exception):
    """Why an account can't be made. `taken` means the username or email is in use."""

    def __init__(self, message: str, taken: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.taken = taken


def make_account(db: Session, name: str, username: str, email: str, password: str) -> Account:
    """Check the fields, then add the account (flushed, not committed)."""
    name = " ".join(name.split())
    username = rules.normalize_username(username)
    email = email.strip()
    problem = (
        rules.name_problem(name)
        or rules.username_problem(username)
        or rules.email_problem(email)
        or rules.password_problem(password)
    )
    if problem:
        raise AccountProblem(problem)
    if db.scalar(select(Account.id).where(Account.username == username)):
        raise AccountProblem(f"@{username} is taken.", taken=True)
    if db.scalar(select(Account.id).where(func.lower(Account.email) == email.lower())):
        raise AccountProblem("There’s already an account with that email.", taken=True)

    account = Account(
        name=name,
        username=username,
        email=email,
        password_hash=passwords.hash_password(password),
    )
    db.add(account)
    db.flush()
    return account
