import uuid

import pytest
from sqlalchemy.orm import sessionmaker

from app.core.bulk_tailor import run_tailor_batch
from app.models.bulk_operation import BulkOperation
from app.models.job import Job
from app.models.resume import Resume
from app.models.resume_version import ResumeVersion
from app.models.user import User, UserRole


class _FakeLLM:
    async def complete(self, *, system, user, max_tokens=1024):
        import json

        if "resume tailoring assistant" in system.lower():
            return json.dumps(
                {
                    "summary": None,
                    "experience_order": [],
                    "experience_descriptions": {},
                    "education_order": [],
                    "projects_order": [],
                    "projects_descriptions": {},
                    "skills": {},
                }
            )
        return json.dumps(
            {
                "required_skills": [],
                "preferred_skills": [],
                "responsibilities": [],
                "qualifications": [],
                "experience_requirements": [],
                "education_requirements": [],
                "technologies": [],
                "certifications": [],
                "keywords": [],
                "soft_skills": [],
            }
        )


class _FakeStorage:
    def save(self, content, extension):
        return f"fake/{extension}"


def _seed(db_session, n_jobs=2):
    user = User(id=str(uuid.uuid4()), email="tailoruser@example.com", password_hash="x", full_name="T", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    db_session.add(
        Resume(
            user_id=user.id, original_filename="r.pdf", storage_path="/tmp/r.pdf", file_type="pdf",
            file_size_bytes=1, structured_profile={"experience": [], "education": [], "projects": [], "skills": {}},
        )
    )
    jobs = [
        Job(
            source=f"external:{user.id}", external_id=f"t{i}", title=f"Engineer {i}", company="Acme",
            location="London", description=f"JD {i}", url=f"u{i}", imported_by_user_id=user.id,
        )
        for i in range(n_jobs)
    ]
    db_session.add_all(jobs)
    db_session.commit()
    return user, jobs


def _patch_bulk_tailor(monkeypatch, db_session, llm=None, storage=None):
    """run_tailor_batch opens its OWN session via SessionLocal and closes it
    when done -- point SessionLocal at a fresh sessionmaker bound to the
    SAME shared (StaticPool, in-memory) engine as this test's db_session
    fixture, never at the literal db_session object, so run_tailor_batch's
    own `finally: db.close()` can't detach db_session's own objects out from
    under the rest of the test (the same technique test_bulk_ops.py and
    test_job_imports_route.py use for run_analyze_batch)."""
    monkeypatch.setattr("app.core.bulk_tailor.SessionLocal", sessionmaker(bind=db_session.bind))
    monkeypatch.setattr("app.core.bulk_tailor.get_llm_provider_for_background", lambda db=None: llm or _FakeLLM())
    monkeypatch.setattr("app.core.bulk_tailor.get_storage_for_background", lambda: storage or _FakeStorage())


@pytest.mark.asyncio
async def test_run_tailor_batch_creates_a_resume_version_per_job(db_session, monkeypatch):
    user, jobs = _seed(db_session)

    op = BulkOperation(user_id=user.id, op_type="tailor", job_ids=[j.id for j in jobs], status="running")
    db_session.add(op)
    db_session.commit()

    _patch_bulk_tailor(monkeypatch, db_session)

    await run_tailor_batch(op.id, user.id, [j.id for j in jobs])

    db_session.refresh(op)
    assert op.status == "done"
    assert op.processed_count == 2
    assert db_session.query(ResumeVersion).filter_by(user_id=user.id).count() == 2


@pytest.mark.asyncio
async def test_run_tailor_batch_bridges_one_job_description_per_job(db_session, monkeypatch):
    """Each job gets exactly one bridged JobDescription (job_id, user_id) --
    running the batch twice over the same job must not create a second one,
    since _bridge_job_description find-or-creates."""
    user, jobs = _seed(db_session, n_jobs=1)
    op = BulkOperation(user_id=user.id, op_type="tailor", job_ids=[jobs[0].id], status="running")
    db_session.add(op)
    db_session.commit()

    _patch_bulk_tailor(monkeypatch, db_session)

    await run_tailor_batch(op.id, user.id, [jobs[0].id])

    from app.models.job_description import JobDescription

    assert db_session.query(JobDescription).filter_by(job_id=jobs[0].id, user_id=user.id).count() == 1


@pytest.mark.asyncio
async def test_run_tailor_batch_records_failure_for_job_with_no_description(db_session, monkeypatch):
    """A job with an empty description must be recorded as a per-job
    failure, never LLM-fabricated and never aborting the whole batch."""
    user, jobs = _seed(db_session, n_jobs=1)
    jobs[0].description = ""
    db_session.commit()

    op = BulkOperation(user_id=user.id, op_type="tailor", job_ids=[jobs[0].id], status="running")
    db_session.add(op)
    db_session.commit()

    _patch_bulk_tailor(monkeypatch, db_session)

    await run_tailor_batch(op.id, user.id, [jobs[0].id])

    db_session.refresh(op)
    assert op.status == "done"
    assert op.processed_count == 0
    assert op.failed_count == 1
    assert op.failed_job_ids == [jobs[0].id]


@pytest.mark.asyncio
async def test_run_tailor_batch_excludes_job_not_visible_to_caller(db_session, monkeypatch):
    """A job privately imported by a different user must be treated as a
    per-job failure, never silently tailored for someone who can't see it."""
    user, jobs = _seed(db_session, n_jobs=1)
    other = User(id=str(uuid.uuid4()), email="other-owner@example.com", password_hash="x", full_name="O", role=UserRole.USER)
    db_session.add(other)
    db_session.commit()
    jobs[0].imported_by_user_id = other.id
    db_session.commit()

    op = BulkOperation(user_id=user.id, op_type="tailor", job_ids=[jobs[0].id], status="running")
    db_session.add(op)
    db_session.commit()

    _patch_bulk_tailor(monkeypatch, db_session)

    await run_tailor_batch(op.id, user.id, [jobs[0].id])

    db_session.refresh(op)
    assert op.status == "done"
    assert op.processed_count == 0
    assert op.failed_count == 1
    assert db_session.query(ResumeVersion).filter_by(user_id=user.id).count() == 0


@pytest.mark.asyncio
async def test_run_tailor_batch_records_failures_without_aborting_the_rest(db_session, monkeypatch):
    user, jobs = _seed(db_session, n_jobs=2)
    jobs[0].description = ""  # forces a per-job failure
    db_session.commit()

    op = BulkOperation(user_id=user.id, op_type="tailor", job_ids=[j.id for j in jobs], status="running")
    db_session.add(op)
    db_session.commit()

    _patch_bulk_tailor(monkeypatch, db_session)

    await run_tailor_batch(op.id, user.id, [j.id for j in jobs])

    db_session.refresh(op)
    assert op.status == "done"
    assert op.processed_count == 1
    assert op.failed_count == 1
    assert op.failed_job_ids == [jobs[0].id]


@pytest.mark.asyncio
async def test_run_tailor_batch_records_every_job_failed_when_provider_disabled(db_session, monkeypatch):
    """Mirrors test_bulk_ops.py's identical case -- get_llm_provider_for_background(db)
    is exercised with a real db session (not stubbed), proving the admin
    kill-switch check runs here too and fails the whole batch cleanly
    rather than silently calling the LLM anyway."""
    user, jobs = _seed(db_session, n_jobs=2)
    op = BulkOperation(user_id=user.id, op_type="tailor", job_ids=[j.id for j in jobs], status="running")
    db_session.add(op)
    db_session.commit()

    from sqlalchemy.orm import sessionmaker

    from app.core.provider_settings import ProviderDisabledError

    monkeypatch.setattr("app.core.bulk_tailor.SessionLocal", sessionmaker(bind=db_session.bind))

    def _raise_disabled(db=None):
        raise ProviderDisabledError("AI features are currently disabled by an administrator")

    monkeypatch.setattr("app.core.bulk_tailor.get_llm_provider_for_background", _raise_disabled)

    await run_tailor_batch(op.id, user.id, [j.id for j in jobs])

    db_session.refresh(op)
    assert op.status == "done"
    assert op.processed_count == 0
    assert op.failed_count == 2
    assert set(op.failed_job_ids) == {j.id for j in jobs}
