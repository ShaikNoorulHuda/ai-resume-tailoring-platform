# AI Career Intelligence Platform — Phase 2, Spec 1: Resume Upload, Parsing & Editor

Design spec. Status: approved by user 2026-08-31.

## 1. Scope

Phase 2 ("Resume Engine" in the master prompt) is itself multiple independent
subsystems — too large for one spec, same reasoning that split Phase 1 into
21 tasks. It decomposes into four specs, each its own spec → plan →
implementation cycle:

1. **Resume upload, parsing & editor** (this spec)
2. JD input + `LLMProvider` abstraction (first real LLM integration)
3. Resume-JD matching + ATS scoring
4. AI resume tailoring + PDF generation + versioning

This spec covers only #1: a user can upload a master resume (PDF/DOCX/TXT),
the platform extracts a structured profile from it using a **deterministic,
heuristic parser** (no LLM call, no API key required for this spec), and the
user reviews/corrects that profile in an editor. Every extracted field is
tagged `explicit`, `inferred`, or `missing` per the master prompt's
anti-hallucination requirement (section 8) — this parser is a "good first
draft" tool; the editor is load-bearing, not optional polish. Spec 2 can
later add an LLM-assisted extraction path alongside this one without
changing the `structured_profile`/`field_provenance` shape.

Out of scope for this spec (later specs): JD analysis, resume-JD matching,
AI-tailored resume generation, PDF output, resume versioning, an S3 storage
backend (the `StorageProvider` interface is built now; only `LocalStorage`
is implemented).

## 2. Architecture

```
backend/
  app/
    core/
      storage.py             StorageProvider interface + LocalStorage impl
    services/
      resume_parser/
        extract_text.py      PDF/DOCX/TXT -> raw text (pypdf, python-docx)
        structure.py         raw text -> structured profile + provenance
    models/
      resume.py               Resume model
    schemas/
      resume.py               request/response schemas
    api/
      resume.py               upload / get / update / delete / download routes
  uploads/                    local file storage, gitignored, never publicly served

frontend/src/
  app/(app)/resume/page.tsx             My Resume page
  components/resume/
    ResumeUpload.tsx           drag-and-drop upload
    ResumeEditor.tsx           structured-field editor with provenance badges
```

`uploads/` is accessed only through `GET /api/resume/download` (ownership-
checked, same pattern as `/api/profile`) — never mounted as a static route,
per the master prompt's "files must not become publicly accessible by
default" constraint (section 35).

## 3. Database schema

```
resumes                        (one master resume per user — a new upload replaces it)
  id String(36) pk,
  user_id String(36) FK -> users.id, unique, not null,
  original_filename String(255), not null,
  storage_path String(500), not null,
  file_type String(10), not null,       # "pdf" | "docx" | "txt"
  file_size_bytes Integer, not null,
  raw_text Text, nullable,              # full extracted plain text; feeds Spec 2's LLM path later
  structured_profile JSON, nullable,    # {personal_information, summary, education, experience,
                                         #  projects, skills, certifications, languages, achievements}
  field_provenance JSON, nullable,      # {"experience": "explicit", "certifications": "missing", ...}
                                         # null once the user has saved an edit (profile is
                                         # user-confirmed at that point, the distinction is moot)
  uploaded_at DateTime, not null,
  updated_at DateTime, not null (bumped on every PUT)
```

Postgres-portable per the established Phase 1 convention: `JSON` not
`JSONB`, no native `ARRAY`, `String(n)` with explicit lengths everywhere
(folding in the Phase-1 final-review finding that schemas need `max_length`
audited before Postgres sees them, rather than deferring it again), UUIDs
as `String(36)`.

`structured_profile`'s shape, when present:

```json
{
  "personal_information": { "name": null, "email": null, "phone": null },
  "summary": null,
  "education": [],
  "experience": [],
  "projects": [],
  "skills": { "programming": [], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": [] },
  "certifications": [],
  "languages": [],
  "achievements": []
}
```

