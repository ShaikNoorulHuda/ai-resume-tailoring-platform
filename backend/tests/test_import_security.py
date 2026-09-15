"""XSS is a frontend-rendering concern (React's default text-node escaping)
covered in the frontend task (Task 15) with a component test asserting no
dangerouslySetInnerHTML path exists for imported text -- there is nothing
for the backend to assert there, since the API returns plain JSON strings
either way. This file covers what IS a backend concern: untrusted
spreadsheet content must never become a live formula, here or on export."""
import uuid
from io import BytesIO

from openpyxl import Workbook, load_workbook

from app.core.import_column_detection import detect_columns
from app.core.job_export import build_export_workbook
from app.core.job_import_service import confirm_import
from app.models.job import Job
from app.models.user import User, UserRole

INJECTION_PAYLOAD = "=cmd|'/c calc'!A1"


def test_formula_injection_payload_survives_import_as_literal_text(db_session):
    user = User(id=str(uuid.uuid4()), email="secimport@example.com", password_hash="x", full_name="S", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    wb = Workbook()
    ws = wb.active
    ws.append(["Company", "Job Role", "Full Job Description"])
    ws.append([INJECTION_PAYLOAD, "AI Engineer", "Some JD text."])
    buf = BytesIO()
    wb.save(buf)
    mapping = detect_columns(["Company", "Job Role", "Full Job Description"])

    batch = confirm_import(db_session, user.id, "jobs.xlsx", buf.getvalue(), mapping)
    job = db_session.query(Job).filter(Job.import_batch_id == batch.id).one()

    # Stored as a plain string -- never evaluated, never stripped/rejected
    # (that would silently lose data), just held as inert text.
    assert job.company == INJECTION_PAYLOAD
    assert isinstance(job.company, str)


def test_formula_injection_payload_stays_literal_text_on_re_export(db_session):
    user = User(id=str(uuid.uuid4()), email="secexport@example.com", password_hash="x", full_name="S", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()

    wb = Workbook()
    ws = wb.active
    ws.append(["Company", "Job Role", "Full Job Description"])
    ws.append([INJECTION_PAYLOAD, "AI Engineer", "Some JD text."])
    buf = BytesIO()
    wb.save(buf)
    mapping = detect_columns(["Company", "Job Role", "Full Job Description"])
    batch = confirm_import(db_session, user.id, "jobs.xlsx", buf.getvalue(), mapping)
    job = db_session.query(Job).filter(Job.import_batch_id == batch.id).one()

    content = build_export_workbook([job], {job.id: None}, None)
    exported_wb = load_workbook(BytesIO(content))
    ws = exported_wb["Matched Jobs"]
    headers = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    company_col = headers.index("Company") + 1
    cell = ws.cell(row=2, column=company_col)

    assert cell.value == INJECTION_PAYLOAD  # present, unmutated
    assert cell.data_type == "s"  # forced to literal-text type, per _force_text_data_type
