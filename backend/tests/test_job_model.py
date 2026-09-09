import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.job import Job


def _job(source="adzuna", external_id="123", title="Engineer"):
    # first_seen_at/last_seen_at deliberately omitted — SQLAlchemy's
    # Python-side `default=` only fires when the attribute is unset, not
    # when explicitly assigned None, so leaving them out (rather than
    # passing None) is what actually exercises the column defaults.
    return Job(
        id=str(uuid.uuid4()), source=source, external_id=external_id, title=title,
        company="Acme", location="London", description="Build things.",
        requirements=[], skills=[], url="https://example.com/123",
    )


def test_create_job_with_defaults():
    job = _job()
    assert job.currency is None
    assert job.salary_min is None
    assert job.requirements == []
    assert job.skills == []


def test_unique_constraint_on_source_and_external_id(db_session):
    db_session.add(_job(source="adzuna", external_id="1"))
    db_session.commit()
    db_session.add(_job(source="adzuna", external_id="1"))
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_same_external_id_different_source_is_allowed(db_session):
    db_session.add(_job(source="adzuna", external_id="1"))
    db_session.add(_job(source="indeed", external_id="1"))
    db_session.commit()  # must not raise
    assert db_session.query(Job).count() == 2


def test_first_seen_and_last_seen_default_to_now(db_session):
    db_session.add(_job())
    db_session.commit()
    job = db_session.query(Job).one()
    assert job.first_seen_at is not None
    assert job.last_seen_at is not None


def test_new_fields_default_to_none():
    job = _job()
    assert job.experience_level is None
    assert job.duplicate_of_job_id is None
    assert job.analysis is None
    assert job.analyzed_at is None


def test_experience_level_and_analysis_can_be_set(db_session):
    job = _job()
    job.experience_level = "senior"
    job.analysis = {"required_skills": ["Python"]}
    from app.core.timeutil import utcnow

    job.analyzed_at = utcnow()
    db_session.add(job)
    db_session.commit()

    fetched = db_session.get(Job, job.id)
    assert fetched.experience_level == "senior"
    assert fetched.analysis == {"required_skills": ["Python"]}
    assert fetched.analyzed_at is not None


def test_duplicate_of_job_id_points_at_another_job(db_session):
    canonical = _job(source="adzuna", external_id="1")
    db_session.add(canonical)
    db_session.commit()

    duplicate = _job(source="indeed", external_id="1")
    duplicate.duplicate_of_job_id = canonical.id
    db_session.add(duplicate)
    db_session.commit()

    fetched = db_session.get(Job, duplicate.id)
    assert fetched.duplicate_of_job_id == canonical.id
