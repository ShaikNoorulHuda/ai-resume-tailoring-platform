import threading
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.api.admin as admin_module
from app.api.admin import router as admin_router
from app.core.security import create_access_token, hash_password
from app.core.storage import StorageProvider, get_storage
from app.database import Base, get_db
from app.models.audit import AuditLog
from app.models.job import Job
from app.models.job_description import JobDescription
from app.models.job_state import JobState
from app.models.resume import Resume
from app.models.resume_version import ResumeVersion
from app.models.token import PasswordResetToken, RefreshToken
from app.models.usage_event import UsageEvent
from app.models.user import User, UserRole


class FakeStorage(StorageProvider):
    """In-memory StorageProvider double -- records delete() calls without
    touching the filesystem, so tests can assert cleanup happened without
    depending on settings.UPLOAD_DIR."""

    def __init__(self):
        self.deleted: list[str] = []

    def save(self, content: bytes, extension: str) -> str:
        raise NotImplementedError

    def read(self, storage_path: str) -> bytes:
        raise NotImplementedError

    def delete(self, storage_path: str) -> None:
        self.deleted.append(storage_path)


@pytest.fixture()
def client_and_users(db_session):
    regular = User(id=str(uuid.uuid4()), email="user@example.com", password_hash=hash_password("x"), full_name="U", role=UserRole.USER)
    admin = User(id=str(uuid.uuid4()), email="admin@example.com", password_hash=hash_password("x"), full_name="Adm", role=UserRole.ADMIN)
    inactive = User(
        id=str(uuid.uuid4()), email="inactive@example.com", password_hash=hash_password("x"), full_name="Inactive",
        role=UserRole.USER, is_active=False,
    )
    db_session.add_all([regular, admin, inactive])
    db_session.commit()

    app = FastAPI()
    app.include_router(admin_router, prefix="/api/admin")
    app.dependency_overrides[get_db] = lambda: db_session
    client = TestClient(app)
    return client, regular, admin, inactive


def test_regular_user_forbidden(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(regular.id))
    resp = client.get("/api/admin/users")
    assert resp.status_code == 403


def test_unauthenticated_rejected(client_and_users):
    client, regular, admin, inactive = client_and_users
    resp = client.get("/api/admin/users")
    assert resp.status_code in (401, 403)


