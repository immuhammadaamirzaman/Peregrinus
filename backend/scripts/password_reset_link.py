"""Print a password-reset link for a user, for when no admin can sign in.

Run from the ``backend`` directory:

    python -m scripts.password_reset_link admin@example.com
"""

from __future__ import annotations

import sys
from datetime import timedelta

from sqlalchemy import select

from app.config import settings
from app.database import session_scope
from app.models.user import User
from app.services.auth_service import build_reset_link


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m scripts.password_reset_link EMAIL")
    with session_scope() as db:
        user = db.scalar(select(User).where(User.email == sys.argv[1].strip().lower()))
        if user is None:
            sys.exit("No user has that email.")
        if not user.can_login:
            sys.exit(f"That account is {user.status}, so it can't sign in. Approve it first.")
        minutes = settings.password_reset_expire_minutes
        print(f"Open this link within {minutes} minutes to choose a new password:\n")
        print(build_reset_link(user, timedelta(minutes=minutes)))


if __name__ == "__main__":
    main()
