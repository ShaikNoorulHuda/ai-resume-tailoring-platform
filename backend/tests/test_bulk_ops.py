import uuid

import pytest
from sqlalchemy.orm import sessionmaker

from app.core.bulk_ops import run_analyze_batch
from app.models.bulk_operation import BulkOperation
from app.models.job import Job
from app.models.user import User, UserRole


def _seed(db_session, n_jobs=3):
    user = User(id=str(uuid.uuid4()), email="bulkop@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add(user)
    jobs = []
    for i in range(n_jobs):
        job = Job(
            source=f"external:{user.id}", external_id=f"j{i}", title=f"Engineer {i}", company="Acme",
            location="London", description=f"Build system {i}.", url=f"https://example.com/{i}",
            imported_by_user_id=user.id,
        )
        db_session.add(job)
        jobs.append(job)
    db_session.commit()
    return user, jobs


class _FakeLLM:
    async def complete(self, *, system, user, max_tokens=1024):
        import json
        return json.dumps({
            "required_skills": ["Python"], "preferred_skills": [], "responsibilities": [],
            "qualifications": [], "experience_requirements": [], "education_requirements": [],
            "technologies": ["Python"], "certifications": [], "keywords": [], "soft_skills": [],
        })


@pytest.mark.asyncio
async def test_run_analyze_batch_analyzes_every_job_and_updates_progress(db_session, monkeypatch):
    user, jobs = _seed(db_session)
    op = BulkOperation(user_id=user.id, op_type="analyze", job_ids=[j.id for j in jobs], status="running")
    db_session.add(op)
    db_session.commit()

    # run_analyze_batch opens its OWN session via SessionLocal and closes it
    # when done -- point SessionLocal at a fresh sessionmaker bound to the
    # SAME shared (StaticPool, in-memory) engine as this test's db_session
    # fixture, rather than handing it the literal db_session object. That
    # way run_analyze_batch gets a genuinely separate Session it can safely
    # .close() without detaching db_session's own objects (e.g. the
    # `op`/`job` refresh() calls below), while both sessions still see each
    # other's committed rows through the shared connection.
    monkeypatch.setattr("app.core.bulk_ops.SessionLocal", sessionmaker(bind=db_session.bind))
    monkeypatch.setattr("app.core.bulk_ops.get_llm_provider_for_background", lambda: _FakeLLM())

    await run_analyze_batch(op.id, user.id, [j.id for j in jobs])

    db_session.refresh(op)
    assert op.status == "done"
    assert op.processed_count == 3
    assert op.failed_count == 0
    for job in jobs:
        db_session.refresh(job)
        assert job.analysis is not None


@pytest.mark.asyncio
async def test_run_analyze_batch_skips_already_analyzed_jobs(db_session, monkeypatch):
    user, jobs = _seed(db_session, n_jobs=1)
    jobs[0].analysis = {"required_skills": []}
    db_session.commit()
    op = BulkOperation(user_id=user.id, op_type="analyze", job_ids=[jobs[0].id], status="running")
    db_session.add(op)
    db_session.commit()

    calls = []

    class _CountingLLM:
        async def complete(self, **kwargs):
            calls.append(1)
            raise AssertionError("should never be called for an already-analyzed job")

    monkeypatch.setattr("app.core.bulk_ops.SessionLocal", sessionmaker(bind=db_session.bind))
    monkeypatch.setattr("app.core.bulk_ops.get_llm_provider_for_background", lambda: _CountingLLM())

    await run_analyze_batch(op.id, user.id, [jobs[0].id])
    db_session.refresh(op)
    assert op.processed_count == 1
    assert calls == []


@pytest.mark.asyncio
async def test_run_analyze_batch_records_failures_without_aborting(db_session, monkeypatch):
    user, jobs = _seed(db_session, n_jobs=2)

    class _FlakyLLM:
        def __init__(self):
            self.calls = 0

        async def complete(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("LLM timeout")
            return await _FakeLLM().complete(**kwargs)

    op = BulkOperation(user_id=user.id, op_type="analyze", job_ids=[j.id for j in jobs], status="running")
    db_session.add(op)
    db_session.commit()

    monkeypatch.setattr("app.core.bulk_ops.SessionLocal", sessionmaker(bind=db_session.bind))
    monkeypatch.setattr("app.core.bulk_ops.get_llm_provider_for_background", lambda: _FlakyLLM())

    await run_analyze_batch(op.id, user.id, [j.id for j in jobs])
    db_session.refresh(op)
    assert op.status == "done"
    assert op.processed_count == 1
    assert op.failed_count == 1
    assert len(op.failed_job_ids) == 1