def test_admin_can_list_users(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/users")
    assert resp.status_code == 200
    emails = {u["email"] for u in resp.json()["data"]}
    assert emails == {"user@example.com", "admin@example.com", "inactive@example.com"}


def test_admin_can_search_users_by_email(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/users", params={"q": "user@"})
    assert resp.status_code == 200
    emails = {u["email"] for u in resp.json()["data"]}
    # "user@" is not a substring of "admin@example.com" or
    # "inactive@example.com" -- only the regular user's email matches.
    assert emails == {"user@example.com"}


def test_admin_can_filter_users_by_role(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/users", params={"role": "ADMIN"})
    assert resp.status_code == 200
    emails = {u["email"] for u in resp.json()["data"]}
    assert emails == {"admin@example.com"}


def test_admin_can_filter_users_by_active_status(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/users", params={"is_active": "false"})
    assert resp.status_code == 200
    emails = {u["email"] for u in resp.json()["data"]}
    assert emails == {"inactive@example.com"}


def test_admin_can_combine_search_and_filters(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.get("/api/admin/users", params={"q": "example.com", "role": "USER", "is_active": "true"})
    assert resp.status_code == 200
    emails = {u["email"] for u in resp.json()["data"]}
    assert emails == {"user@example.com"}


CSRF_HEADERS = {"X-Requested-With": "career-intel-frontend"}


def test_patch_requires_csrf(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{regular.id}", json={"is_active": False})
    assert resp.status_code == 403


def test_patch_disables_a_user_and_revokes_tokens(client_and_users, db_session):
    client, regular, admin, inactive = client_and_users
    db_session.add(RefreshToken(user_id=regular.id, token_hash="h", expires_at=regular.created_at))
    db_session.commit()

    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{regular.id}", json={"is_active": False}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["is_active"] is False

    db_session.refresh(regular)
    assert regular.is_active is False
    token = db_session.query(RefreshToken).filter_by(user_id=regular.id).one()
    assert token.revoked_at is not None

    audit = db_session.query(AuditLog).filter_by(action="admin_user_update", target_id=regular.id).one()
    assert audit.user_id == admin.id
    assert audit.meta == {"is_active": {"from": True, "to": False}}


def test_patch_enables_a_user(client_and_users, db_session):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{inactive.id}", json={"is_active": True}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    db_session.refresh(inactive)
    assert inactive.is_active is True


def test_patch_changes_role(client_and_users, db_session):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{regular.id}", json={"role": "ADMIN"}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["role"] == "ADMIN"
    db_session.refresh(regular)
    assert regular.role == UserRole.ADMIN


def test_patch_both_fields_in_one_call(client_and_users, db_session):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(
        f"/api/admin/users/{regular.id}", json={"role": "ADMIN", "is_active": False}, headers=CSRF_HEADERS
    )
    assert resp.status_code == 200
    audit = db_session.query(AuditLog).filter_by(action="admin_user_update", target_id=regular.id).one()
    assert audit.meta == {
        "role": {"from": "USER", "to": "ADMIN"},
        "is_active": {"from": True, "to": False},
    }


def test_patch_no_op_returns_200_without_audit_row(client_and_users, db_session):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{regular.id}", json={"is_active": True}, headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert db_session.query(AuditLog).filter_by(action="admin_user_update").count() == 0


def test_patch_rejects_empty_body(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{regular.id}", json={}, headers=CSRF_HEADERS)
    assert resp.status_code == 422


def test_patch_404s_for_unknown_user(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{uuid.uuid4()}", json={"is_active": False}, headers=CSRF_HEADERS)
    assert resp.status_code == 404


def test_patch_forbids_changing_own_role(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{admin.id}", json={"role": "USER"}, headers=CSRF_HEADERS)
    assert resp.status_code == 403


def test_patch_forbids_the_sole_admin_disabling_themselves(client_and_users):
    """The only reachable case for the last-active-admin 409: self-targeting
    via is_active (role has its own unconditional self-block instead, and
    targeting any *other* user always leaves the acting admin as the
    remaining active admin -- see this task's Interfaces note)."""
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{admin.id}", json={"is_active": False}, headers=CSRF_HEADERS)
    assert resp.status_code == 409


def test_patch_allows_demoting_and_disabling_other_admins_when_acting_admin_remains(client_and_users, db_session):
    """Confirms the last-admin guard does NOT over-block: acting as `admin`,
    both demoting and then disabling a *different* admin succeed at every
    step, because `admin` itself is always still there as the one active
    admin left -- the 409 in the test above is specifically about
    self-targeting, not about admin headcount in general."""
    client, regular, admin, inactive = client_and_users
    second_admin = User(
        id=str(uuid.uuid4()), email="admin2@example.com", password_hash=hash_password("x"), full_name="Adm2",
        role=UserRole.ADMIN,
    )
    db_session.add(second_admin)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.patch(f"/api/admin/users/{second_admin.id}", json={"role": "USER"}, headers=CSRF_HEADERS)
    assert resp.status_code == 200

    resp = client.patch(f"/api/admin/users/{second_admin.id}", json={"is_active": False}, headers=CSRF_HEADERS)
    assert resp.status_code == 200


def test_delete_requires_csrf(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.delete(f"/api/admin/users/{regular.id}")
    assert resp.status_code == 403


def test_delete_removes_user_and_all_dependent_rows(client_and_users, db_session):
    client, regular, admin, inactive = client_and_users

    job = Job(
        source="adzuna", external_id="1", title="Engineer", company="Acme", location="London",
        description="desc", requirements=[], skills=[], url="https://example.com/1",
    )
    db_session.add(job)
    jd = JobDescription(user_id=regular.id, title="JD", source="pasted", raw_text="text")
    db_session.add(jd)
    db_session.commit()

    db_session.add(RefreshToken(user_id=regular.id, token_hash="h", expires_at=regular.created_at))
    db_session.add(PasswordResetToken(user_id=regular.id, token_hash="h2", expires_at=regular.created_at))
    db_session.add(AuditLog(user_id=regular.id, action="login", target_type="user", target_id=regular.id))
    db_session.add(UsageEvent(user_id=regular.id, event_type="job_search", success=True))
    db_session.add(JobState(user_id=regular.id, job_id=job.id, state="saved"))
    db_session.add(
        ResumeVersion(
            user_id=regular.id, job_description_id=jd.id, version_number=1,
            structured_profile={}, ats_score={}, match_result={}, pdf_storage_path="/tmp/r.pdf",
        )
    )
    db_session.commit()

    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.delete(f"/api/admin/users/{regular.id}", headers=CSRF_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["data"]["deleted"] is True

    assert db_session.get(User, regular.id) is None
    assert db_session.query(RefreshToken).filter_by(user_id=regular.id).count() == 0
    assert db_session.query(PasswordResetToken).filter_by(user_id=regular.id).count() == 0
    assert db_session.query(UsageEvent).filter_by(user_id=regular.id).count() == 0
    assert db_session.query(JobState).filter_by(user_id=regular.id).count() == 0
    assert db_session.query(ResumeVersion).filter_by(user_id=regular.id).count() == 0
    # regular's own JobDescription cascades via the existing User.job_descriptions
    # relationship (cascade="all, delete-orphan"), not via this route's manual
    # bulk-deletes -- confirms that existing cascade still fires alongside them.
    assert db_session.get(JobDescription, jd.id) is None
    # The regular user's own login AuditLog row is gone too, but the new
    # admin_user_delete row (authored by the acting admin) must survive --
    # its target_id names the now-deleted user, which is fine since
    # AuditLog.target_id isn't a foreign key.
    delete_audit = db_session.query(AuditLog).filter_by(action="admin_user_delete", target_id=regular.id).one()
    assert delete_audit.user_id == admin.id
    assert delete_audit.meta == {"email": "user@example.com", "role": "USER"}


def test_delete_404s_for_unknown_user(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.delete(f"/api/admin/users/{uuid.uuid4()}", headers=CSRF_HEADERS)
    assert resp.status_code == 404


def test_delete_forbids_self_delete(client_and_users):
    client, regular, admin, inactive = client_and_users
    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.delete(f"/api/admin/users/{admin.id}", headers=CSRF_HEADERS)
    assert resp.status_code == 403


def test_delete_removes_the_users_stored_resume_pdfs(client_and_users, db_session):
    """delete_user bulk-deletes ResumeVersion rows for the target user, but
    each row's pdf_storage_path points at a real file under
    settings.UPLOAD_DIR (written by the same storage.save() call
    job_descriptions.py's tailor route uses) -- deleting only the DB rows
    orphans those files forever. This asserts the route calls
    storage.delete() for each one, the same call DELETE
    /resume-versions/{id} already makes on the self-service path.

    Also covers the user's originally-uploaded Resume (a separate model
    from ResumeVersion, cascade-deleted from the DB via the User.resume
    ORM relationship) -- that row's storage_path must be cleaned up the
    same way, mirroring DELETE /resume's self-service equivalent
    (app/api/resume.py), or its file is orphaned forever too."""
    client, regular, admin, inactive = client_and_users
    fake_storage = FakeStorage()
    client.app.dependency_overrides[get_storage] = lambda: fake_storage

    jd = JobDescription(user_id=regular.id, title="JD", source="pasted", raw_text="text")
    db_session.add(jd)
    db_session.commit()
    v1 = ResumeVersion(
        user_id=regular.id, job_description_id=jd.id, version_number=1,
        structured_profile={}, ats_score={}, match_result={}, pdf_storage_path="a.pdf",
    )
    v2 = ResumeVersion(
        user_id=regular.id, job_description_id=jd.id, version_number=2,
        structured_profile={}, ats_score={}, match_result={}, pdf_storage_path="b.pdf",
    )
    resume = Resume(
        user_id=regular.id, original_filename="cv.pdf", storage_path="uploaded.pdf",
        file_type="pdf", file_size_bytes=123,
    )
    db_session.add_all([v1, v2, resume])
    db_session.commit()

    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.delete(f"/api/admin/users/{regular.id}", headers=CSRF_HEADERS)
    assert resp.status_code == 200

    assert sorted(fake_storage.deleted) == ["a.pdf", "b.pdf", "uploaded.pdf"]


def test_delete_allows_removing_another_admin_when_acting_admin_remains(client_and_users, db_session):
    """The last-active-admin 409 guard on DELETE can never actually fire in
    practice: require_role(ADMIN) guarantees the acting user is themselves
    active+ADMIN, so deleting a *different* admin always leaves at least
    the acting admin behind, and deleting *yourself* is already blocked
    unconditionally by the separate self-delete check above -- there's no
    remaining path that reaches the guard. It stays in the route as cheap
    defense-in-depth (see the comment at its call site in delete_user), but
    the only thing worth asserting here is that it doesn't over-block this
    ordinary case.
    """
    client, regular, admin, inactive = client_and_users
    second_admin = User(
        id=str(uuid.uuid4()), email="admin2@example.com", password_hash=hash_password("x"), full_name="Adm2",
        role=UserRole.ADMIN,
    )
    db_session.add(second_admin)
    db_session.commit()

    client.cookies.set("access_token", create_access_token(admin.id))
    resp = client.delete(f"/api/admin/users/{second_admin.id}", headers=CSRF_HEADERS)
    assert resp.status_code == 200


def test_concurrent_delete_of_two_different_admins_cannot_zero_out_admins():
    """Same TOCTOU shape as the PATCH race above, but for DELETE: admin A
    deletes admin B while admin B simultaneously deletes admin A. Reuses
    the same _other_active_admins_locked guard delete_user now calls
    after flushing its own deletes."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = f"{tmpdir}/race_delete.db"
        engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(engine)
        SessionFactory = sessionmaker(bind=engine)

        admin_a_id, admin_b_id = str(uuid.uuid4()), str(uuid.uuid4())
        setup = SessionFactory()
        setup.add_all(
            [
                User(
                    id=admin_a_id, email="a2@example.com", password_hash=hash_password("x"), full_name="A",
                    role=UserRole.ADMIN,
                ),
                User(
                    id=admin_b_id, email="b2@example.com", password_hash=hash_password("x"), full_name="B",
                    role=UserRole.ADMIN,
                ),
            ]
        )
        setup.commit()
        setup.close()

        session1, session2 = SessionFactory(), SessionFactory()

        def make_client(session, actor_id):
            app = FastAPI()
            app.include_router(admin_router, prefix="/api/admin")
            app.dependency_overrides[get_db] = lambda: session
            app.dependency_overrides[get_storage] = lambda: FakeStorage()
            client = TestClient(app)
            client.cookies.set("access_token", create_access_token(actor_id))
            return client

        client1 = make_client(session1, admin_a_id)
        client2 = make_client(session2, admin_b_id)

        barrier = threading.Barrier(2, timeout=5)
        real_check = admin_module._is_last_active_admin

        def synced_check(db, user):
            result = real_check(db, user)
            barrier.wait()
            return result

        results: dict[str, object] = {}

        def run(client, target_id, key):
            try:
                results[key] = client.delete(f"/api/admin/users/{target_id}", headers=CSRF_HEADERS)
            except Exception as exc:
                results[key] = exc

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(admin_module, "_is_last_active_admin", synced_check)
            t1 = threading.Thread(target=run, args=(client1, admin_b_id, "r1"))
            t2 = threading.Thread(target=run, args=(client2, admin_a_id, "r2"))
            t1.start()
            t2.start()
            t1.join(timeout=15)
            t2.join(timeout=15)

        session1.close()
        session2.close()

        verify = SessionFactory()
        active_admin_count = verify.query(User).filter_by(role=UserRole.ADMIN, is_active=True).count()
        verify.close()
        engine.dispose()
        assert active_admin_count >= 1, (
            f"race deleted every admin -- responses were {results!r}"
        )
        # active_admin_count alone can't distinguish the fix working from
        # both requests never reaching the guarded code at all (e.g. both
        # 403'ing before the barrier) -- assert the actual outcome: one
        # request's delete succeeded and the other was correctly rejected
        # as the last-admin race guard firing.
        status_codes = sorted(r.status_code for r in results.values())
        assert status_codes == [200, 409], (
            f"expected one delete to succeed (200) and the other to be "
            f"rejected by the race guard (409) -- got {status_codes}, responses were {results!r}"
        )


def test_concurrent_disable_of_two_different_admins_cannot_zero_out_admins():
    """TOCTOU race: two admins, A and B. Request 1 (acting as A) disables
    B; request 2 (acting as B) disables A, at the same time. Each
    request's *target* is a different row, so _is_last_active_admin's
    plain "count other active admins" read returns a non-zero, "safe to
    proceed" answer for *both* requests if both reads happen before
    either write commits -- even though letting both writes through
    leaves zero active admins.

    Uses two independent Sessions on a shared file-backed SQLite database
    (not the in-memory StaticPool the rest of this file uses, which pins
    every request in a test to one shared connection/transaction and
    can't model two genuinely concurrent, independently-committing
    transactions) so real SQLite locking is exercised. A threading.Barrier
    inside a monkeypatched _is_last_active_admin forces both requests to
    complete their read before either is allowed to proceed to its write,
    deterministically reproducing the interleaving instead of hoping for
    it under real thread scheduling.
    """
    import tempfile

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = f"{tmpdir}/race.db"
        engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(engine)
        SessionFactory = sessionmaker(bind=engine)

        # Capture plain string ids before commit/close -- User.id is a
        # client-side (Python) default, already populated on construction,
        # but touching the ORM *object's* attributes after its session
        # closes would hit SQLAlchemy's post-commit expiry and raise
        # DetachedInstanceError trying to refresh from a closed session.
        admin_a_id, admin_b_id = str(uuid.uuid4()), str(uuid.uuid4())

        setup = SessionFactory()
        setup.add_all(
            [
                User(
                    id=admin_a_id, email="a@example.com", password_hash=hash_password("x"), full_name="A",
                    role=UserRole.ADMIN,
                ),
                User(
                    id=admin_b_id, email="b@example.com", password_hash=hash_password("x"), full_name="B",
                    role=UserRole.ADMIN,
                ),
            ]
        )
        setup.commit()
        setup.close()

        session1, session2 = SessionFactory(), SessionFactory()

        def make_client(session, actor_id):
            app = FastAPI()
            app.include_router(admin_router, prefix="/api/admin")
            app.dependency_overrides[get_db] = lambda: session
            client = TestClient(app)
            client.cookies.set("access_token", create_access_token(actor_id))
            return client

        client1 = make_client(session1, admin_a_id)
        client2 = make_client(session2, admin_b_id)

        barrier = threading.Barrier(2, timeout=5)
        real_check = admin_module._is_last_active_admin

        def synced_check(db, user):
            result = real_check(db, user)
            barrier.wait()  # force both requests past their read before either writes
            return result

        results: dict[str, object] = {}

        def run(client, target_id, key):
            try:
                results[key] = client.patch(
                    f"/api/admin/users/{target_id}", json={"is_active": False}, headers=CSRF_HEADERS
                )
            except Exception as exc:  # a blocked-then-timed-out sqlite write surfaces here
                results[key] = exc

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(admin_module, "_is_last_active_admin", synced_check)
            t1 = threading.Thread(target=run, args=(client1, admin_b_id, "r1"))
            t2 = threading.Thread(target=run, args=(client2, admin_a_id, "r2"))
            t1.start()
            t2.start()
            t1.join(timeout=15)
            t2.join(timeout=15)

        session1.close()
        session2.close()

        verify = SessionFactory()
        active_admin_count = verify.query(User).filter_by(role=UserRole.ADMIN, is_active=True).count()
        verify.close()
        engine.dispose()  # release pooled connections so Windows can delete the temp db file
        assert active_admin_count >= 1, (
            f"race left zero active admins -- responses were {results!r}"
        )
        # active_admin_count alone can't distinguish the fix working from
        # both requests never reaching the guarded code at all (e.g. both
        # 403'ing before the barrier) -- assert the actual outcome: one
        # request's disable succeeded and the other was correctly rejected
        # as the last-admin race guard firing.
        status_codes = sorted(r.status_code for r in results.values())
        assert status_codes == [200, 409], (
            f"expected one disable to succeed (200) and the other to be "
            f"rejected by the race guard (409) -- got {status_codes}, responses were {results!r}"
        )