`field_provenance`'s keys match `structured_profile`'s top-level keys, one
of `"explicit" | "inferred" | "missing"` each.

## 4. Parsing pipeline

`extract_text.py`:
- PDF: `pypdf.PdfReader`, concatenate all page texts.
- DOCX: `python-docx`'s `Document`, concatenate paragraph and table cell texts.
- TXT: read as UTF-8.

`structure.py` — line-based heuristics over the raw text:
- **Section headers**: a standalone line matching (case-insensitively) one
  of a fixed keyword set — `EXPERIENCE`/`WORK EXPERIENCE`/`EMPLOYMENT`,
  `EDUCATION`, `SKILLS`/`TECHNICAL SKILLS`, `PROJECTS`, `CERTIFICATIONS`,
  `SUMMARY`/`PROFILE`/`OBJECTIVE`, `LANGUAGES`, `ACHIEVEMENTS`/`AWARDS` —
  marks the start of that section; the next matched header (or end of
  document) marks its end.
- **Personal information**: `name` = first non-blank line before any
  section header. `email`/`phone` via regex over the whole raw text (not
  scoped to a section, since these usually sit in a header block).
- **Experience**: within the Experience section, split into entries on
  blank-line or date-range-pattern boundaries (`\b(Jan|Feb|...|\d{1,2})
  [/\s]?\d{4}\s*[-–to]+\s*(Present|\w+\s*\d{4})\b`); attempt
  company/title/dates extraction per entry via regex — best-effort, not
  guaranteed correct.
- **Skills**: within the Skills section, split on commas/bullets/newlines
  into a flat list. Reliable category assignment (programming vs. cloud vs.
  databases, etc.) is not achievable heuristically — every extracted skill
  lands in `skills.tools`, and `skills`'s provenance is `inferred` whenever
  any were found (never `explicit`), signaling to the UI that
  re-categorization is expected.
- **Education / projects / certifications / languages / achievements**:
  each section, if its header is found, has its raw block split into
  entries on blank-line boundaries with minimal structure (title/description
  pairs where detectable); otherwise the field stays `missing`.

Provenance assignment per top-level field:
- `explicit`: section header found and at least one entry/value was parsed
  from it (or, for personal info, the specific email/phone regex matched).
- `inferred`: content exists but boundaries/categorization were guessed
  (applies to `skills` whenever populated, and to `experience`/`education`
  entries where the entry-splitting heuristic had to guess a boundary).
- `missing`: no matching section header found anywhere in the document (or,
  for personal info, the specific regex found nothing).

## 5. API endpoints

```
POST   /api/resume/upload     multipart/form-data, CSRF-protected.
                               Validates file (see Security), extracts text,
                               runs the heuristic structurer, stores the file
                               via StorageProvider, upserts the resumes row
                               (deletes the previous file from storage first
                               if one existed — one resume per user).
                               Returns {"data": {resume metadata + structured_profile
                               + field_provenance}, "error": None}.

GET    /api/resume            Returns the current user's resume (metadata +
                               structured_profile + field_provenance), or
                               {"data": null, "error": None} if none exists
                               (200, not 404 — an empty state is not an error,
                               matching the /api/profile precedent).

PUT    /api/resume            CSRF-protected. Body: the user-edited
                               structured_profile (same shape as above).
                               Overwrites structured_profile, sets
                               field_provenance to null, bumps updated_at.
                               404 if no resume exists yet for this user
                               (nothing to edit — upload comes first).

DELETE /api/resume            CSRF-protected. Deletes the DB row and the
                               stored file. Idempotent-safe: 404 if none
                               exists.

GET    /api/resume/download   Streams the original uploaded file back,
                               Content-Disposition: attachment, using
                               original_filename. Ownership-checked via
                               current_user — no path or id is ever
                               accepted from the client, exactly the
                               ownership pattern /api/profile already
                               established. 404 if no resume exists.
```

