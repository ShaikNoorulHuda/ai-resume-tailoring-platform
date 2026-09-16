import uuid
from io import BytesIO

from openpyxl import Workbook

from app.core.job_import_service import confirm_import, preview_import
from app.models.job import Job
from app.models.import_batch import ImportBatch
from app.models.user import User, UserRole


def _xlsx(rows: list[list[str]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _user(db_session):
    user = User(id=str(uuid.uuid4()), email="importer2@example.com", password_hash="x", full_name="I", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    return user


SAMPLE = _xlsx([
    ["Company", "Job Role", "Location", "Full Job Description", "Apply URL", "Source"],
    ["Company A", "AI Engineer", "London", "Build AI systems.", "https://example.com/a", "Claude"],
    ["Company B", "ML Engineer", "Edinburgh", "Build ML systems.", "https://example.com/b", "Company Website"],
])


def test_preview_detects_mapping_and_counts_without_persisting(db_session):
    result = preview_import("jobs.xlsx", SAMPLE)
    assert result["mapping"]["company"] == "Company"
    assert result["mapping"]["title"] == "Job Role"
    assert result["total_rows"] == 2
    assert result["valid_rows"] == 2
    assert result["missing_description_rows"] == 0
    assert len(result["preview_rows"]) == 2
    assert db_session.query(Job).count() == 0  # nothing persisted by preview


def test_preview_headers_include_a_column_the_auto_detector_never_matches(db_session):
    """ColumnMappingForm's manual-mapping fallback needs every real header,
    not just the ones detect_columns() already matched to a field --
    otherwise a header like this one can never be manually mapped at all."""
    content = _xlsx([
        ["Company", "Job Role", "Full Job Description", "Some Unmatched Column"],
        ["Company A", "AI Engineer", "Build things.", "xyz"],
    ])
    result = preview_import("jobs.xlsx", content)
    assert result["headers"] == ["Company", "Job Role", "Full Job Description", "Some Unmatched Column"]
    # Confirms this header really is unmatched by any field -- it's only
    # reachable through `headers`, not through any value in `mapping`.
    assert "Some Unmatched Column" not in result["mapping"].values()


def test_confirm_persists_jobs_privately_scoped_to_the_user(db_session):
    user = _user(db_session)
    mapping = preview_import("jobs.xlsx", SAMPLE)["mapping"]
    batch = confirm_import(db_session, user.id, "jobs.xlsx", SAMPLE, mapping)

    assert batch.total_rows == 2
    assert batch.valid_rows == 2
    assert batch.invalid_rows == 0

    jobs = db_session.query(Job).filter(Job.import_batch_id == batch.id).all()
    assert len(jobs) == 2
    assert all(job.imported_by_user_id == user.id for job in jobs)
    assert all(job.source_type == "external_excel" for job in jobs)
    titles = {job.title for job in jobs}
    assert titles == {"AI Engineer", "ML Engineer"}


def test_confirm_marks_batch_status_done_on_success(db_session):
    user = _user(db_session)
    mapping = preview_import("jobs.xlsx", SAMPLE)["mapping"]
    batch = confirm_import(db_session, user.id, "jobs.xlsx", SAMPLE, mapping)
    assert batch.status == "done"

    persisted = db_session.query(ImportBatch).filter(ImportBatch.id == batch.id).one()
    assert persisted.status == "done"


def test_confirm_flags_missing_description_without_fabricating_one(db_session):
    user = _user(db_session)
    content = _xlsx([
        ["Company", "Job Role", "Full Job Description"],
        ["Company A", "AI Engineer", ""],
    ])
    mapping = preview_import("jobs.xlsx", content)["mapping"]
    batch = confirm_import(db_session, user.id, "jobs.xlsx", content, mapping)
    assert batch.missing_description_rows == 1
    job = db_session.query(Job).filter(Job.import_batch_id == batch.id).one()
    assert job.description == ""


def test_confirm_counts_missing_description_only_for_the_row_actually_kept(db_session):
    """A same-file duplicate (same title/company/location, no URL to
    distinguish it) with no description must count toward
    missing_description_rows once -- for the row that's actually kept --
    not once per raw row, since the duplicate is `continue`d away and
    never imported."""
    user = _user(db_session)
    content = _xlsx([
        ["Company", "Job Role", "Full Job Description"],
        ["Company A", "AI Engineer", ""],
        ["Company A", "AI Engineer", ""],
    ])
    mapping = preview_import("jobs.xlsx", content)["mapping"]
    batch = confirm_import(db_session, user.id, "jobs.xlsx", content, mapping)
    assert batch.duplicate_rows == 1
    assert batch.missing_description_rows == 1
    assert db_session.query(Job).filter(Job.import_batch_id == batch.id).count() == 1


def test_confirm_rejects_rows_missing_title(db_session):
    user = _user(db_session)
    content = _xlsx([
        ["Company", "Job Role", "Full Job Description"],
        ["Company A", "", "Some JD"],
    ])
    mapping = preview_import("jobs.xlsx", content)["mapping"]
    batch = confirm_import(db_session, user.id, "jobs.xlsx", content, mapping)
    assert batch.invalid_rows == 1
    assert batch.valid_rows == 0
    assert db_session.query(Job).filter(Job.import_batch_id == batch.id).count() == 0


def test_confirm_dedupes_reimport_of_the_same_file_by_url(db_session):
    user = _user(db_session)
    mapping = preview_import("jobs.xlsx", SAMPLE)["mapping"]
    confirm_import(db_session, user.id, "jobs.xlsx", SAMPLE, mapping)
    batch2 = confirm_import(db_session, user.id, "jobs.xlsx", SAMPLE, mapping)
    assert batch2.duplicate_rows == 0  # same external_id -> update in place, not a "duplicate" count
    assert db_session.query(Job).filter(Job.imported_by_user_id == user.id).count() == 2  # still just 2 rows total


def test_two_users_importing_the_same_row_stay_isolated(db_session):
    a = _user(db_session)
    b = User(id=str(uuid.uuid4()), email="b2@example.com", password_hash="x", full_name="B", role=UserRole.USER)
    db_session.add(b)
    db_session.commit()

    mapping = preview_import("jobs.xlsx", SAMPLE)["mapping"]
    confirm_import(db_session, a.id, "jobs.xlsx", SAMPLE, mapping)
    confirm_import(db_session, b.id, "jobs.xlsx", SAMPLE, mapping)

    assert db_session.query(Job).filter(Job.imported_by_user_id == a.id).count() == 2
    assert db_session.query(Job).filter(Job.imported_by_user_id == b.id).count() == 2
    assert db_session.query(Job).count() == 4  # never merged into 2 shared rows
