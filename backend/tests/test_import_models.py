import uuid

from app.models.import_batch import ImportBatch
from app.models.job import Job
from app.models.job_description import JobDescription
from app.models.job_state import JobState
from app.models.bulk_operation import BulkOperation
from app.models.user import User, UserRole


def _user(db_session, email="importer@example.com"):
    user = User(id=str(uuid.uuid4()), email=email, password_hash="x", full_name="Importer", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    return user


def test_job_defaults_to_native_provider_and_no_owner(db_session):
    job = Job(
        source="adzuna", external_id="1", title="Engineer", company="Acme",
        location="London", description="Build things.", url="https://example.com/1",
    )
    db_session.add(job)
    db_session.commit()
    db_session.refresh(job)
    assert job.source_type == "native_provider"
    assert job.imported_by_user_id is None
    assert job.import_batch_id is None
    assert job.original_source_label is None
    assert job.import_raw is None


def test_job_can_be_imported_privately(db_session):
    user = _user(db_session)
    batch = ImportBatch(
        id=str(uuid.uuid4()), user_id=user.id, original_filename="jobs.xlsx",
        column_mapping={"Company": "company"}, total_rows=1, valid_rows=1,
        duplicate_rows=0, missing_description_rows=0, invalid_rows=0, status="pending",
    )
    db_session.add(batch)
    db_session.commit()

    job = Job(
        source=f"external:{user.id}", external_id="row-1", title="AI Engineer", company="Company A",
        location="London", description="Full JD text.", url="https://example.com/apply",
        source_type="external_excel", imported_by_user_id=user.id, import_batch_id=batch.id,
        original_source_label="Claude", import_raw={"original_title": "AI Engineer"},
    )
    db_session.add(job)
    db_session.commit()
    db_session.refresh(job)
    assert job.source_type == "external_excel"
    assert job.imported_by_user_id == user.id
    assert job.import_batch_id == batch.id
    assert job.original_source_label == "Claude"
    assert job.import_raw == {"original_title": "AI Engineer"}


def test_job_state_supports_application_tracking(db_session):
    user = _user(db_session)
    job = Job(
        source="adzuna", external_id="2", title="Engineer", company="Acme",
        location="London", description="Build things.", url="https://example.com/2",
    )
    db_session.add(job)
    db_session.commit()

    state = JobState(id=str(uuid.uuid4()), user_id=user.id, job_id=job.id, state="saved")
    db_session.add(state)
    db_session.commit()
    db_session.refresh(state)
    assert state.application_status is None
    assert state.applied_at is None

    state.application_status = "applied"
    db_session.commit()
    db_session.refresh(state)
    assert state.application_status == "applied"


def test_job_description_can_reference_originating_job(db_session):
    user = _user(db_session, "jd@example.com")
    job = Job(
        source="adzuna", external_id="3", title="Engineer", company="Acme",
        location="London", description="Build things.", url="https://example.com/3",
    )
    db_session.add(job)
    db_session.commit()

    jd = JobDescription(
        id=str(uuid.uuid4()), user_id=user.id, title="Engineer at Acme",
        source="pasted", raw_text="Build things.", job_id=job.id,
    )
    db_session.add(jd)
    db_session.commit()
    db_session.refresh(jd)
    assert jd.job_id == job.id


def test_bulk_operation_tracks_progress(db_session):
    user = _user(db_session, "bulk@example.com")
    op = BulkOperation(
        id=str(uuid.uuid4()), user_id=user.id, op_type="analyze", job_ids=["a", "b"],
        status="running", processed_count=0, failed_count=0, failed_job_ids=[],
    )
    db_session.add(op)
    db_session.commit()
    db_session.refresh(op)
    assert op.op_type == "analyze"
    assert op.job_ids == ["a", "b"]
    assert op.status == "running"