Response envelope, error handling, and the `raise HTTPException(...)`
convention (never a hand-rolled envelope) all follow the pattern already
established across every Phase 1 endpoint. `require_csrf_header` gates
upload/PUT/DELETE exactly as it gates `PUT /api/profile`.

## 6. Frontend

`frontend/src/app/(app)/resume/page.tsx` (server component): calls
`serverGet<Resume | null>("/api/resume")`. If `null`, renders
`ResumeUpload`; otherwise renders `ResumeEditor` seeded with the fetched
data.

`ResumeUpload.tsx` (client): drag-and-drop zone plus a click-to-browse
fallback, client-side pre-check of file type/size (matching the server's
rules, purely for fast feedback — the server re-validates regardless, never
trusts the client) before `POST`-ing via a new
`frontend/src/app/api/resume/upload/route.ts` proxy route
(`proxyToBackend("/api/resume/upload", request, { csrf: true })`, forwarding
the multipart body — same pattern as every existing proxy route, just with
a non-JSON body).

`ResumeEditor.tsx` (client): sections mirroring `structured_profile`'s
top-level keys, each field/section rendered with a small provenance badge
(explicit = check icon, inferred = dot, missing = empty state with a "add
this" prompt) using the icon conventions already established in the Phase
1 UI redesign (`lucide-react`, violet accent). Editable text
inputs/textareas for scalar fields; a repeatable entry list UI for
`experience`/`education`/`projects` (add/remove/edit entry). "Save"
(`PUT`), "Download original" (links to `/api/resume/download`), and
"Delete resume" (inline two-step confirm — no native `confirm()`, same
component pattern as `DeleteAccountSection.tsx`) actions.

Sidebar's "My Resume" nav item (currently disabled with a "Coming soon"
tooltip) becomes a live link to `/resume`. Dashboard's "Resume status" card
(currently hardcoded "No resume uploaded yet") and the "Upload Resume" CTA
(currently `disabled`) both start reflecting real state — fetched the same
way the profile-completeness card already fetches `/api/auth/me`.

## 7. Security

- File type allowlist enforced by **magic-byte sniffing**, not by trusting
  the client-supplied MIME type or file extension (a `.pdf`-named file with
  a spoofed MIME type must still be rejected if its actual content isn't a
  PDF).
- 5 MB size cap, enforced server-side (reject before fully buffering when
  possible; FastAPI/Starlette's upload handling streams to a temp file, so
  check `Content-Length` first, and re-check actual bytes read as a
  backstop).
- Stored files are never publicly served — `uploads/` is not a static
  mount; the only read path is `/api/resume/download`, gated by
  `get_current_user` and filtered to `current_user.id`'s own resume, never
  a client-supplied id or path.
- CSRF (`X-Requested-With: career-intel-frontend`) required on
  upload/PUT/DELETE, matching every other mutating endpoint.
- Old file is deleted from disk when a new upload replaces it (no orphaned
  files accumulating on disk tied to a resume row that no longer references
  them).

## 8. Testing

Backend (pytest, real DB + real temporary files, no mocks): upload success
for each of PDF/DOCX/TXT; upload rejects a wrong/spoofed file type and an
oversized file; re-upload deletes the previous stored file from disk; `GET`
returns the empty state (`data: null`) when no resume exists yet; `PUT`
updates `structured_profile` and clears `field_provenance` to null; `PUT`
404s when no resume exists; `DELETE` removes both the DB row and the file
from disk; `DELETE` 404s when none exists; `GET /download` is
ownership-isolated (user B gets 404, not user A's file, when requesting
without ever passing an id — there's no id to pass, this proves the
isolation is structural, not merely tested).

Frontend: Vitest for the client-side pre-upload validation function (pure,
testable in isolation); manual verification against live servers for the
actual upload → parse → editor → save → download → delete flow, following
the Phase 1 precedent of manual verification for UI flows plus automated
tests for pure logic.
