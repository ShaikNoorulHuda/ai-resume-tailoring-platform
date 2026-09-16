"""Promote an already-registered user to ADMIN.

There is no HTTP path to create the first admin account -- every
role-changing route (PATCH /api/admin/users/{id}) requires an existing
admin (require_role(UserRole.ADMIN)), and a user can never change their
own role (see app/api/admin.py). That's intentional: it closes off
self-service privilege escalation. It also means the very first admin on
a fresh deployment has no way in through the app itself.

This script is the deliberate, server-side-only escape hatch for that one
case. It is NOT an HTTP endpoint, is never imported by the running app,
and must only ever be run by someone with direct access to the deployed
backend (shell/SSH/exec into the container, etc.) -- not exposed to the
network in any way.

Usage (run from the backend/ directory, same environment as the app):
    python scripts/promote_admin.py user@example.com

Procedure for a fresh production deployment:
    1. Register a normal account through the running app's UI (POST
       /api/auth/register) -- this is the account that will become admin.
    2. Run this script with that account's email.
    3. Log out and back in (or just wait for the next token refresh) so
       the new role is reflected in a freshly-issued access token.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import SessionLocal
from app.models.user import User, UserRole


def promote(email: str) -> None:
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).one_or_none()
        if user is None:
            print(f"No user found with email {email!r} -- register the account first, then re-run this script.")
            raise SystemExit(1)
        if user.role == UserRole.ADMIN:
            print(f"{email} is already an admin -- nothing to do.")
            return
        user.role = UserRole.ADMIN
        db.commit()
        print(f"{email} promoted to ADMIN.")
    finally:
        db.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python scripts/promote_admin.py <email>")
        raise SystemExit(1)
    promote(sys.argv[1])
