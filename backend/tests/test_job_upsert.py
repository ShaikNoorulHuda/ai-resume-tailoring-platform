from app.core.job_upsert import upsert_jobs
from app.models.job import Job
from app.schemas.job import NormalizedJob


def _normalized(external_id="1", source="adzuna", title="Engineer", salary_min=None):
    return NormalizedJob(
        external_id=external_id, source=source, title=title, company="Acme",
        location="London", description="Build things.", url=f"https://example.com/{external_id}",
        salary_min=salary_min,
    )


def test_upsert_inserts_a_new_job(db_session):
    result = upsert_jobs(db_session, [_normalized()])
    assert len(result) == 1
    job = result[0]
    assert job.id is not None
    assert job.source == "adzuna"
    assert job.external_id == "1"
    assert job.title == "Engineer"
    assert job.first_seen_at is not None
    assert job.last_seen_at == job.first_seen_at
    assert db_session.query(Job).count() == 1


def test_upsert_updates_existing_job_and_bumps_last_seen_at_without_changing_first_seen_at(db_session):
    first = upsert_jobs(db_session, [_normalized(salary_min=None, title="Engineer")])[0]
    first_seen = first.first_seen_at
    last_seen_before = first.last_seen_at

    updated = upsert_jobs(db_session, [_normalized(salary_min=90000, title="Senior Engineer")])[0]

    assert db_session.query(Job).count() == 1  # no duplicate row
    assert updated.id == first.id
    assert updated.title == "Senior Engineer"
    assert updated.salary_min == 90000
    assert updated.first_seen_at == first_seen
    assert updated.last_seen_at >= last_seen_before


def test_upsert_keeps_different_external_ids_as_distinct_rows(db_session):
    upsert_jobs(db_session, [_normalized(external_id="1"), _normalized(external_id="2")])
    assert db_session.query(Job).count() == 2


def test_upsert_keeps_different_sources_with_same_external_id_as_distinct_rows(db_session):
    upsert_jobs(db_session, [
        _normalized(external_id="1", source="adzuna"),
        _normalized(external_id="1", source="indeed"),
    ])
    assert db_session.query(Job).count() == 2


def test_upsert_returns_empty_list_for_empty_input(db_session):
    assert upsert_jobs(db_session, []) == []
    assert db_session.query(Job).count() == 0
