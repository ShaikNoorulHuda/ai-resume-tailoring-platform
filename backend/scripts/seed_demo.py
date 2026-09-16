"""Idempotent demo-account seed for a local DEMO MODE run.

Creates two accounts by calling the REAL running app's own
POST /api/auth/register (never hand-writes User rows directly) so every
side effect a real registration has (refresh token, audit log, whatever
else register() does) happens exactly the same way here -- the one thing
this script does that register() can't do (making the second account an
admin) reuses scripts/promote_admin.py's own promote() function, the same
deliberate server-side-only escape hatch documented there.

Demo JOBS need NO seeding at all: DemoJobProvider
(app/core/demo_providers.py) generates its 30+ job dataset dynamically at
search time, not from the database -- there is nothing to persist.

Safe to run repeatedly: a 409 (account already exists) from /register is
treated as "already seeded", not an error, and this script never touches
an existing account's password or role beyond the one documented
promotion. It never touches any account other than the two demo ones it
creates -- real user data is never read or modified.

Requires the backend to already be running (this hits its real HTTP API,
the same one a browser would) -- run this AFTER starting uvicorn, or let
START_DEMO.bat sequence it for you.

Usage (from backend/, same environment as the app):
    python scripts/seed_demo.py [--backend http://127.0.0.1:8000]

These are LOCAL DEMO credentials only, not real secrets -- fine to print,
fine to commit, meaningless against any real deployment (which should
never run with these emails registered in the first place)."""

import argparse
import json
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DEMO_USER_EMAIL = "demo@example.com"
DEMO_USER_PASSWORD = "demo-password-123"  # noqa: S105 -- local demo credential, not a real secret
DEMO_USER_NAME = "Demo Candidate"

DEMO_ADMIN_EMAIL = "demo-admin@example.com"
DEMO_ADMIN_PASSWORD = "demo-admin-password-123"  # noqa: S105 -- local demo credential, not a real secret
DEMO_ADMIN_NAME = "Demo Admin"


def _register(backend_url: str, email: str, password: str, full_name: str) -> str:
    body = json.dumps({"email": email, "password": password, "full_name": full_name}).encode()
    req = Request(
        f"{backend_url}/api/auth/register", data=body, method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(req, timeout=10) as resp:
            resp.read()
            return "created"
    except HTTPError as exc:
        if exc.code == 409:
            return "already exists"
        raise
    except URLError as exc:
        print(f"Could not reach the backend at {backend_url} -- is it running? ({exc.reason})")
        raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", default="http://127.0.0.1:8000", help="Running backend base URL")
    args = parser.parse_args()

    user_result = _register(args.backend, DEMO_USER_EMAIL, DEMO_USER_PASSWORD, DEMO_USER_NAME)
    print(f"Demo user ({DEMO_USER_EMAIL}): {user_result}")

    admin_result = _register(args.backend, DEMO_ADMIN_EMAIL, DEMO_ADMIN_PASSWORD, DEMO_ADMIN_NAME)
    print(f"Demo admin ({DEMO_ADMIN_EMAIL}): {admin_result}")

    from scripts.promote_admin import promote

    promote(DEMO_ADMIN_EMAIL)

    print()
    print("Demo credentials (local only, not real secrets):")
    print(f"  User:  {DEMO_USER_EMAIL} / {DEMO_USER_PASSWORD}")
    print(f"  Admin: {DEMO_ADMIN_EMAIL} / {DEMO_ADMIN_PASSWORD}")


if __name__ == "__main__":
    main()
