# Phase 2 Spec 1: Resume Upload, Parsing & Editor — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a user upload a master resume (PDF/DOCX/TXT), have it heuristically parsed into a structured profile with explicit/inferred/missing provenance tags, and review/correct it in an editor — per `docs/superpowers/specs/2026-08-31-phase2-resume-upload-parsing-design.md`.

**Architecture:** FastAPI backend adds a `resumes` table, a `StorageProvider`/`LocalStorage` abstraction, a deterministic text-extraction + heuristic-structuring pipeline (no LLM), and 5 REST endpoints. Next.js frontend adds an upload page and a provenance-aware editor, following every established Phase 1 pattern (cookie-forwarded proxy routes, CSRF on mutations, ownership via `current_user`, `{data, error}` envelope).

**Tech Stack:** Same as Phase 1, plus `pypdf` (PDF text extraction), `python-docx` (DOCX text extraction + read/write), `python-multipart` (FastAPI file uploads), `fpdf2` (test-only, generates PDF fixtures).

## Global Constraints

- One resume per user — a new upload replaces the previous one (row + stored file).
- `structured_profile` shape (all 9 top-level keys always present, values default to their empty form): `personal_information: {name, email, phone}`, `summary: str | null`, `education: list[dict]`, `experience: list[dict]`, `projects: list[str]`, `skills: {programming, data, cloud, ai_ml, databases, tools}` (all six keys always present, each a list), `certifications: list[str]`, `languages: list[str]`, `achievements: list[str]`.
- `field_provenance`: one of `"explicit" | "inferred" | "missing"` per top-level key of `structured_profile`. Set to `null` (not per-field) once the user saves an edit via `PUT` — the profile is user-confirmed at that point.
- File validation: magic-byte/structure sniffing only — never trust the client's claimed MIME type or filename extension. 5 MB size cap. PDF/DOCX/TXT only.
- Storage: files live under `backend/uploads/` (gitignored), never a static-served mount. The only read path is the ownership-checked `GET /api/resume/download`.
- CSRF (`X-Requested-With: career-intel-frontend`) required on upload/PUT/DELETE, matching every existing mutating endpoint.
- Ownership: every route derives the resume from `current_user.id` (via the `current_user.resume` relationship) — never a client-supplied id.
- Response envelope: `{"data": ..., "error": ...}`; error paths `raise HTTPException(...)`, never a hand-rolled envelope, matching the established pattern (Phase 1's Task 5 review loop settled this exact question).
- Postgres-portable schema: `JSON` not `JSONB`, no native `ARRAY`, `String(n)` with explicit lengths, UUIDs as `String(36)`.
- `GET /api/resume` returns `{"data": null, "error": null}` (HTTP 200) when no resume exists — an empty state, not an error — matching the `/api/profile` precedent.

---

## Task List Overview

1. Dependencies + `StorageProvider`/`LocalStorage` + `Resume` model + migration
2. Text extraction (`extract_text.py`) — PDF/DOCX/TXT
3. Heuristic structurer, part 1 — section detection + personal info + summary + skills
4. Heuristic structurer, part 2 — experience + education + simple-list sections + combiner
5. File validation (magic-byte sniff + size cap) + Pydantic schemas
6. `POST /api/resume/upload`
7. `GET /api/resume` + `PUT /api/resume`
8. `DELETE /api/resume` + `GET /api/resume/download`
9. Wire resume router into `main.py`
10. Frontend: resume types + upload proxy route + client-side validation
11. Frontend: `ResumeUpload` component
12. Frontend: `ResumeEditor` component
13. Frontend: resume page + enable Sidebar "My Resume" + wire Dashboard resume status

---

### Task 1: Dependencies + StorageProvider/LocalStorage + Resume model + migration

**Files:**
- Modify: `backend/requirements.txt`
- Modify: `backend/app/config.py`
- Create: `backend/app/core/storage.py`
- Create: `backend/app/models/resume.py`
- Modify: `backend/app/models/user.py`
- Modify: `backend/app/models/__init__.py`
- Create: `backend/migrations/versions/0002_resumes.py` (via autogenerate)
- Test: `backend/tests/test_storage.py`
- Test: `backend/tests/test_resume_model.py`

**Interfaces:**
- Consumes: `app.database.Base` (Phase 1 Task 1), `app.core.timeutil.utcnow` (Phase 1 Task 1), `app.config.settings` (Phase 1 Task 1), `app.models.user.User` (Phase 1 Task 2).
- Produces:
  - `app.core.storage.StorageProvider` — abstract base, methods `save(content: bytes, filename: str) -> str`, `read(storage_path: str) -> bytes`, `delete(storage_path: str) -> None`.
  - `app.core.storage.LocalStorage` — concrete implementation.
  - `app.core.storage.storage` — module-level `LocalStorage` instance, constructed from `settings.UPLOAD_DIR`.
  - `app.core.storage.get_storage() -> StorageProvider` — FastAPI dependency wrapping `storage`; every route in Tasks 6-8 takes `storage: StorageProvider = Depends(get_storage)` rather than importing `storage` directly, so tests can override it.
  - `app.models.resume.Resume` — columns `id, user_id, original_filename, storage_path, file_type, file_size_bytes, raw_text, structured_profile, field_provenance, uploaded_at, updated_at`.
  - `User.resume` — new one-to-one relationship, mirroring the existing `User.profile` relationship exactly.

- [ ] **Step 1: Add new dependencies**

Append to `backend/requirements.txt`:

```text
pypdf==5.1.0
python-docx==1.1.2
python-multipart==0.0.12
fpdf2==2.8.1
```

Run (from `backend/`): `pip install -r requirements.txt`
If any pin fails to install on the local Python version, bump only the failing package to the minimum version that installs cleanly — the same approach earlier Phase 1 tasks used for `sqlalchemy`/`pydantic`/etc.

- [ ] **Step 2: Add UPLOAD_DIR to settings**

In `backend/app/config.py`, add one field to the `Settings` class (alongside the existing fields, e.g. after `DATABASE_URL`):

```python
    UPLOAD_DIR: str = "./uploads"
```

- [ ] **Step 3: Write the failing test for storage**

```python
# backend/tests/test_storage.py
import os
import tempfile

import pytest

from app.core.storage import LocalStorage


@pytest.fixture()
def local_storage():
    with tempfile.TemporaryDirectory() as tmp_dir:
        yield LocalStorage(tmp_dir)


def test_save_and_read_roundtrip(local_storage):
    path = local_storage.save(b"hello world", "resume.txt")
    assert local_storage.read(path) == b"hello world"


def test_save_generates_unique_paths_for_same_filename(local_storage):
    path_a = local_storage.save(b"content a", "resume.pdf")
    path_b = local_storage.save(b"content b", "resume.pdf")
    assert path_a != path_b
    assert local_storage.read(path_a) == b"content a"
    assert local_storage.read(path_b) == b"content b"


def test_delete_removes_file(local_storage):
    path = local_storage.save(b"content", "resume.docx")
    local_storage.delete(path)
    with pytest.raises(FileNotFoundError):
        local_storage.read(path)


def test_delete_is_idempotent_on_missing_file(local_storage):
    local_storage.delete("does-not-exist.pdf")  # must not raise


def test_get_storage_returns_the_module_singleton():
    from app.core.storage import get_storage, storage

    assert get_storage() is storage
```

- [ ] **Step 4: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_storage.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.storage'`

- [ ] **Step 5: Write app/core/storage.py**

```python
import os
import uuid
from abc import ABC, abstractmethod

from app.config import settings


class StorageProvider(ABC):
    @abstractmethod
    def save(self, content: bytes, filename: str) -> str:
        """Persists `content` and returns a storage_path that later
        identifies it for read/delete."""
        raise NotImplementedError

    @abstractmethod
    def read(self, storage_path: str) -> bytes:
        raise NotImplementedError

    @abstractmethod
    def delete(self, storage_path: str) -> None:
        """No-op if the path doesn't exist — deletion is idempotent."""
        raise NotImplementedError


class LocalStorage(StorageProvider):
    def __init__(self, base_dir: str):
        self.base_dir = base_dir
        os.makedirs(self.base_dir, exist_ok=True)

    def save(self, content: bytes, filename: str) -> str:
        ext = os.path.splitext(filename)[1]
        stored_name = f"{uuid.uuid4()}{ext}"
        path = os.path.join(self.base_dir, stored_name)
        with open(path, "wb") as f:
            f.write(content)
        return stored_name

    def read(self, storage_path: str) -> bytes:
        path = os.path.join(self.base_dir, storage_path)
        with open(path, "rb") as f:
            return f.read()

    def delete(self, storage_path: str) -> None:
        path = os.path.join(self.base_dir, storage_path)
        if os.path.exists(path):
            os.remove(path)


storage = LocalStorage(settings.UPLOAD_DIR)


def get_storage() -> StorageProvider:
    """FastAPI dependency — routes take `Depends(get_storage)` rather
    than importing `storage` directly, so tests can override it with a
    temp-directory instance the same way `get_db` is overridden with a
    test session, instead of writing test fixture files into the real
    backend/uploads directory."""
    return storage
```

- [ ] **Step 6: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_storage.py -v`
Expected: PASS (5 passed)

- [ ] **Step 7: Write the failing test for the Resume model**

```python
# backend/tests/test_resume_model.py
import uuid

from app.models.resume import Resume
from app.models.user import User, UserRole


def test_create_resume_and_access_via_user_relationship(db_session):
    user = User(
        id=str(uuid.uuid4()),
        email="resume-owner@example.com",
        password_hash="hashed",
        full_name="Resume Owner",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()

    resume = Resume(
        user_id=user.id,
        original_filename="my_resume.pdf",
        storage_path="abc123.pdf",
        file_type="pdf",
        file_size_bytes=1024,
        structured_profile={"summary": "Experienced engineer"},
        field_provenance={"summary": "explicit"},
    )
    db_session.add(resume)
    db_session.commit()

    fetched_user = db_session.get(User, user.id)
    assert fetched_user.resume.original_filename == "my_resume.pdf"
    assert fetched_user.resume.structured_profile["summary"] == "Experienced engineer"
```

- [ ] **Step 8: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_resume_model.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.models.resume'`

- [ ] **Step 9: Write app/models/resume.py**

```python
from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.timeutil import utcnow
from app.database import Base

if TYPE_CHECKING:
    from app.models.user import User


class Resume(Base):
    __tablename__ = "resumes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), unique=True, nullable=False)

    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_type: Mapped[str] = mapped_column(String(10), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    structured_profile: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    field_provenance: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    user: Mapped["User"] = relationship(back_populates="resume")
```

- [ ] **Step 10: Add the reverse relationship to app/models/user.py**

Add this line inside the `User` class, alongside the existing `profile` relationship (after it):

```python
    resume: Mapped["Resume | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
```

Add `Resume` to the `TYPE_CHECKING` import block at the top of the file, next to `UserProfile`:

```python
if TYPE_CHECKING:
    from app.models.profile import UserProfile
    from app.models.resume import Resume
```

- [ ] **Step 11: Register Resume in app/models/__init__.py**

Add the import and `__all__` entry, keeping alphabetical order consistent with the existing four:

```python
from app.models.audit import AuditLog
from app.models.profile import UserProfile
from app.models.resume import Resume
from app.models.token import PasswordResetToken, RefreshToken
from app.models.user import User, UserRole

__all__ = [
    "AuditLog",
    "PasswordResetToken",
    "RefreshToken",
    "Resume",
    "User",
    "UserProfile",
    "UserRole",
]
```

- [ ] **Step 12: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_resume_model.py -v`
Expected: PASS (1 passed)

- [ ] **Step 13: Generate and apply the migration**

Run (from `backend/`): `alembic revision --autogenerate -m "add resumes table"`
Expected: creates `backend/migrations/versions/<hash>_add_resumes_table.py` with a `create_table("resumes", ...)` call matching the model's columns.

Rename that file to `backend/migrations/versions/0002_resumes.py`.

Run: `alembic upgrade head`
Expected: no errors; `career_intel.db` now also has a `resumes` table.

- [ ] **Step 14: Run the full backend suite**

Run (from `backend/`): `pytest -v`
Expected: all tests pass (55+ passed, 0 failed — the 50 from Phase 1 plus this task's 5 new ones).

- [ ] **Step 15: Add uploads/ to .gitignore**

Check `backend/.gitignore` or the root `.gitignore` — if `uploads/` (under `backend/`) is not already excluded, add it. (The root `.gitignore` from Phase 1 already excludes `*.db` and common build artifacts but not this app-specific directory.)

- [ ] **Step 16: Commit**

```bash
git add backend/requirements.txt backend/app/config.py backend/app/core/storage.py backend/app/models/resume.py backend/app/models/user.py backend/app/models/__init__.py backend/migrations backend/tests/test_storage.py backend/tests/test_resume_model.py .gitignore
git commit -m "feat(backend): storage abstraction, Resume model, migration"
```

---

### Task 2: Text extraction — PDF/DOCX/TXT

**Files:**
- Create: `backend/app/services/__init__.py`
- Create: `backend/app/services/resume_parser/__init__.py`
- Create: `backend/app/services/resume_parser/extract_text.py`
- Test: `backend/tests/test_extract_text.py`

**Interfaces:**
- Consumes: `pypdf`, `python-docx`, `fpdf2` (Task 1).
- Produces:
  - `app.services.resume_parser.extract_text.extract_text_from_pdf(content: bytes) -> str`
  - `app.services.resume_parser.extract_text.extract_text_from_docx(content: bytes) -> str`
  - `app.services.resume_parser.extract_text.extract_text_from_txt(content: bytes) -> str`
  - `app.services.resume_parser.extract_text.extract_text(content: bytes, file_type: str) -> str` — dispatches on `file_type` (`"pdf" | "docx" | "txt"`), raises `ValueError` on anything else.
  - Test fixture helpers `_make_test_pdf_bytes(text: str) -> bytes` and `_make_test_docx_bytes(text: str) -> bytes` in the test file — later tasks (6+) reuse this exact pattern to build real file fixtures for upload-endpoint tests, so keep the function names and signatures stable.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_extract_text.py
from io import BytesIO

from docx import Document
from fpdf import FPDF

from app.services.resume_parser.extract_text import (
    extract_text,
    extract_text_from_docx,
    extract_text_from_pdf,
    extract_text_from_txt,
)


def _make_test_pdf_bytes(text: str) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(text=text)
    return bytes(pdf.output())


def _make_test_docx_bytes(text: str) -> bytes:
    document = Document()
    document.add_paragraph(text)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_extract_text_from_pdf_returns_the_written_text():
    content = _make_test_pdf_bytes("Jane Doe Software Engineer")
    result = extract_text_from_pdf(content)
    assert "Jane Doe" in result


def test_extract_text_from_docx_returns_the_written_text():
    content = _make_test_docx_bytes("Jane Doe Software Engineer")
    result = extract_text_from_docx(content)
    assert "Jane Doe Software Engineer" in result


def test_extract_text_from_txt_decodes_utf8():
    content = "Jane Doe — Software Engineer".encode("utf-8")
    result = extract_text_from_txt(content)
    assert "Jane Doe" in result


def test_extract_text_dispatches_on_file_type():
    pdf_content = _make_test_pdf_bytes("Dispatch Test")
    assert "Dispatch Test" in extract_text(pdf_content, "pdf")

    docx_content = _make_test_docx_bytes("Dispatch Test")
    assert "Dispatch Test" in extract_text(docx_content, "docx")

    txt_content = b"Dispatch Test"
    assert "Dispatch Test" in extract_text(txt_content, "txt")


def test_extract_text_raises_on_unsupported_type():
    import pytest

    with pytest.raises(ValueError):
        extract_text(b"whatever", "png")
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_extract_text.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.services'`

- [ ] **Step 3: Create package markers**

`backend/app/services/__init__.py` — empty file.
`backend/app/services/resume_parser/__init__.py` — empty file.

- [ ] **Step 4: Write app/services/resume_parser/extract_text.py**

```python
import io

from docx import Document
from pypdf import PdfReader


def extract_text_from_pdf(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def extract_text_from_docx(content: bytes) -> str:
    document = Document(io.BytesIO(content))
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)


def extract_text_from_txt(content: bytes) -> str:
    return content.decode("utf-8", errors="replace")


def extract_text(content: bytes, file_type: str) -> str:
    if file_type == "pdf":
        return extract_text_from_pdf(content)
    if file_type == "docx":
        return extract_text_from_docx(content)
    if file_type == "txt":
        return extract_text_from_txt(content)
    raise ValueError(f"Unsupported file_type: {file_type}")
```

- [ ] **Step 5: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_extract_text.py -v`
Expected: PASS (5 passed)

- [ ] **Step 6: Commit**

```bash
git add backend/app/services backend/tests/test_extract_text.py
git commit -m "feat(backend): PDF/DOCX/TXT text extraction"
```

---

### Task 3: Heuristic structurer, part 1 — section detection + personal info + summary + skills

**Files:**
- Create: `backend/app/services/resume_parser/structure.py`
- Test: `backend/tests/test_structure_part1.py`

**Interfaces:**
- Consumes: nothing new (pure string processing).
- Produces (this file is appended to by Task 4, which adds more functions to the same module):
  - `app.services.resume_parser.structure.Provenance` — `Literal["explicit", "inferred", "missing"]`.
  - `app.services.resume_parser.structure.find_sections(raw_text: str) -> dict[str, str]` — maps a subset of `{"experience", "education", "skills", "projects", "certifications", "summary", "languages", "achievements"}` to that section's raw text block. A key is present only if its header was found.
  - `app.services.resume_parser.structure.extract_personal_information(raw_text: str, sections: dict[str, str]) -> tuple[dict, Provenance]`
  - `app.services.resume_parser.structure.extract_summary(sections: dict[str, str]) -> tuple[str | None, Provenance]`
  - `app.services.resume_parser.structure.extract_skills(sections: dict[str, str]) -> tuple[dict, Provenance]` — the dict always has all 6 keys (`programming, data, cloud, ai_ml, databases, tools`), populated skills go into `tools`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_structure_part1.py
from app.services.resume_parser.structure import (
    extract_personal_information,
    extract_skills,
    extract_summary,
    find_sections,
)

SAMPLE_RESUME = """Jane Doe
jane@example.com

SUMMARY
Experienced software engineer with 5 years in backend development.

EXPERIENCE
Senior Engineer
Acme Corp
Jan 2020 - Present
Built scalable systems.

EDUCATION
BS Computer Science
State University
2016 - 2020

SKILLS
Python, SQL, Docker, AWS
"""


def test_find_sections_locates_all_present_headers():
    sections = find_sections(SAMPLE_RESUME)
    assert set(sections.keys()) == {"summary", "experience", "education", "skills"}
    assert "Experienced software engineer" in sections["summary"]
    assert "Senior Engineer" in sections["experience"]


def test_find_sections_returns_empty_dict_when_no_headers_present():
    assert find_sections("Just some plain text with no sections at all.") == {}


def test_find_sections_is_case_insensitive():
    text = "skills\nPython, SQL"
    sections = find_sections(text)
    assert "skills" in sections
    assert sections["skills"] == "Python, SQL"


def test_extract_personal_information_finds_name_and_email():
    sections = find_sections(SAMPLE_RESUME)
    info, provenance = extract_personal_information(SAMPLE_RESUME, sections)
    assert info["name"] == "Jane Doe"
    assert info["email"] == "jane@example.com"
    assert provenance == "explicit"


def test_extract_personal_information_missing_when_nothing_found():
    info, provenance = extract_personal_information("", {})
    assert info == {"name": None, "email": None, "phone": None}
    assert provenance == "missing"


def test_extract_personal_information_phone_does_not_false_positive_on_date_range():
    # SAMPLE_RESUME's EDUCATION section contains "2016 - 2020" — a bare
    # year range with the same digit-dash-digit shape as a plausible
    # phone number. A too-loose phone regex will misidentify this as a
    # phone number; the field must stay None instead.
    info, _provenance = extract_personal_information(SAMPLE_RESUME, find_sections(SAMPLE_RESUME))
    assert info["phone"] is None


def test_extract_summary_explicit_when_section_present():
    sections = find_sections(SAMPLE_RESUME)
    summary, provenance = extract_summary(sections)
    assert "Experienced software engineer" in summary
    assert provenance == "explicit"


def test_extract_summary_missing_when_section_absent():
    summary, provenance = extract_summary({})
    assert summary is None
    assert provenance == "missing"


def test_extract_skills_populates_tools_bucket():
    sections = find_sections(SAMPLE_RESUME)
    skills, provenance = extract_skills(sections)
    assert set(skills.keys()) == {"programming", "data", "cloud", "ai_ml", "databases", "tools"}
    assert skills["tools"] == ["Python", "SQL", "Docker", "AWS"]
    assert provenance == "inferred"


def test_extract_skills_missing_when_section_absent():
    skills, provenance = extract_skills({})
    assert skills["tools"] == []
    assert provenance == "missing"
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_structure_part1.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.services.resume_parser.structure'`

- [ ] **Step 3: Write app/services/resume_parser/structure.py**

```python
import re
from typing import Literal

Provenance = Literal["explicit", "inferred", "missing"]

_SECTION_HEADERS: dict[str, list[str]] = {
    "experience": ["EXPERIENCE", "WORK EXPERIENCE", "EMPLOYMENT", "EMPLOYMENT HISTORY"],
    "education": ["EDUCATION"],
    "skills": ["SKILLS", "TECHNICAL SKILLS"],
    "projects": ["PROJECTS"],
    "certifications": ["CERTIFICATIONS", "CERTIFICATES"],
    "summary": ["SUMMARY", "PROFILE", "OBJECTIVE"],
    "languages": ["LANGUAGES"],
    "achievements": ["ACHIEVEMENTS", "AWARDS"],
}

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# Requires 3+ digit groups with phone-like grouping (not just "any
# 8+ digit run with dashes/spaces") specifically so a bare year range
# like "2016 - 2020" in an EDUCATION entry doesn't false-positive as a
# phone number — an earlier, looser version of this regex did exactly
# that. Real phone numbers (with or without a country code, area code,
# or parens) still match.
_PHONE_RE = re.compile(r"(\+?\d{1,3}[\s.-]?\(?\d{2,4}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4})")


def find_sections(raw_text: str) -> dict[str, str]:
    """Splits raw_text into named blocks by locating known section headers.
    A "header line" is a standalone line (after stripping) that matches one
    of the known keywords case-insensitively. Returns {section_key: block_text}
    for every section actually found; a key absent from the result means
    that section's header was never found."""
    lines = raw_text.splitlines()
    header_line_to_key: dict[int, str] = {}
    for i, line in enumerate(lines):
        stripped = line.strip().upper()
        for key, keywords in _SECTION_HEADERS.items():
            if stripped in keywords:
                header_line_to_key[i] = key
                break

    sorted_headers = sorted(header_line_to_key.items())
    sections: dict[str, str] = {}
    for idx, (line_no, key) in enumerate(sorted_headers):
        end = sorted_headers[idx + 1][0] if idx + 1 < len(sorted_headers) else len(lines)
        block = "\n".join(lines[line_no + 1 : end]).strip()
        if block:
            sections[key] = block
    return sections


def extract_personal_information(raw_text: str, sections: dict[str, str]) -> tuple[dict, Provenance]:
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    name = lines[0] if lines else None

    email_match = _EMAIL_RE.search(raw_text)
    phone_match = _PHONE_RE.search(raw_text)

    info = {
        "name": name,
        "email": email_match.group(0) if email_match else None,
        "phone": phone_match.group(0).strip() if phone_match else None,
    }
    provenance: Provenance = "explicit" if (name or info["email"] or info["phone"]) else "missing"
    return info, provenance


def extract_summary(sections: dict[str, str]) -> tuple[str | None, Provenance]:
    block = sections.get("summary")
    if block:
        return block, "explicit"
    return None, "missing"


def extract_skills(sections: dict[str, str]) -> tuple[dict, Provenance]:
    empty = {"programming": [], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []}
    block = sections.get("skills")
    if not block:
        return empty, "missing"

    items = [item.strip(" \t-•*") for item in re.split(r"[,\n•]", block)]
    items = [item for item in items if item]
    empty["tools"] = items
    return empty, "inferred"
```

- [ ] **Step 4: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_structure_part1.py -v`
Expected: PASS (10 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/resume_parser/structure.py backend/tests/test_structure_part1.py
git commit -m "feat(backend): heuristic parser — section detection, personal info, summary, skills"
```

---

### Task 4: Heuristic structurer, part 2 — experience, education, simple-list sections, combiner

**Files:**
- Modify: `backend/app/services/resume_parser/structure.py` (append)
- Test: `backend/tests/test_structure_part2.py`

**Interfaces:**
- Consumes: `find_sections`, `Provenance` (Task 3).
- Produces:
  - `app.services.resume_parser.structure.extract_experience(sections: dict[str, str]) -> tuple[list[dict], Provenance]` — each dict has `title, company, start_date, end_date, description`.
  - `app.services.resume_parser.structure.extract_education(sections: dict[str, str]) -> tuple[list[dict], Provenance]` — each dict has `degree, institution, start_date, end_date`.
  - `app.services.resume_parser.structure.extract_simple_list_section(sections: dict[str, str], key: str) -> tuple[list[str], Provenance]` — used for `projects`, `certifications`, `languages`, `achievements`.
  - `app.services.resume_parser.structure.structure_resume(raw_text: str) -> tuple[dict, dict]` — the entry point Task 6 calls: returns `(structured_profile, field_provenance)`, wiring together every function from this file and Task 3.

Note on the two different splitting strategies used here, deliberately: `experience`/`education` entries are multi-line blocks (title, company/institution, dates, description on separate lines) split on **blank-line** boundaries, with the whole section treated as one entry when no blank line exists (guessing a wrong per-line split is worse than under-splitting — the editor fixes it either way). `projects`/`certifications`/`languages`/`achievements` are typically one item **per line** — a different, simpler split. Don't try to unify these into one shared splitter; they serve genuinely different formats.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_structure_part2.py
from app.services.resume_parser.structure import (
    extract_education,
    extract_experience,
    extract_simple_list_section,
    find_sections,
    structure_resume,
)

SAMPLE_RESUME = """Jane Doe
jane@example.com

SUMMARY
Experienced software engineer with 5 years in backend development.

EXPERIENCE
Senior Engineer
Acme Corp
Jan 2020 - Present
Built scalable systems.

EDUCATION
BS Computer Science
State University
2016 - 2020

SKILLS
Python, SQL, Docker, AWS
"""

SAMPLE_WITH_CERTIFICATIONS = """John Smith

CERTIFICATIONS
AWS Certified Solutions Architect
Google Cloud Professional Data Engineer
"""


def test_extract_experience_parses_title_company_dates():
    sections = find_sections(SAMPLE_RESUME)
    entries, provenance = extract_experience(sections)
    assert provenance == "explicit"
    assert len(entries) == 1
    assert entries[0]["title"] == "Senior Engineer"
    assert entries[0]["company"] == "Acme Corp"
    assert entries[0]["start_date"] == "Jan 2020"
    assert entries[0]["end_date"] == "Present"
    assert "Built scalable systems" in entries[0]["description"]


def test_extract_experience_missing_when_no_section():
    entries, provenance = extract_experience({})
    assert entries == []
    assert provenance == "missing"


def test_extract_experience_company_is_none_when_no_dedicated_company_line():
    # A 2-line entry (title, then dates directly — no separate company
    # line, a common real layout) must report company as None, not the
    # date range text itself.
    sections = find_sections("EXPERIENCE\nSenior Engineer\nJan 2020 - Present\n")
    entries, _provenance = extract_experience(sections)
    assert entries[0]["company"] is None
    assert entries[0]["start_date"] == "Jan 2020"


def test_extract_education_parses_degree_institution_dates():
    sections = find_sections(SAMPLE_RESUME)
    entries, provenance = extract_education(sections)
    assert provenance == "explicit"
    assert len(entries) == 1
    assert entries[0]["degree"] == "BS Computer Science"
    assert entries[0]["institution"] == "State University"
    assert entries[0]["start_date"] == "2016"
    assert entries[0]["end_date"] == "2020"


def test_extract_education_missing_when_no_section():
    entries, provenance = extract_education({})
    assert entries == []
    assert provenance == "missing"


def test_extract_simple_list_section_splits_per_line():
    sections = find_sections(SAMPLE_WITH_CERTIFICATIONS)
    items, provenance = extract_simple_list_section(sections, "certifications")
    assert items == ["AWS Certified Solutions Architect", "Google Cloud Professional Data Engineer"]
    assert provenance == "explicit"


def test_extract_simple_list_section_missing_when_absent():
    items, provenance = extract_simple_list_section({}, "projects")
    assert items == []
    assert provenance == "missing"


def test_structure_resume_combines_everything():
    structured_profile, field_provenance = structure_resume(SAMPLE_RESUME)

    assert structured_profile["personal_information"]["name"] == "Jane Doe"
    assert structured_profile["personal_information"]["email"] == "jane@example.com"
    assert "Experienced software engineer" in structured_profile["summary"]
    assert structured_profile["experience"][0]["title"] == "Senior Engineer"
    assert structured_profile["education"][0]["degree"] == "BS Computer Science"
    assert structured_profile["skills"]["tools"] == ["Python", "SQL", "Docker", "AWS"]
    assert structured_profile["projects"] == []
    assert structured_profile["certifications"] == []
    assert structured_profile["languages"] == []
    assert structured_profile["achievements"] == []

    assert field_provenance == {
        "personal_information": "explicit",
        "summary": "explicit",
        "education": "explicit",
        "experience": "explicit",
        "projects": "missing",
        "skills": "inferred",
        "certifications": "missing",
        "languages": "missing",
        "achievements": "missing",
    }
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_structure_part2.py -v`
Expected: FAIL — `ImportError: cannot import name 'extract_experience' from 'app.services.resume_parser.structure'`

- [ ] **Step 3: Append to app/services/resume_parser/structure.py**

Add this import to the existing import block at the top:

```python
Provenance = Literal["explicit", "inferred", "missing"]
```

(already present from Task 3 — no change needed to imports, `re` and `Literal` are already imported.)

Append these functions at the end of the file:

```python
# Known limitation, accepted rather than fixed here: this pattern's
# `\s*` separators match across newlines, so a date range physically
# wrapped onto two lines (e.g. a dash on its own line) matches as one
# `date_match` whose text isn't fully contained in any single stripped
# line — the description-extraction code below then falls through to
# its "no date line found" fallback and can prepend the date-range text
# to the description. Rare layout, and the result is still just messy
# text in an editable field (not corrupted structured data or a wrong
# provenance claim) — a real fix needs multi-line-aware matching, left
# for a later hardening pass rather than this task.
_DATE_RANGE_RE = re.compile(
    r"\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*\d{4}|\d{1,2}/\d{4}|\d{4})"
    r"\s*(?:-|–|to)\s*"
    r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*\d{4}|\d{1,2}/\d{4}|\d{4}|Present|Current)",
    re.IGNORECASE,
)


def _split_into_entries(block: str) -> list[str]:
    """Splits a multi-line section block (experience/education) into
    entries on blank-line boundaries. If there are no blank lines, the
    whole block is treated as a single entry — guessing a per-line split
    wrong (e.g. splitting one role's title/company/dates/description
    into four bogus entries) is worse than under-splitting; the editor
    is where the user corrects this."""
    parts = [p.strip() for p in re.split(r"\n\s*\n", block) if p.strip()]
    return parts if parts else [block.strip()]


def extract_experience(sections: dict[str, str]) -> tuple[list[dict], Provenance]:
    block = sections.get("experience")
    if not block:
        return [], "missing"

    entries = []
    for entry_text in _split_into_entries(block):
        date_match = _DATE_RANGE_RE.search(entry_text)
        lines = [l.strip() for l in entry_text.splitlines() if l.strip()]

        # Description is everything after the line the date range was
        # found on (typical layout: title, company, dates, description...).
        # If no date range was found at all, fall back to "everything
        # after title + company".
        date_line_index = None
        if date_match:
            for idx, line in enumerate(lines):
                if date_match.group(0) in line:
                    date_line_index = idx
                    break
        description_lines = lines[date_line_index + 1 :] if date_line_index is not None else lines[2:]

        # Only treat lines[1] as the company if it's genuinely a separate
        # line from the dates — a 2-line entry (title, then dates, no
        # dedicated company line — a common real layout) must not fall
        # back to reporting the date range itself as the company name.
        # Missing-and-honest (None) beats confidently-wrong here, per the
        # platform's anti-hallucination stance: an "explicit" field with
        # garbled content is worse than a "missing" one the user fills in.
        company = lines[1] if len(lines) > 1 and date_line_index != 1 else None

        entries.append(
            {
                "title": lines[0] if lines else entry_text,
                "company": company,
                "start_date": date_match.group(1) if date_match else None,
                "end_date": date_match.group(2) if date_match else None,
                "description": "\n".join(description_lines) if description_lines else None,
            }
        )
    return entries, "explicit"


def extract_education(sections: dict[str, str]) -> tuple[list[dict], Provenance]:
    block = sections.get("education")
    if not block:
        return [], "missing"

    entries = []
    for entry_text in _split_into_entries(block):
        date_match = _DATE_RANGE_RE.search(entry_text)
        lines = [l.strip() for l in entry_text.splitlines() if l.strip()]

        date_line_index = None
        if date_match:
            for idx, line in enumerate(lines):
                if date_match.group(0) in line:
                    date_line_index = idx
                    break
        # Same reasoning as extract_experience's company field above.
        institution = lines[1] if len(lines) > 1 and date_line_index != 1 else None

        entries.append(
            {
                "degree": lines[0] if lines else entry_text,
                "institution": institution,
                "start_date": date_match.group(1) if date_match else None,
                "end_date": date_match.group(2) if date_match else None,
            }
        )
    return entries, "explicit"


def extract_simple_list_section(sections: dict[str, str], key: str) -> tuple[list[str], Provenance]:
    """For projects/certifications/languages/achievements: one entry per
    line — these sections are typically short one-liners per item,
    unlike experience/education's multi-line entries."""
    block = sections.get(key)
    if not block:
        return [], "missing"
    items = [line.strip(" \t-•*") for line in block.splitlines() if line.strip(" \t-•*")]
    return items, "explicit"


def structure_resume(raw_text: str) -> tuple[dict, dict]:
    sections = find_sections(raw_text)

    personal_information, personal_provenance = extract_personal_information(raw_text, sections)
    summary, summary_provenance = extract_summary(sections)
    skills, skills_provenance = extract_skills(sections)
    experience, experience_provenance = extract_experience(sections)
    education, education_provenance = extract_education(sections)
    projects, projects_provenance = extract_simple_list_section(sections, "projects")
    certifications, certifications_provenance = extract_simple_list_section(sections, "certifications")
    languages, languages_provenance = extract_simple_list_section(sections, "languages")
    achievements, achievements_provenance = extract_simple_list_section(sections, "achievements")

    structured_profile = {
        "personal_information": personal_information,
        "summary": summary,
        "education": education,
        "experience": experience,
        "projects": projects,
        "skills": skills,
        "certifications": certifications,
        "languages": languages,
        "achievements": achievements,
    }
    field_provenance = {
        "personal_information": personal_provenance,
        "summary": summary_provenance,
        "education": education_provenance,
        "experience": experience_provenance,
        "projects": projects_provenance,
        "skills": skills_provenance,
        "certifications": certifications_provenance,
        "languages": languages_provenance,
        "achievements": achievements_provenance,
    }
    return structured_profile, field_provenance
```

- [ ] **Step 4: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_structure_part2.py -v`
Expected: PASS (8 passed)

- [ ] **Step 5: Run the full backend suite**

Run (from `backend/`): `pytest -v`
Expected: all tests pass (71+ passed, 0 failed).

- [ ] **Step 6: Commit**

```bash
git add backend/app/services/resume_parser/structure.py backend/tests/test_structure_part2.py
git commit -m "feat(backend): heuristic parser — experience, education, simple lists, combiner"
```

---

### Task 5: File validation (magic-byte sniff + size cap) + Pydantic schemas

**Files:**
- Create: `backend/app/core/file_validation.py`
- Create: `backend/app/schemas/resume.py`
- Test: `backend/tests/test_file_validation.py`

**Interfaces:**
- Consumes: `python-docx` (Task 1).
- Produces:
  - `app.core.file_validation.MAX_FILE_SIZE_BYTES` — `5 * 1024 * 1024`.
  - `app.core.file_validation.detect_file_type(content: bytes) -> str | None` — returns `"pdf" | "docx" | "txt"` based purely on the actual bytes, or `None` if unrecognized. Deliberately takes no `filename`/MIME argument — the whole point is to never consult client-controlled metadata.
  - `app.core.file_validation.validate_upload(content: bytes) -> str` — raises `HTTPException(400)` on an oversized or unrecognized file; otherwise returns the detected file type.
  - `app.schemas.resume.PersonalInformation`, `app.schemas.resume.ResumeProfile`, `app.schemas.resume.ResumeUpdate` — Pydantic models matching the spec's `structured_profile` shape.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_file_validation.py
from io import BytesIO

import pytest
from docx import Document
from fastapi import HTTPException
from fpdf import FPDF

from app.core.file_validation import MAX_FILE_SIZE_BYTES, detect_file_type, validate_upload


def _make_test_pdf_bytes(text: str) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(text=text)
    return bytes(pdf.output())


def _make_test_docx_bytes(text: str) -> bytes:
    document = Document()
    document.add_paragraph(text)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_detect_file_type_recognizes_pdf():
    assert detect_file_type(_make_test_pdf_bytes("Resume")) == "pdf"


def test_detect_file_type_recognizes_docx():
    assert detect_file_type(_make_test_docx_bytes("Resume")) == "docx"


def test_detect_file_type_recognizes_txt():
    assert detect_file_type(b"Plain text resume content") == "txt"


def test_detect_file_type_returns_none_for_corrupted_zip():
    # Zip magic bytes but not a real docx/zip structure underneath.
    assert detect_file_type(b"PK\x03\x04garbage-not-a-real-zip") is None


def test_detect_file_type_returns_none_for_corrupted_pdf():
    # "%PDF-" magic prefix but not a real PDF structure underneath —
    # symmetric with the corrupted-zip case above. Without structural
    # validation, this would pass detection here and only fail later,
    # uncaught, inside extract_text_from_pdf.
    assert detect_file_type(b"%PDF-1.4 garbage-not-a-real-pdf-structure") is None


def test_detect_file_type_returns_none_for_binary_garbage():
    assert detect_file_type(bytes(range(256))) is None


def test_validate_upload_accepts_valid_pdf():
    file_type = validate_upload(_make_test_pdf_bytes("Resume"))
    assert file_type == "pdf"


def test_validate_upload_rejects_oversized_file():
    oversized = b"x" * (MAX_FILE_SIZE_BYTES + 1)
    with pytest.raises(HTTPException) as exc_info:
        validate_upload(oversized)
    assert exc_info.value.status_code == 400


def test_validate_upload_rejects_unrecognized_content():
    with pytest.raises(HTTPException) as exc_info:
        validate_upload(bytes(range(256)))
    assert exc_info.value.status_code == 400


def test_validate_upload_ignores_filename_and_checks_content_only():
    # A .pdf-named file whose actual bytes are plain text must be
    # classified by content (txt), not by the filename's claimed type —
    # this is the core security property: validate_upload takes no
    # filename argument at all, so there's nothing to spoof.
    file_type = validate_upload(b"just plain text, not a real pdf")
    assert file_type == "txt"
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_file_validation.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.file_validation'`

- [ ] **Step 3: Write app/core/file_validation.py**

```python
from io import BytesIO

from docx import Document
from fastapi import HTTPException, status
from pypdf import PdfReader

MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5MB

_PDF_MAGIC = b"%PDF-"
_ZIP_MAGIC = b"PK\x03\x04"


def detect_file_type(content: bytes) -> str | None:
    """Returns "pdf" | "docx" | "txt" based on the actual bytes — never
    the client-supplied filename or MIME type, both fully attacker-
    controlled and never consulted here."""
    if content.startswith(_PDF_MAGIC):
        # The magic prefix alone doesn't guarantee a well-formed PDF —
        # confirm it's actually parseable, symmetric with the DOCX check
        # below. Without this, a "%PDF-"-prefixed but corrupted payload
        # would pass validation here and then crash uncaught later, in
        # extract_text_from_pdf (pypdf.errors.PdfStreamError).
        try:
            reader = PdfReader(BytesIO(content))
            len(reader.pages)
        except Exception:
            return None
        return "pdf"

    if content.startswith(_ZIP_MAGIC):
        # DOCX is OOXML (a zip); the zip magic bytes alone match any zip
        # file, so confirm it's actually readable as a DOCX rather than
        # trusting the magic bytes in isolation.
        try:
            Document(BytesIO(content))
            return "docx"
        except Exception:
            return None

    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if b"\x00" in content:
        return None
    return "txt"


def validate_upload(content: bytes) -> str:
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File exceeds the 5MB size limit")

    file_type = detect_file_type(content)
    if file_type is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type — only PDF, DOCX, and TXT are accepted",
        )
    return file_type
```

- [ ] **Step 4: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_file_validation.py -v`
Expected: PASS (10 passed)

- [ ] **Step 5: Write app/schemas/resume.py**

```python
from pydantic import BaseModel


class PersonalInformation(BaseModel):
    name: str | None = None
    email: str | None = None
    phone: str | None = None


class ResumeProfile(BaseModel):
    personal_information: PersonalInformation = PersonalInformation()
    summary: str | None = None
    education: list[dict] = []
    experience: list[dict] = []
    projects: list[str] = []
    skills: dict[str, list[str]] = {}
    certifications: list[str] = []
    languages: list[str] = []
    achievements: list[str] = []


class ResumeUpdate(BaseModel):
    structured_profile: ResumeProfile
```

- [ ] **Step 6: Commit**

```bash
git add backend/app/core/file_validation.py backend/app/schemas/resume.py backend/tests/test_file_validation.py
git commit -m "feat(backend): file validation (magic-byte sniff) + resume schemas"
```

---

### Task 6: POST /api/resume/upload

**Files:**
- Create: `backend/app/api/resume.py`
- Test: `backend/tests/test_resume_upload.py`

**Interfaces:**
- Consumes: `app.core.deps.get_current_user, require_csrf_header` (Phase 1 Task 4), `app.core.storage.StorageProvider, get_storage` (Task 1), `app.core.file_validation.validate_upload` (Task 5), `app.services.resume_parser.extract_text.extract_text` (Task 2), `app.services.resume_parser.structure.structure_resume` (Task 4), `app.models.resume.Resume` (Task 1).
- Produces:
  - `app.api.resume.router` — `APIRouter` with `POST /upload` (mounted at `/api/resume` in Task 9). Tasks 7-8 append more routes to this same router/file.
  - `app.api.resume._serialize(resume: Resume) -> dict` — used by every route in this file.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_resume_upload.py
import uuid
from io import BytesIO

import pytest
from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fpdf import FPDF

from app.api.resume import router as resume_router
from app.core.security import create_access_token
from app.core.storage import LocalStorage, get_storage
from app.database import get_db
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}


def _make_test_pdf_bytes(text: str) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(text=text)
    return bytes(pdf.output())


def _make_test_docx_bytes(text: str) -> bytes:
    document = Document()
    document.add_paragraph(text)
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


@pytest.fixture()
def client(db_session, tmp_path):
    user = User(
        id=str(uuid.uuid4()),
        email="resume-upload@example.com",
        password_hash="hashed",
        full_name="Resume Uploader",
        role=UserRole.USER,
    )
    db_session.add(user)
    db_session.commit()

    app = FastAPI()
    app.include_router(resume_router, prefix="/api/resume")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: LocalStorage(str(tmp_path))

    test_client = TestClient(app)
    test_client.cookies.set("access_token", create_access_token(user.id))
    return test_client, user, tmp_path


def test_upload_pdf_returns_structured_profile(client):
    test_client, user, tmp_path = client
    pdf_bytes = _make_test_pdf_bytes("Jane Doe")
    resp = test_client.post(
        "/api/resume/upload",
        files={"file": ("resume.pdf", pdf_bytes, "application/pdf")},
        headers=CSRF,
    )
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["file_type"] == "pdf"
    assert body["structured_profile"] is not None
    assert body["field_provenance"] is not None


def test_upload_docx_returns_structured_profile(client):
    test_client, user, tmp_path = client
    docx_bytes = _make_test_docx_bytes("Jane Doe\nSKILLS\nPython, SQL")
    resp = test_client.post(
        "/api/resume/upload",
        files={
            "file": (
                "resume.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        headers=CSRF,
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["file_type"] == "docx"


def test_upload_txt_returns_structured_profile(client):
    test_client, user, tmp_path = client
    resp = test_client.post(
        "/api/resume/upload",
        files={"file": ("resume.txt", b"Jane Doe\nSKILLS\nPython", "text/plain")},
        headers=CSRF,
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["file_type"] == "txt"


def test_upload_requires_auth(client):
    test_client, user, tmp_path = client
    test_client.cookies.clear()
    resp = test_client.post(
        "/api/resume/upload",
        files={"file": ("resume.txt", b"content", "text/plain")},
        headers=CSRF,
    )
    assert resp.status_code == 401


def test_upload_requires_csrf(client):
    test_client, user, tmp_path = client
    resp = test_client.post(
        "/api/resume/upload",
        files={"file": ("resume.txt", b"content", "text/plain")},
    )
    assert resp.status_code == 403


def test_upload_rejects_oversized_file(client):
    test_client, user, tmp_path = client
    oversized = b"x" * (5 * 1024 * 1024 + 1)
    resp = test_client.post(
        "/api/resume/upload",
        files={"file": ("resume.txt", oversized, "text/plain")},
        headers=CSRF,
    )
    assert resp.status_code == 400


def test_reupload_deletes_previous_stored_file(client):
    test_client, user, tmp_path = client
    first = test_client.post(
        "/api/resume/upload",
        files={"file": ("first.txt", b"First resume content", "text/plain")},
        headers=CSRF,
    )
    assert first.status_code == 200
    stored_files_after_first = list(tmp_path.iterdir())
    assert len(stored_files_after_first) == 1

    second = test_client.post(
        "/api/resume/upload",
        files={"file": ("second.txt", b"Second resume content", "text/plain")},
        headers=CSRF,
    )
    assert second.status_code == 200
    stored_files_after_second = list(tmp_path.iterdir())
    assert len(stored_files_after_second) == 1
    assert stored_files_after_second[0] != stored_files_after_first[0]


def test_upload_handles_parser_crash_without_500(client, monkeypatch):
    """validate_upload only confirms a PDF is *structurally* parseable
    (PdfReader() succeeds and reports a page count) — it never calls
    page.extract_text(), which is a separate parsing step that can still
    raise on a page whose content stream is corrupt even though the PDF's
    xref/page-tree structure is fine. That real gap is simulated here by
    forcing extract_text to blow up on an otherwise-valid upload, since
    fabricating actual bytes that pass PdfReader() but fail
    page.extract_text() isn't reliably reproducible by hand. The route
    must turn that into a clean 4xx, not an unhandled exception / raw
    500 — and it must not touch storage or the DB before doing so.
    """
    test_client, user, tmp_path = client

    import app.api.resume as resume_module

    def _boom(content, file_type):
        raise ValueError("simulated corrupt content stream")

    monkeypatch.setattr(resume_module, "extract_text", _boom)

    resp = test_client.post(
        "/api/resume/upload",
        files={"file": ("resume.pdf", _make_test_pdf_bytes("Jane Doe"), "application/pdf")},
        headers=CSRF,
    )

    assert resp.status_code == 400
    assert list(tmp_path.iterdir()) == []
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_resume_upload.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.api.resume'`

- [ ] **Step 3: Write app/api/resume.py**

```python
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_csrf_header
from app.core.file_validation import validate_upload
from app.core.storage import StorageProvider, get_storage
from app.core.timeutil import utcnow
from app.database import get_db
from app.models.resume import Resume
from app.models.user import User
from app.services.resume_parser.extract_text import extract_text
from app.services.resume_parser.structure import structure_resume

router = APIRouter()


def _serialize(resume: Resume) -> dict:
    return {
        "original_filename": resume.original_filename,
        "file_type": resume.file_type,
        "file_size_bytes": resume.file_size_bytes,
        "structured_profile": resume.structured_profile,
        "field_provenance": resume.field_provenance,
        "uploaded_at": resume.uploaded_at.isoformat(),
        "updated_at": resume.updated_at.isoformat(),
    }


@router.post("/upload", dependencies=[Depends(require_csrf_header)])
async def upload_resume(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
    content = await file.read()
    file_type = validate_upload(content)

    # validate_upload only confirms the file is structurally well-formed
    # enough to be *recognized* as a pdf/docx/txt (e.g. for PDF it checks
    # PdfReader() can open it and report a page count) — it does not
    # guarantee every subsequent parsing step will succeed. A page with a
    # corrupt content stream, for example, can still blow up inside
    # page.extract_text() even though the PDF's structure looked fine.
    # Without this guard that would surface as an unhandled 500 instead of
    # a clean, actionable error — and it must fail before any storage.save
    # or DB write so a bad upload never overwrites a user's existing resume.
    try:
        raw_text = extract_text(content, file_type)
        structured_profile, field_provenance = structure_resume(raw_text)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not read this file — it may be corrupted or not a valid resume document",
        )

    original_filename = file.filename or f"resume.{file_type}"
    storage_path = storage.save(content, original_filename)

    existing = db.scalar(select(Resume).where(Resume.user_id == current_user.id))
    if existing:
        storage.delete(existing.storage_path)
        existing.original_filename = original_filename
        existing.storage_path = storage_path
        existing.file_type = file_type
        existing.file_size_bytes = len(content)
        existing.raw_text = raw_text
        existing.structured_profile = structured_profile
        existing.field_provenance = field_provenance
        existing.updated_at = utcnow()
        resume = existing
    else:
        resume = Resume(
            user_id=current_user.id,
            original_filename=original_filename,
            storage_path=storage_path,
            file_type=file_type,
            file_size_bytes=len(content),
            raw_text=raw_text,
            structured_profile=structured_profile,
            field_provenance=field_provenance,
        )
        db.add(resume)

    db.commit()
    db.refresh(resume)
    return {"data": _serialize(resume), "error": None}
```

- [ ] **Step 4: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_resume_upload.py -v`
Expected: PASS (8 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/resume.py backend/tests/test_resume_upload.py
git commit -m "feat(backend): POST /api/resume/upload"
```

---

### Task 7: GET /api/resume + PUT /api/resume

**Files:**
- Modify: `backend/app/api/resume.py` (append two routes)
- Test: `backend/tests/test_resume_get_update.py`

**Interfaces:**
- Consumes: `app.api.resume.router, _serialize` (Task 6), `app.schemas.resume.ResumeUpdate` (Task 5).
- Produces: `GET ""`, `PUT ""` added to `app.api.resume.router` (resolve to `/api/resume` once mounted).

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_resume_get_update.py
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.resume import router as resume_router
from app.core.security import create_access_token
from app.core.storage import LocalStorage, get_storage
from app.database import get_db
from app.models.resume import Resume
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client_and_users(db_session, tmp_path):
    user_a = User(
        id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER
    )
    user_b = User(
        id=str(uuid.uuid4()), email="b@example.com", password_hash="x", full_name="B", role=UserRole.USER
    )
    db_session.add_all([user_a, user_b])
    db_session.commit()

    resume_a = Resume(
        user_id=user_a.id,
        original_filename="a_resume.pdf",
        storage_path="a.pdf",
        file_type="pdf",
        file_size_bytes=100,
        structured_profile={"summary": "A's summary"},
        field_provenance={"summary": "explicit"},
    )
    db_session.add(resume_a)
    db_session.commit()

    app = FastAPI()
    app.include_router(resume_router, prefix="/api/resume")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: LocalStorage(str(tmp_path))
    client = TestClient(app)
    return client, user_a, user_b


def test_get_returns_null_data_when_no_resume(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.get("/api/resume")
    assert resp.status_code == 200
    assert resp.json() == {"data": None, "error": None}


def test_get_returns_the_owners_resume(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.get("/api/resume")
    assert resp.status_code == 200
    assert resp.json()["data"]["structured_profile"]["summary"] == "A's summary"


def test_get_does_not_leak_another_users_resume(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.get("/api/resume")
    assert resp.status_code == 200
    assert resp.json()["data"] is None


def test_put_updates_structured_profile_and_clears_provenance(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.put(
        "/api/resume",
        json={"structured_profile": {"summary": "A's edited summary"}},
        headers=CSRF,
    )
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["structured_profile"]["summary"] == "A's edited summary"
    assert body["field_provenance"] is None


def test_put_requires_csrf(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.put("/api/resume", json={"structured_profile": {"summary": "x"}})
    assert resp.status_code == 403


def test_put_404s_when_no_resume_exists(client_and_users):
    client, user_a, user_b = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.put(
        "/api/resume",
        json={"structured_profile": {"summary": "New"}},
        headers=CSRF,
    )
    assert resp.status_code == 404
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_resume_get_update.py -v`
Expected: FAIL — `404 Not Found` for `GET /api/resume`.

- [ ] **Step 3: Append to app/api/resume.py**

`HTTPException`/`status` are already imported (Task 6 added them for its own error handling). Add this one new import to the existing import block:

```python
from app.schemas.resume import ResumeUpdate
```

Append these two routes at the end of the file:

```python
@router.get("")
def get_resume(current_user: User = Depends(get_current_user)):
    resume = current_user.resume
    if resume is None:
        return {"data": None, "error": None}
    return {"data": _serialize(resume), "error": None}


@router.put("", dependencies=[Depends(require_csrf_header)])
def update_resume(
    payload: ResumeUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No resume uploaded yet")

    resume.structured_profile = payload.structured_profile.model_dump()
    resume.field_provenance = None
    resume.updated_at = utcnow()
    db.commit()
    db.refresh(resume)
    return {"data": _serialize(resume), "error": None}
```

Ownership here works the same way `/api/profile` already established: both routes read/write `current_user.resume` — the resume attached to the JWT-verified user — never a resume looked up by a client-supplied id.

- [ ] **Step 4: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_resume_get_update.py -v`
Expected: PASS (6 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/resume.py backend/tests/test_resume_get_update.py
git commit -m "feat(backend): GET/PUT /api/resume"
```

---

### Task 8: DELETE /api/resume + GET /api/resume/download

**Files:**
- Modify: `backend/app/api/resume.py` (append two routes)
- Test: `backend/tests/test_resume_delete_download.py`

**Interfaces:**
- Consumes: `app.api.resume.router` (Task 6), `app.core.storage.StorageProvider, get_storage` (Task 1).
- Produces: `DELETE ""`, `GET "/download"` added to `app.api.resume.router`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_resume_delete_download.py
import os
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.resume import router as resume_router
from app.core.security import create_access_token
from app.core.storage import LocalStorage, get_storage
from app.database import get_db
from app.models.resume import Resume
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}


@pytest.fixture()
def client_and_users(db_session, tmp_path):
    user_a = User(
        id=str(uuid.uuid4()), email="a@example.com", password_hash="x", full_name="A", role=UserRole.USER
    )
    user_b = User(
        id=str(uuid.uuid4()), email="b@example.com", password_hash="x", full_name="B", role=UserRole.USER
    )
    db_session.add_all([user_a, user_b])
    db_session.commit()

    stored_path = os.path.join(str(tmp_path), "a-stored.txt")
    with open(stored_path, "wb") as f:
        f.write(b"A's resume file content")

    resume_a = Resume(
        user_id=user_a.id,
        original_filename="a_resume.txt",
        storage_path="a-stored.txt",
        file_type="txt",
        file_size_bytes=24,
        structured_profile={"summary": "A's summary"},
        field_provenance={"summary": "explicit"},
    )
    db_session.add(resume_a)
    db_session.commit()

    app = FastAPI()
    app.include_router(resume_router, prefix="/api/resume")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: LocalStorage(str(tmp_path))
    client = TestClient(app)
    return client, user_a, user_b, tmp_path


def test_delete_removes_row_and_file(client_and_users):
    client, user_a, user_b, tmp_path = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.delete("/api/resume", headers=CSRF)
    assert resp.status_code == 200
    assert resp.json()["data"]["deleted"] is True
    assert not os.path.exists(os.path.join(str(tmp_path), "a-stored.txt"))

    get_resp = client.get("/api/resume")
    assert get_resp.json()["data"] is None


def test_delete_requires_csrf(client_and_users):
    client, user_a, user_b, tmp_path = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.delete("/api/resume")
    assert resp.status_code == 403


def test_delete_404s_when_no_resume(client_and_users):
    client, user_a, user_b, tmp_path = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.delete("/api/resume", headers=CSRF)
    assert resp.status_code == 404


def test_download_returns_original_file_content(client_and_users):
    client, user_a, user_b, tmp_path = client_and_users
    client.cookies.set("access_token", create_access_token(user_a.id))
    resp = client.get("/api/resume/download")
    assert resp.status_code == 200
    assert resp.content == b"A's resume file content"
    assert resp.headers["content-type"].startswith("text/plain")
    assert "a_resume.txt" in resp.headers["content-disposition"]


def test_download_404s_for_user_with_no_resume(client_and_users):
    client, user_a, user_b, tmp_path = client_and_users
    client.cookies.set("access_token", create_access_token(user_b.id))
    resp = client.get("/api/resume/download")
    assert resp.status_code == 404


def test_download_escapes_quotes_in_filename(db_session, tmp_path):
    # original_filename is client-supplied at upload time — a filename
    # containing a double quote must not break out of the
    # Content-Disposition header's filename="..." parameter.
    user = User(
        id=str(uuid.uuid4()), email="quote@example.com", password_hash="x", full_name="Q", role=UserRole.USER
    )
    db_session.add(user)
    db_session.commit()

    stored_path = os.path.join(str(tmp_path), "quote-stored.txt")
    with open(stored_path, "wb") as f:
        f.write(b"content")

    resume = Resume(
        user_id=user.id,
        original_filename='evil".txt',
        storage_path="quote-stored.txt",
        file_type="txt",
        file_size_bytes=7,
    )
    db_session.add(resume)
    db_session.commit()

    app = FastAPI()
    app.include_router(resume_router, prefix="/api/resume")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: LocalStorage(str(tmp_path))
    client = TestClient(app)
    client.cookies.set("access_token", create_access_token(user.id))

    resp = client.get("/api/resume/download")
    assert resp.status_code == 200
    assert resp.headers["content-disposition"] == 'attachment; filename="evil\\".txt"'
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_resume_delete_download.py -v`
Expected: FAIL — `404 Not Found` for `DELETE /api/resume` (route doesn't exist yet — actually returns 405/404 depending on router state; either way, not the expected 200/403 behavior).

- [ ] **Step 3: Append to app/api/resume.py**

Add this import to the existing import block:

```python
from fastapi.responses import Response
```

Append these two routes at the end of the file:

```python
_CONTENT_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
}


@router.delete("", dependencies=[Depends(require_csrf_header)])
def delete_resume(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No resume uploaded yet")

    storage.delete(resume.storage_path)
    db.delete(resume)
    db.commit()
    return {"data": {"deleted": True}, "error": None}


@router.get("/download")
def download_resume(
    current_user: User = Depends(get_current_user),
    storage: StorageProvider = Depends(get_storage),
):
    resume = current_user.resume
    if resume is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No resume uploaded yet")

    content = storage.read(resume.storage_path)
    # original_filename is the client-supplied name from upload time — never
    # trusted verbatim in a header value, same principle as the magic-byte
    # content sniffing in file_validation.py. Escaping backslash and double
    # quote (RFC 2616 quoted-string rules) prevents a crafted filename from
    # breaking out of the filename="..." parameter.
    safe_filename = resume.original_filename.replace("\\", "\\\\").replace('"', '\\"')
    return Response(
        content=content,
        media_type=_CONTENT_TYPES.get(resume.file_type, "application/octet-stream"),
        headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'},
    )
```

Ownership: both routes read `current_user.resume` only — there is no id or path accepted from the client anywhere in either route, so there is no code path by which one user's request could act on another's resume or file.

- [ ] **Step 4: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_resume_delete_download.py -v`
Expected: PASS (6 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/resume.py backend/tests/test_resume_delete_download.py
git commit -m "feat(backend): DELETE /api/resume + GET /api/resume/download"
```

---

### Task 9: Wire resume router into main.py

**Files:**
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_app_wiring.py` (append one test)

**Interfaces:**
- Consumes: `app.api.resume.router` (Tasks 6-8).
- Produces: `/api/resume/*` reachable on the fully-wired app (`app.main.app`).

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/test_app_wiring.py` (reuses the existing `real_app_client` fixture already defined in that file):

```python
def test_resume_router_is_mounted(real_app_client):
    resp = real_app_client.get("/api/resume")
    assert resp.status_code == 401  # unauthenticated — proves the route exists and is auth-gated,
                                      # not a 404 that would mean the router isn't mounted
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `backend/`): `pytest tests/test_app_wiring.py::test_resume_router_is_mounted -v`
Expected: FAIL — `assert 404 == 401`

- [ ] **Step 3: Modify app/main.py**

Add `resume` to the existing import:

```python
from app.api import admin, auth, profile, resume
```

Add one line alongside the other three `include_router` calls at the end of the file:

```python
app.include_router(resume.router, prefix="/api/resume", tags=["resume"])
```

- [ ] **Step 4: Run test to verify it passes**

Run (from `backend/`): `pytest tests/test_app_wiring.py::test_resume_router_is_mounted -v`
Expected: PASS (1 passed)

- [ ] **Step 5: Run the full backend suite**

Run (from `backend/`): `pytest -v`
Expected: all tests pass (95+ passed, 0 failed).

- [ ] **Step 6: Manual smoke test**

Run: `uvicorn app.main:app --reload` (from `backend/`, `.env` present with a real `JWT_SECRET`; run `alembic upgrade head` first if `career_intel.db` predates this spec's migration)
Open: `http://localhost:8000/docs`
Expected: Swagger UI now lists `/api/resume/upload`, `/api/resume` (GET/PUT/DELETE), `/api/resume/download` alongside the existing routes.

- [ ] **Step 7: Commit**

```bash
git add backend/app/main.py backend/tests/test_app_wiring.py
git commit -m "feat(backend): wire resume router into the app"
```

---

## Frontend

The upload route needs its own hand-written proxy (not `proxyToBackend`) because it forwards a `multipart/form-data` body — `proxyToBackend`/`backendFetch` always JSON-encode the body they send and set `Content-Type: application/json`, which would corrupt a file upload's multipart boundary. `GET /api/resume/download` also needs a dedicated route since it streams binary content, not JSON. `PUT`/`DELETE /api/resume` reuse the existing `proxyToBackend` unchanged — their bodies are JSON (or empty).

### Task 10: Resume types + proxy routes + client-side validation

**Files:**
- Modify: `frontend/src/lib/types.ts` (append)
- Create: `frontend/src/lib/validation/resume.ts`
- Test: `frontend/src/lib/validation/resume.test.ts`
- Create: `frontend/src/app/api/resume/upload/route.ts`
- Create: `frontend/src/app/api/resume/route.ts` (PUT, DELETE)
- Create: `frontend/src/app/api/resume/download/route.ts`

**Interfaces:**
- Consumes: `cookies` from `next/headers` (Phase 1 Task 13's pattern), `proxyToBackend` (Phase 1 Task 13), `backendFetch` (Phase 1 Task 13).
- Produces:
  - `Resume, ResumeProfile, PersonalInformation, ExperienceEntry, EducationEntry, FieldProvenance` types in `@/lib/types` — Tasks 11-13 import these.
  - `validateResumeFile(file: File): string | null` from `@/lib/validation/resume` — returns an error message, or `null` if valid.
  - Browser-reachable routes: `POST /api/resume/upload`, `PUT /api/resume`, `DELETE /api/resume`, `GET /api/resume/download` on the Next.js app.

- [ ] **Step 1: Append to frontend/src/lib/types.ts**

```typescript
export type PersonalInformation = {
  name: string | null;
  email: string | null;
  phone: string | null;
};

export type ExperienceEntry = {
  title: string;
  company: string | null;
  start_date: string | null;
  end_date: string | null;
  description: string | null;
};

export type EducationEntry = {
  degree: string;
  institution: string | null;
  start_date: string | null;
  end_date: string | null;
};

export type ResumeProfile = {
  personal_information: PersonalInformation;
  summary: string | null;
  education: EducationEntry[];
  experience: ExperienceEntry[];
  projects: string[];
  skills: Record<string, string[]>;
  certifications: string[];
  languages: string[];
  achievements: string[];
};

export type FieldProvenance = Record<string, "explicit" | "inferred" | "missing"> | null;

export type Resume = {
  original_filename: string;
  file_type: string;
  file_size_bytes: number;
  structured_profile: ResumeProfile;
  field_provenance: FieldProvenance;
  uploaded_at: string;
  updated_at: string;
};
```

- [ ] **Step 2: Write the failing test**

```typescript
// frontend/src/lib/validation/resume.test.ts
import { describe, expect, it } from "vitest";

import { MAX_FILE_SIZE_BYTES, validateResumeFile } from "./resume";

function makeFile(name: string, sizeBytes: number): File {
  return new File([new Uint8Array(sizeBytes)], name);
}

describe("validateResumeFile", () => {
  it("accepts a PDF under the size limit", () => {
    expect(validateResumeFile(makeFile("resume.pdf", 1024))).toBeNull();
  });

  it("accepts a DOCX under the size limit", () => {
    expect(validateResumeFile(makeFile("resume.docx", 1024))).toBeNull();
  });

  it("accepts a TXT under the size limit", () => {
    expect(validateResumeFile(makeFile("resume.txt", 1024))).toBeNull();
  });

  it("rejects an unsupported extension", () => {
    expect(validateResumeFile(makeFile("resume.png", 1024))).not.toBeNull();
  });

  it("rejects a file over the size limit", () => {
    expect(validateResumeFile(makeFile("resume.pdf", MAX_FILE_SIZE_BYTES + 1))).not.toBeNull();
  });

  it("is case-insensitive on extension", () => {
    expect(validateResumeFile(makeFile("RESUME.PDF", 1024))).toBeNull();
  });
});
```

- [ ] **Step 3: Run test to verify it fails**

Run (from `frontend/`): `npm run test`
Expected: FAIL — cannot find module `./resume`.

- [ ] **Step 4: Write frontend/src/lib/validation/resume.ts**

```typescript
export const MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024;
export const ACCEPTED_EXTENSIONS = [".pdf", ".docx", ".txt"];

/**
 * Client-side pre-check only, purely for fast UI feedback — the server
 * re-validates the actual file content regardless (magic-byte sniffing,
 * see backend/app/core/file_validation.py) and never trusts this.
 */
export function validateResumeFile(file: File): string | null {
  const hasAcceptedExtension = ACCEPTED_EXTENSIONS.some((ext) => file.name.toLowerCase().endsWith(ext));
  if (!hasAcceptedExtension) {
    return "Only PDF, DOCX, and TXT files are accepted.";
  }
  if (file.size > MAX_FILE_SIZE_BYTES) {
    return "File exceeds the 5MB size limit.";
  }
  return null;
}
```

- [ ] **Step 5: Run test to verify it passes**

Run (from `frontend/`): `npm run test`
Expected: PASS (all previous + 6 new)

- [ ] **Step 6: Write the upload route (multipart passthrough)**

```typescript
// frontend/src/app/api/resume/upload/route.ts
import { cookies, headers } from "next/headers";
import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

/**
 * Hand-written rather than reusing proxyToBackend/backendFetch: this
 * route forwards a multipart/form-data body, and fetch() must set that
 * Content-Type header itself (it includes a boundary token computed
 * from the FormData instance) — proxyToBackend always JSON-encodes and
 * sets Content-Type: application/json, which would corrupt the upload.
 */
export async function POST(request: NextRequest) {
  const formData = await request.formData();

  const cookieStore = await cookies();
  const cookieHeader = cookieStore
    .getAll()
    .map((c) => `${c.name}=${c.value}`)
    .join("; ");

  // Mirrors backendFetch's own X-Forwarded-For relay (lib/api.ts) — the
  // browser never reaches the backend directly, so without this every
  // upload appears to originate from the Next.js server's own IP,
  // defeating the backend's per-IP rate limiting if/when this endpoint
  // is ever rate-limited (slowapi get_ipaddr).
  const incomingHeaders = await headers();
  const forwardedFor = incomingHeaders.get("x-forwarded-for") ?? incomingHeaders.get("x-real-ip");

  const backendRes = await fetch(`${BACKEND_URL}/api/resume/upload`, {
    method: "POST",
    headers: {
      ...(cookieHeader ? { Cookie: cookieHeader } : {}),
      ...(forwardedFor ? { "X-Forwarded-For": forwardedFor } : {}),
      "X-Requested-With": "career-intel-frontend",
    },
    body: formData,
  });

  const responseBody = await backendRes.text();
  const nextRes = new NextResponse(responseBody, { status: backendRes.status });
  nextRes.headers.set("Content-Type", "application/json");
  for (const setCookie of backendRes.headers.getSetCookie()) {
    nextRes.headers.append("Set-Cookie", setCookie);
  }
  return nextRes;
}
```

- [ ] **Step 7: Write the PUT/DELETE route**

```typescript
// frontend/src/app/api/resume/route.ts
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function PUT(request: NextRequest) {
  return proxyToBackend("/api/resume", request, { csrf: true });
}

export async function DELETE(request: NextRequest) {
  return proxyToBackend("/api/resume", request, { csrf: true });
}
```

- [ ] **Step 8: Write the download route (binary passthrough)**

```typescript
// frontend/src/app/api/resume/download/route.ts
import { NextResponse } from "next/server";

import { backendFetch } from "@/lib/api";

export async function GET() {
  const backendRes = await backendFetch("/api/resume/download");

  if (!backendRes.ok) {
    const errorBody = await backendRes.text();
    return new NextResponse(errorBody, {
      status: backendRes.status,
      headers: { "Content-Type": "application/json" },
    });
  }

  const buffer = await backendRes.arrayBuffer();
  const nextRes = new NextResponse(buffer, { status: backendRes.status });
  const contentType = backendRes.headers.get("content-type");
  const contentDisposition = backendRes.headers.get("content-disposition");
  if (contentType) nextRes.headers.set("Content-Type", contentType);
  if (contentDisposition) nextRes.headers.set("Content-Disposition", contentDisposition);
  // Relay Set-Cookie too, same as every other backend-proxying route
  // (proxyToBackend, upload/route.ts) — this endpoint doesn't rotate the
  // session cookie today, but a GET route that silently drops it would
  // be a latent bug the moment one does.
  for (const setCookie of backendRes.headers.getSetCookie()) {
    nextRes.headers.append("Set-Cookie", setCookie);
  }
  return nextRes;
}
```

- [ ] **Step 9: Run `npx tsc --noEmit` and `npm run lint`**

Both must be clean.

- [ ] **Step 10: Commit**

```bash
git add frontend/src/lib/types.ts frontend/src/lib/validation/resume.ts frontend/src/lib/validation/resume.test.ts frontend/src/app/api/resume
git commit -m "feat(frontend): resume types, upload/PUT/DELETE/download proxy routes"
```

---

### Task 11: ResumeUpload component

**Files:**
- Create: `frontend/src/components/resume/ResumeUpload.tsx`

**Interfaces:**
- Consumes: `validateResumeFile` (Task 10), `POST /api/resume/upload` (Task 10), `@/components/ui/button` (Phase 1 Task 12).
- Produces: `ResumeUpload` component — Task 13's page renders this when no resume exists yet.

- [ ] **Step 1: Write frontend/src/components/resume/ResumeUpload.tsx**

```tsx
"use client";

import { UploadCloud } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { validateResumeFile } from "@/lib/validation/resume";

export function ResumeUpload() {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleFile(file: File) {
    const validationError = validateResumeFile(file);
    if (validationError) {
      setError(validationError);
      return;
    }

    setError(null);
    setUploading(true);
    try {
      const formData = new FormData();
      formData.append("file", file);
      const res = await fetch("/api/resume/upload", { method: "POST", body: formData });
      const body = await res.json();
      if (!res.ok) {
        setError(body.error?.message ?? "Upload failed");
        return;
      }
      router.refresh();
    } finally {
      setUploading(false);
    }
  }

  function handleDrop(event: React.DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files[0];
    if (file) handleFile(file);
  }

  return (
    <div
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      className={`flex flex-col items-center justify-center gap-4 rounded-xl border-2 border-dashed p-16 text-center transition-colors ${
        dragging ? "border-primary bg-primary/5" : "border-border"
      }`}
    >
      <UploadCloud className="h-10 w-10 text-muted-foreground" />
      <div>
        <p className="font-medium">Drag and drop your resume here</p>
        <p className="text-sm text-muted-foreground">PDF, DOCX, or TXT — up to 5MB</p>
      </div>
      <Button onClick={() => inputRef.current?.click()} disabled={uploading} variant="outline">
        {uploading ? "Uploading..." : "Browse files"}
      </Button>
      <input
        ref={inputRef}
        type="file"
        accept=".pdf,.docx,.txt"
        className="hidden"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) handleFile(file);
        }}
      />
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  );
}
```

- [ ] **Step 2: Run `npx tsc --noEmit` and `npm run lint`**

Both must be clean.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/resume/ResumeUpload.tsx
git commit -m "feat(frontend): ResumeUpload component"
```

---

### Task 12: ResumeEditor component

**Files:**
- Create: `frontend/src/lib/validation/resumeEditor.ts`
- Test: `frontend/src/lib/validation/resumeEditor.test.ts`
- Create: `frontend/src/components/resume/ResumeEditor.tsx`

**Interfaces:**
- Consumes: `Resume, ResumeProfile, ExperienceEntry, EducationEntry, FieldProvenance` (Task 10), `PUT /api/resume`, `GET /api/resume/download`, `DELETE /api/resume` (Task 10), `@/components/ui/{button,input,label}` (Phase 1 Task 12).
- Produces:
  - `skillsToFormText(skills: Record<string, string[]>, category: string) -> string`, `skillsFromFormText(current: Record<string, string[]>, category: string, text: string) -> Record<string, string[]>`, `listToFormText(items: string[]) -> string`, `listFromFormText(text: string) -> string[]` from `@/lib/validation/resumeEditor` — pure, testable transforms between the array/dict shapes `ResumeProfile` uses and the flat text a `<textarea>` edits.
  - `ResumeEditor` component — Task 13's page renders this when a resume exists.

- [ ] **Step 1: Write the failing test**

```typescript
// frontend/src/lib/validation/resumeEditor.test.ts
import { describe, expect, it } from "vitest";

import { listFromFormText, listToFormText, skillsFromFormText, skillsToFormText } from "./resumeEditor";

describe("skillsToFormText / skillsFromFormText", () => {
  it("joins a category's skills with commas", () => {
    const skills = { programming: ["Python", "SQL"], data: [], cloud: [], ai_ml: [], databases: [], tools: [] };
    expect(skillsToFormText(skills, "programming")).toBe("Python, SQL");
    expect(skillsToFormText(skills, "cloud")).toBe("");
  });

  it("splits comma-separated text back into a trimmed array for one category, leaving others untouched", () => {
    const current = { programming: ["Python"], data: [], cloud: ["AWS"], ai_ml: [], databases: [], tools: [] };
    const updated = skillsFromFormText(current, "programming", "Python, SQL,  Rust");
    expect(updated.programming).toEqual(["Python", "SQL", "Rust"]);
    expect(updated.cloud).toEqual(["AWS"]);
  });
});

describe("listToFormText / listFromFormText", () => {
  it("joins items with newlines", () => {
    expect(listToFormText(["First cert", "Second cert"])).toBe("First cert\nSecond cert");
  });

  it("splits newline-separated text back into a trimmed, non-empty array", () => {
    expect(listFromFormText("First cert\n\nSecond cert\n  ")).toEqual(["First cert", "Second cert"]);
  });

  it("round-trips", () => {
    const items = ["Spanish (fluent)", "French (conversational)"];
    expect(listFromFormText(listToFormText(items))).toEqual(items);
  });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run (from `frontend/`): `npm run test`
Expected: FAIL — cannot find module `./resumeEditor`.

- [ ] **Step 3: Write frontend/src/lib/validation/resumeEditor.ts**

```typescript
export function skillsToFormText(skills: Record<string, string[]>, category: string): string {
  return (skills[category] ?? []).join(", ");
}

export function skillsFromFormText(
  current: Record<string, string[]>,
  category: string,
  text: string
): Record<string, string[]> {
  const parsed = text
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
  return { ...current, [category]: parsed };
}

export function listToFormText(items: string[]): string {
  return items.join("\n");
}

export function listFromFormText(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}
```

- [ ] **Step 4: Run test to verify it passes**

Run (from `frontend/`): `npm run test`
Expected: PASS (all previous + 5 new)

- [ ] **Step 5: Write frontend/src/components/resume/ResumeEditor.tsx**

```tsx
"use client";

import { CheckCircle2, Circle, HelpCircle, Plus, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  listFromFormText,
  listToFormText,
  skillsFromFormText,
  skillsToFormText,
} from "@/lib/validation/resumeEditor";
import type { EducationEntry, ExperienceEntry, FieldProvenance, Resume, ResumeProfile } from "@/lib/types";

const SKILL_CATEGORIES: { key: string; label: string }[] = [
  { key: "programming", label: "Programming" },
  { key: "data", label: "Data" },
  { key: "cloud", label: "Cloud" },
  { key: "ai_ml", label: "AI / ML" },
  { key: "databases", label: "Databases" },
  { key: "tools", label: "Tools" },
];

function ProvenanceBadge({ status }: { status: "explicit" | "inferred" | "missing" | undefined }) {
  if (!status) return null;
  if (status === "explicit") {
    return (
      <span className="inline-flex items-center gap-1 text-xs text-emerald-600">
        <CheckCircle2 className="h-3.5 w-3.5" /> Found
      </span>
    );
  }
  if (status === "inferred") {
    return (
      <span className="inline-flex items-center gap-1 text-xs text-amber-600">
        <Circle className="h-3.5 w-3.5 fill-current" /> Inferred — please check
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
      <HelpCircle className="h-3.5 w-3.5" /> Not found — add below
    </span>
  );
}

function emptyExperience(): ExperienceEntry {
  return { title: "", company: null, start_date: null, end_date: null, description: null };
}

function emptyEducation(): EducationEntry {
  return { degree: "", institution: null, start_date: null, end_date: null };
}

export function ResumeEditor({ resume }: { resume: Resume }) {
  const router = useRouter();
  const [profile, setProfile] = useState<ResumeProfile>(resume.structured_profile);
  const [provenance] = useState<FieldProvenance>(resume.field_provenance);
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);

  async function handleSave() {
    setStatus("saving");
    const res = await fetch("/api/resume", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ structured_profile: profile }),
    });
    setStatus(res.ok ? "saved" : "error");
    if (res.ok) router.refresh();
  }

  async function handleDelete() {
    setDeleting(true);
    try {
      await fetch("/api/resume", { method: "DELETE" });
      router.refresh();
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border/60 p-4">
        <div>
          <p className="text-sm font-medium">{resume.original_filename}</p>
          <p className="text-xs text-muted-foreground">
            Uploaded {new Date(resume.uploaded_at).toLocaleDateString()}
          </p>
        </div>
        <a href="/api/resume/download" className="text-sm font-medium text-primary underline">
          Download original
        </a>
      </div>

      <section className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Personal information</h2>
          <ProvenanceBadge status={provenance?.personal_information} />
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="pi-name">Name</Label>
            <Input
              id="pi-name"
              value={profile.personal_information.name ?? ""}
              onChange={(event) =>
                setProfile((p) => ({
                  ...p,
                  personal_information: { ...p.personal_information, name: event.target.value || null },
                }))
              }
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="pi-email">Email</Label>
            <Input
              id="pi-email"
              value={profile.personal_information.email ?? ""}
              onChange={(event) =>
                setProfile((p) => ({
                  ...p,
                  personal_information: { ...p.personal_information, email: event.target.value || null },
                }))
              }
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="pi-phone">Phone</Label>
            <Input
              id="pi-phone"
              value={profile.personal_information.phone ?? ""}
              onChange={(event) =>
                setProfile((p) => ({
                  ...p,
                  personal_information: { ...p.personal_information, phone: event.target.value || null },
                }))
              }
            />
          </div>
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Summary</h2>
          <ProvenanceBadge status={provenance?.summary} />
        </div>
        <textarea
          className="min-h-24 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
          value={profile.summary ?? ""}
          onChange={(event) => setProfile((p) => ({ ...p, summary: event.target.value || null }))}
        />
      </section>

      <section className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Experience</h2>
          <ProvenanceBadge status={provenance?.experience} />
        </div>
        {profile.experience.map((entry, index) => (
          <div key={index} className="flex flex-col gap-3 rounded-lg border border-border/60 p-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Input
                placeholder="Title"
                value={entry.title}
                onChange={(event) =>
                  setProfile((p) => {
                    const experience = [...p.experience];
                    experience[index] = { ...experience[index], title: event.target.value };
                    return { ...p, experience };
                  })
                }
              />
              <Input
                placeholder="Company"
                value={entry.company ?? ""}
                onChange={(event) =>
                  setProfile((p) => {
                    const experience = [...p.experience];
                    experience[index] = { ...experience[index], company: event.target.value || null };
                    return { ...p, experience };
                  })
                }
              />
              <Input
                placeholder="Start date"
                value={entry.start_date ?? ""}
                onChange={(event) =>
                  setProfile((p) => {
                    const experience = [...p.experience];
                    experience[index] = { ...experience[index], start_date: event.target.value || null };
                    return { ...p, experience };
                  })
                }
              />
              <Input
                placeholder="End date"
                value={entry.end_date ?? ""}
                onChange={(event) =>
                  setProfile((p) => {
                    const experience = [...p.experience];
                    experience[index] = { ...experience[index], end_date: event.target.value || null };
                    return { ...p, experience };
                  })
                }
              />
            </div>
            <textarea
              className="min-h-16 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
              placeholder="Description"
              value={entry.description ?? ""}
              onChange={(event) =>
                setProfile((p) => {
                  const experience = [...p.experience];
                  experience[index] = { ...experience[index], description: event.target.value || null };
                  return { ...p, experience };
                })
              }
            />
            <Button
              variant="ghost"
              size="sm"
              className="w-fit text-destructive"
              onClick={() => setProfile((p) => ({ ...p, experience: p.experience.filter((_, i) => i !== index) }))}
            >
              <Trash2 className="h-4 w-4" /> Remove
            </Button>
          </div>
        ))}
        <Button
          variant="outline"
          size="sm"
          className="w-fit"
          onClick={() => setProfile((p) => ({ ...p, experience: [...p.experience, emptyExperience()] }))}
        >
          <Plus className="h-4 w-4" /> Add role
        </Button>
      </section>

      <section className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Education</h2>
          <ProvenanceBadge status={provenance?.education} />
        </div>
        {profile.education.map((entry, index) => (
          <div key={index} className="grid grid-cols-1 gap-3 rounded-lg border border-border/60 p-4 sm:grid-cols-2">
            <Input
              placeholder="Degree"
              value={entry.degree}
              onChange={(event) =>
                setProfile((p) => {
                  const education = [...p.education];
                  education[index] = { ...education[index], degree: event.target.value };
                  return { ...p, education };
                })
              }
            />
            <Input
              placeholder="Institution"
              value={entry.institution ?? ""}
              onChange={(event) =>
                setProfile((p) => {
                  const education = [...p.education];
                  education[index] = { ...education[index], institution: event.target.value || null };
                  return { ...p, education };
                })
              }
            />
            <Input
              placeholder="Start date"
              value={entry.start_date ?? ""}
              onChange={(event) =>
                setProfile((p) => {
                  const education = [...p.education];
                  education[index] = { ...education[index], start_date: event.target.value || null };
                  return { ...p, education };
                })
              }
            />
            <Input
              placeholder="End date"
              value={entry.end_date ?? ""}
              onChange={(event) =>
                setProfile((p) => {
                  const education = [...p.education];
                  education[index] = { ...education[index], end_date: event.target.value || null };
                  return { ...p, education };
                })
              }
            />
            <Button
              variant="ghost"
              size="sm"
              className="w-fit text-destructive sm:col-span-2"
              onClick={() => setProfile((p) => ({ ...p, education: p.education.filter((_, i) => i !== index) }))}
            >
              <Trash2 className="h-4 w-4" /> Remove
            </Button>
          </div>
        ))}
        <Button
          variant="outline"
          size="sm"
          className="w-fit"
          onClick={() => setProfile((p) => ({ ...p, education: [...p.education, emptyEducation()] }))}
        >
          <Plus className="h-4 w-4" /> Add education
        </Button>
      </section>

      <section className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Skills</h2>
          <ProvenanceBadge status={provenance?.skills} />
        </div>
        <p className="text-sm text-muted-foreground">Comma-separated, grouped by category.</p>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {SKILL_CATEGORIES.map(({ key, label }) => (
            <div key={key} className="flex flex-col gap-1.5">
              <Label htmlFor={`skill-${key}`}>{label}</Label>
              <Input
                id={`skill-${key}`}
                value={skillsToFormText(profile.skills, key)}
                onChange={(event) =>
                  setProfile((p) => ({ ...p, skills: skillsFromFormText(p.skills, key, event.target.value) }))
                }
              />
            </div>
          ))}
        </div>
      </section>

      {(
        [
          ["projects", "Projects", profile.projects],
          ["certifications", "Certifications", profile.certifications],
          ["languages", "Languages", profile.languages],
          ["achievements", "Achievements", profile.achievements],
        ] as const
      ).map(([key, label, items]) => (
        <section key={key} className="flex flex-col gap-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-medium">{label}</h2>
            <ProvenanceBadge status={provenance?.[key]} />
          </div>
          <p className="text-sm text-muted-foreground">One per line.</p>
          <textarea
            className="min-h-20 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
            value={listToFormText(items)}
            onChange={(event) =>
              setProfile((p) => ({ ...p, [key]: listFromFormText(event.target.value) }))
            }
          />
        </section>
      ))}

      <div className="flex items-center gap-3 border-t border-border/60 pt-6">
        <Button onClick={handleSave} disabled={status === "saving"}>
          {status === "saving" ? "Saving..." : "Save changes"}
        </Button>
        {status === "saved" && <p className="text-sm text-muted-foreground">Saved.</p>}
        {status === "error" && <p className="text-sm text-destructive">Couldn&apos;t save — try again.</p>}
      </div>

      <div className="flex flex-col gap-3 rounded-lg border border-destructive/30 p-6">
        <h2 className="text-lg font-medium text-destructive">Delete resume</h2>
        <p className="text-sm text-muted-foreground">
          Removes your uploaded resume and everything extracted from it.
        </p>
        {!confirmingDelete ? (
          <Button variant="destructive" className="w-fit" onClick={() => setConfirmingDelete(true)}>
            Delete resume
          </Button>
        ) : (
          <div className="flex gap-3">
            <Button variant="destructive" onClick={handleDelete} disabled={deleting}>
              {deleting ? "Deleting..." : "Yes, delete my resume"}
            </Button>
            <Button variant="outline" onClick={() => setConfirmingDelete(false)} disabled={deleting}>
              Cancel
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}
```

Note: the delete-account two-step confirm from Phase 1 (`DeleteAccountSection.tsx`) avoids a native `confirm()` dialog — this component follows the exact same inline pattern for the same reason.

- [ ] **Step 6: Run `npx tsc --noEmit` and `npm run lint`**

Both must be clean.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/lib/validation/resumeEditor.ts frontend/src/lib/validation/resumeEditor.test.ts frontend/src/components/resume/ResumeEditor.tsx
git commit -m "feat(frontend): ResumeEditor component"
```

---

### Task 13: Resume page + enable Sidebar "My Resume" + wire Dashboard resume status

**Files:**
- Create: `frontend/src/app/(app)/resume/page.tsx`
- Modify: `frontend/src/components/layout/Sidebar.tsx`
- Modify: `frontend/src/app/(app)/dashboard/page.tsx`
- Modify: `frontend/src/components/dashboard/DashboardContent.tsx`

**Interfaces:**
- Consumes: `serverGet<Resume>` (Task 10), `ResumeUpload` (Task 11), `ResumeEditor` (Task 12).
- Produces: `/resume` page. Sidebar's "My Resume" item becomes a live link. Dashboard's resume-status card reflects real data.

**Note on Sidebar/DashboardContent:** these two files were restyled during the post-Phase-1 UI redesign pass (violet theme, icons, motion) — this task's diffs must land on top of that redesign, not revert it. Read both files in full before editing; the exact current structure (e.g. whether `DashboardContent` receives props or fetches its own data, the exact shape of `NAV_ITEMS`) may differ in small ways from how it read immediately after Phase 1. Preserve the existing icon/motion/styling conventions in whatever you touch — only change the specific behavior described below.

- [ ] **Step 1: Write frontend/src/app/(app)/resume/page.tsx**

```tsx
import { ResumeEditor } from "@/components/resume/ResumeEditor";
import { ResumeUpload } from "@/components/resume/ResumeUpload";
import { serverGet } from "@/lib/api";
import type { Resume } from "@/lib/types";

export default async function ResumePage() {
  const { body } = await serverGet<Resume>("/api/resume");

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="mb-8 text-2xl font-semibold">My Resume</h1>
      {body.data ? <ResumeEditor resume={body.data} /> : <ResumeUpload />}
    </main>
  );
}
```

- [ ] **Step 2: Enable "My Resume" in the Sidebar**

Read `frontend/src/components/layout/Sidebar.tsx`. Find the nav item entry for "My Resume" (currently `enabled: false`, matching the "Coming soon" tooltip pattern for unbuilt features). Change its `enabled` value to `true` — its `href` should already be `/resume` (set in Phase 1 Task 16 and never changed since). Do not modify any other nav item, and do not change the icon/styling conventions the redesign established for enabled vs. disabled items.

- [ ] **Step 3: Wire real resume status into the Dashboard**

Read `frontend/src/app/(app)/dashboard/page.tsx` and `frontend/src/components/dashboard/DashboardContent.tsx` together first — the page is a server component that fetches data and passes it to the client component, which renders the cards.

In `dashboard/page.tsx`, add a second fetch alongside the existing `serverGet<User>("/api/auth/me")` call:

```typescript
import type { Resume } from "@/lib/types";
// ... alongside the existing User import

const { body: resumeBody } = await serverGet<Resume>("/api/resume");
```

Pass `resume={resumeBody.data}` as a new prop into `DashboardContent` alongside whatever props it already receives.

In `DashboardContent.tsx`, accept the new `resume: Resume | null` prop and replace the resume-status card's hardcoded content:
- If `resume` is `null`: keep the current empty-state text ("No resume uploaded yet") — no change needed for this branch.
- If `resume` is not `null`: show `resume.original_filename` and how recently it was uploaded (e.g. `new Date(resume.updated_at).toLocaleDateString()`), matching the card's existing icon/typography style.

Change the "Upload Resume" button from its current `disabled` state to a real link to `/resume` (use the same `<Button asChild><Link href="/resume">Upload Resume</Link></Button>` pattern the "Complete Career Profile" button already uses elsewhere on this page) — it no longer needs the `title="Coming soon"` tooltip since the feature now exists.

- [ ] **Step 4: Run `npx tsc --noEmit` and `npm run lint`**

Both must be clean.

- [ ] **Step 5: Run `npm run build`**

Must succeed.

- [ ] **Step 6: Manual verification**

With both servers running (`alembic upgrade head` first if needed), log in, visit `/resume` — confirm the upload dropzone renders. Upload a real PDF or DOCX resume — confirm it redirects/refreshes into the editor view with fields populated (however roughly) and provenance badges showing. Edit a field, save, reload the page — confirm the edit persisted and `field_provenance` is now absent (edited fields no longer show a badge). Click "Download original" — confirm the original file downloads correctly. Visit `/dashboard` — confirm the resume-status card now shows the real filename instead of the empty state, and the "Upload Resume" button is a live link. Delete the resume via the two-step confirm — confirm `/resume` returns to the upload dropzone and the dashboard card reverts to its empty state.

- [ ] **Step 7: Commit**

```bash
git add "frontend/src/app/(app)/resume" frontend/src/components/layout/Sidebar.tsx "frontend/src/app/(app)/dashboard/page.tsx" frontend/src/components/dashboard/DashboardContent.tsx
git commit -m "feat(frontend): resume page, sidebar link, dashboard resume status"
```

---

## Final Verification

- [ ] **Backend:** from `backend/`, run `pytest -v` — expect 95+ tests passing, 0 failing.
- [ ] **Frontend:** from `frontend/`, run `npm run test` — expect 27+ tests passing, 0 failing.
- [ ] **Frontend build:** from `frontend/`, run `npm run build` — expect a successful production build with no type errors.
- [ ] **End-to-end manual walkthrough:** with both servers running, in a fresh browser profile: log in → visit `/resume` → upload a real PDF resume → confirm the editor shows extracted fields with provenance badges → edit and save a field → reload and confirm persistence → download the original file → confirm the dashboard reflects the upload → delete the resume → confirm both `/resume` and the dashboard return to their empty states.
