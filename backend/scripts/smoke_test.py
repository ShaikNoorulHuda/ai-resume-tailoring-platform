"""Production smoke test -- runnable after any deployment, safe to run
against a real production instance repeatedly (every check is read-only
and creates no data: it proves routes are live and correctly gated, it
never registers a real account or uploads a real file).

Answers exactly the questions a post-deploy check needs:
  - Is the frontend alive?
  - Is the backend alive?
  - Is the database reachable?
  - Does auth reject garbage credentials (proves the route is live)?
  - Are resume / job-search / job-description / admin routes mounted and
    auth-gated (a 401, not a 404 -- a 404 here means the deploy is broken,
    not that the check "passed")?

Usage:
    python scripts/smoke_test.py --backend https://api.example.com --frontend https://app.example.com

Exit code 0 if every check passes, 1 otherwise. Prints one PASS/FAIL line
per check plus a final summary -- safe to wire into a deploy pipeline's
post-deploy gate.
"""

import argparse
import sys
from dataclasses import dataclass
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str


def _request(method: str, url: str, body: bytes | None = None) -> tuple[int, bytes]:
    req = Request(url, data=body, method=method)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urlopen(req, timeout=10) as resp:
            return resp.status, resp.read()
    except HTTPError as exc:
        return exc.code, exc.read()
    except URLError as exc:
        return -1, str(exc.reason).encode()


def check_frontend_alive(frontend_url: str) -> CheckResult:
    status, _ = _request("GET", frontend_url)
    return CheckResult("Frontend alive (GET /)", status == 200, f"status={status}")


def check_backend_alive(backend_url: str) -> CheckResult:
    status, body = _request("GET", f"{backend_url}/health")
    ok = status == 200 and b'"status":"ok"' in body.replace(b" ", b"")
    return CheckResult("Backend alive (GET /health)", ok, f"status={status} body={body[:200]!r}")


def check_database_reachable(backend_url: str) -> CheckResult:
    status, body = _request("GET", f"{backend_url}/health/ready")
    ok = status == 200 and b'"database":"reachable"' in body.replace(b" ", b"")
    return CheckResult("Database reachable (GET /health/ready)", ok, f"status={status} body={body[:200]!r}")


def check_auth_rejects_garbage(backend_url: str) -> CheckResult:
    # Never registers/logs in with a real account -- garbage credentials
    # against a live route must 401, proving the route is mounted and
    # actually validates instead of, say, 500ing or accepting anything.
    status, _ = _request(
        "POST",
        f"{backend_url}/api/auth/login",
        b'{"email":"smoke-test-nonexistent@example.com","password":"definitely-wrong"}',
    )
    return CheckResult("Auth rejects invalid credentials (POST /api/auth/login)", status == 401, f"status={status}")


def check_route_mounted_and_gated(backend_url: str, path: str, label: str) -> CheckResult:
    # A 401 proves the router is mounted and auth-gated; a 404 means the
    # route genuinely doesn't exist -- a broken deploy, not a passing check.
    status, _ = _request("GET", f"{backend_url}{path}")
    return CheckResult(f"{label} route mounted (GET {path})", status == 401, f"status={status}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", required=True, help="Backend base URL, e.g. https://api.example.com")
    parser.add_argument("--frontend", required=True, help="Frontend base URL, e.g. https://app.example.com")
    args = parser.parse_args()

    backend = args.backend.rstrip("/")
    frontend = args.frontend.rstrip("/")

    checks = [
        check_frontend_alive(frontend),
        check_backend_alive(backend),
        check_database_reachable(backend),
        check_auth_rejects_garbage(backend),
        check_route_mounted_and_gated(backend, "/api/resume", "Resume"),
        check_route_mounted_and_gated(backend, "/api/jobs/search", "Job search"),
        check_route_mounted_and_gated(backend, "/api/job-descriptions", "Job descriptions (JD/ATS/matching/tailoring)"),
        check_route_mounted_and_gated(backend, "/api/resume-versions", "Resume versions (PDF export)"),
        check_route_mounted_and_gated(backend, "/api/jobs/import", "External job import"),
        check_route_mounted_and_gated(backend, "/api/admin/users", "Admin"),
    ]

    for check in checks:
        status_word = "PASS" if check.passed else "FAIL"
        print(f"[{status_word}] {check.name} -- {check.detail}")

    failed = [c for c in checks if not c.passed]
    print()
    if failed:
        print(f"{len(failed)}/{len(checks)} checks FAILED.")
        return 1
    print(f"All {len(checks)} checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
