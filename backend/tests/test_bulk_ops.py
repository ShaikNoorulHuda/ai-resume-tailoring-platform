import uuid

import pytest
from sqlalchemy.orm import sessionmaker

from app.core.bulk_ops import run_analyze_batch
from app.core.provider_settings import ProviderDisabledError
from app.models.bulk_operation import BulkOperation
from app.models.import_batch import ImportBatch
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
    batch = ImportBatch(
        user_id=user.id, original_filename="jobs.xlsx", column_mapping={}, total_rows=n_jobs, valid_rows=n_jobs,
        duplicate_rows=0, missing_description_rows=0, invalid_rows=0, status="analyzing",
    )
    db_session.add(batch)
    db_session.commit()
    return user, jobs, batch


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
    user, jobs, batch = _seed(db_session)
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
    monkeypatch.setattr("app.core.bulk_runner.SessionLocal", sessionmaker(bind=db_session.bind))
    monkeypatch.setattr("app.core.bulk_runner.get_llm_provider_for_background", lambda db=None: _FakeLLM())

    await run_analyze_batch(op.id, user.id, [j.id for j in jobs], batch.id)

    db_session.refresh(op)
    assert op.status == "done"
    assert op.processed_count == 3
    assert op.failed_count == 0
    for job in jobs:
        db_session.refresh(job)
        assert job.analysis is not None
    db_session.refresh(batch)
    assert batch.status == "done"  # was stuck at "analyzing" forever before this fix


@pytest.mark.asyncio
async def test_run_analyze_batch_skips_already_analyzed_jobs(db_session, monkeypatch):
    user, jobs, batch = _seed(db_session, n_jobs=1)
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

    monkeypatch.setattr("app.core.bulk_runner.SessionLocal", sessionmaker(bind=db_session.bind))
    monkeypatch.setattr("app.core.bulk_runner.get_llm_provider_for_background", lambda db=None: _CountingLLM())

    await run_analyze_batch(op.id, user.id, [jobs[0].id], batch.id)
    db_session.refresh(op)
    assert op.processed_count == 1
    assert calls == []


@pytest.mark.asyncio
async def test_run_analyze_batch_records_failures_without_aborting(db_session, monkeypatch):
    user, jobs, batch = _seed(db_session, n_jobs=2)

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

    monkeypatch.setattr("app.core.bulk_runner.SessionLocal", sessionmaker(bind=db_session.bind))
    monkeypatch.setattr("app.core.bulk_runner.get_llm_provider_for_background", lambda db=None: _FlakyLLM())

    await run_analyze_batch(op.id, user.id, [j.id for j in jobs], batch.id)
    db_session.refresh(op)
    assert op.status == "done"
    assert op.processed_count == 1
    assert op.failed_count == 1
    assert len(op.failed_job_ids) == 1


@pytest.mark.asyncio
async def test_run_analyze_batch_records_every_job_failed_when_provider_disabled(db_session, monkeypatch):
    """get_llm_provider_for_background(db) is only exercised with a real db
    session here (not stubbed like every other test above) -- proves the
    admin kill-switch check actually runs, and that a disabled provider
    fails the whole batch cleanly (never calls the LLM, never leaves the
    BulkOperation/ImportBatch stuck "running"/"analyzing" forever)."""
    user, jobs, batch = _seed(db_session, n_jobs=2)
    op = BulkOperation(user_id=user.id, op_type="analyze", job_ids=[j.id for j in jobs], status="running")
    db_session.add(op)
    db_session.commit()

    monkeypatch.setattr("app.core.bulk_runner.SessionLocal", sessionmaker(bind=db_session.bind))

    def _raise_disabled(db=None):
        raise ProviderDisabledError("AI features are currently disabled by an administrator")

    monkeypatch.setattr("app.core.bulk_runner.get_llm_provider_for_background", _raise_disabled)

    await run_analyze_batch(op.id, user.id, [j.id for j in jobs], batch.id)

    db_session.refresh(op)
    assert op.status == "done"
    assert op.processed_count == 0
    assert op.failed_count == 2
    assert set(op.failed_job_ids) == {j.id for j in jobs}
    db_session.refresh(batch)
    assert batch.status == "done"
    for job in jobs:
        db_session.refresh(job)
        assert job.analysis is None  # LLM was never called


@pytest.mark.asyncio
async def test_run_bulk_batch_reports_progress_while_the_batch_runs(db_session, monkeypatch):
    # A 100-job tailor run takes over an hour; the UI polls processed/failed
    # counts and must see them move, not sit at 0 until the very end.
    from app.core.bulk_runner import run_bulk_batch

    user, jobs, batch = _seed(db_session)
    ids = [j.id for j in jobs]
    op = BulkOperation(user_id=user.id, op_type="tailor", job_ids=ids, status="running")
    db_session.add(op)
    db_session.commit()
    make_session = sessionmaker(bind=db_session.bind)
    monkeypatch.setattr("app.core.bulk_runner.SessionLocal", make_session)
    monkeypatch.setattr("app.core.bulk_runner.get_llm_provider_for_background", lambda db=None: _FakeLLM())

    seen: list[tuple[int, int]] = []

    def make_process_one(llm):
        async def process_one(job_db, job_id):
            check = make_session()
            row = check.get(BulkOperation, op.id)
            seen.append((row.processed_count, row.failed_count))
            check.close()
            if job_id == ids[1]:
                raise RuntimeError("model timed out")
        return process_one

    await run_bulk_batch(op.id, ids, max_concurrency=1, make_process_one=make_process_one, log_prefix="test")

    assert seen == [(0, 0), (1, 0), (1, 1)]
    db_session.refresh(op)
    assert (op.status, op.processed_count, op.failed_count, op.failed_job_ids) == ("done", 2, 1, [ids[1]])
