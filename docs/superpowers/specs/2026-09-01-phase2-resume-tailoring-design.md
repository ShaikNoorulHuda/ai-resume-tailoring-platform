# AI Career Intelligence Platform — Phase 2, Spec 4: AI Resume Tailoring, PDF Generation & Versioning

Design spec. Status: approved by user 2026-09-01.

## 1. Scope

Phase 2 ("Resume Engine")'s fourth and final spec (see Spec 1's design doc
for the 4-spec decomposition). Covers master-prompt §12 (AI Resume
Tailoring Engine), §13 (ATS Optimization, reused from Spec 3), §14 (Resume
Preview), §15 (Resume Versioning), §16 (PDF Generation), and the relevant
slice of §50 (Resume Quality Check — also reused from Spec 3).

**A. AI resume tailoring** (LLM, one call per generation) — rewrites the
user's base resume for a specific JD: summary, experience/project bullet
wording, and skill selection/ordering. Structural facts (employer names,
job titles, dates, degrees, institutions) are never sent to the LLM as
editable content — they're copied verbatim from the source resume and the
result is validated against the source afterward. See §3.

**B. Resume versioning** — every successful tailor is saved immediately as
a new version (v1, v2, v3...) scoped to the JD it was generated for.
Versions are immutable (no edit); "Regenerate" always creates the next
version. View, download PDF, delete, and pairwise compare — no manual
field editing, no "duplicate" (both dropped as YAGNI per user decision:
without editing, a duplicate is byte-identical to its source and useless).

**C. PDF generation** — one ATS-friendly template (`ClassicAtsTemplate`)
via `fpdf2` (already a backend dependency), behind a small template-engine
abstraction so a second template is a new class + a registry entry, not a
rework. Generated synchronously right after a version is created and
stored via the existing `StorageProvider` — no background queue this spec
(YAGNI; fpdf2 rendering is fast enough that async buys nothing yet).

**D. Scoring** — every version gets an ATS score and a match score at
creation time, computed by directly calling Spec 3's existing
`compute_ats_score()` and `compute_match()` against the tailored
`structured_profile`. Zero new scoring logic.

Out of scope for this spec: manual editing of a tailored version (view/
regenerate/delete/compare only — confirmed with user), duplicating a
version, a full text diff between versions (compare shows scores/
categories/keyword deltas, not resume text side by side), a second PDF
template, async/background PDF generation, admin-configurable tailoring
prompts, cover-letter generation (§52, future module), resume A/B testing
(§52, future module).

## 2. Data Model

New table, one row per generated tailored resume:

```python
class ResumeVersion(Base):
    __tablename__ = "resume_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    job_description_id: Mapped[str] = mapped_column(String(36), ForeignKey("job_descriptions.id"), nullable=False, index=True)

    version_number: Mapped[int] = mapped_column(Integer, nullable=False)  # 1, 2, 3... scoped per (user, job_description_id)
    structured_profile: Mapped[dict] = mapped_column(JSON, nullable=False)  # tailored profile, same shape as Resume.structured_profile
    ats_score: Mapped[dict] = mapped_column(JSON, nullable=False)   # compute_ats_score() output, frozen at creation
    match_result: Mapped[dict] = mapped_column(JSON, nullable=False)  # compute_match() output, frozen at creation
    pdf_storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
```

Migration `0005_resume_versions`. `version_number` is computed at creation
time as `1 + count of existing versions for this (user_id, job_description_id)`
— no unique constraint needed since it's a display/ordering convenience,
not an identity; `id` is the real primary key every route addresses.

Scores are **frozen at generation time**, not recomputed live (unlike
Spec 3's match/ATS routes, which are always-fresh because they're free and
instant against the *current* base resume). A version's tailored profile
never changes after creation, so recomputation would only matter if the
JD's cached `analysis` changes — which only happens via an explicit
`?force=true` re-analyze, an edge case not worth live-recomputing for.

No FK-cascade surprises: deleting a `JobDescription` or a `Resume` is not
otherwise possible today (no delete-resume route exists yet — Spec 1 only
built upload/replace), so an orphaned-version scenario doesn't currently
arise; deleting a `JobDescription` does exist (Spec 2) and should cascade-
delete its versions (and their stored PDFs) — handled explicitly in the
delete route rather than a DB-level `ON DELETE CASCADE`, matching this
codebase's existing style of explicit ownership/cleanup logic in the route
layer rather than DB-level cascade rules.

## 3. Tailoring Engine & Anti-Fabrication

New module `backend/app/core/tailoring.py`. Mirrors `jd_analysis.py`'s
LLM-call shape but with a second, pure-Python validation pass — the
highest-risk part of this spec, since master-prompt §49 treats resume
fabrication as the most serious failure mode in the whole product.

**Locked vs. rewritable fields:**

| Locked — copied verbatim from source, never sent to the LLM as editable | Rewritable — LLM may change |
|---|---|
| `personal_information` (name/email/phone) | `summary` text |
| Each `experience[]` entry's `company`/`title`/`start_date`/`end_date` | Each `experience[]` entry's `description` text |
| Each `education[]` entry's `degree`/`institution`/`start_date`/`end_date` | Each `projects[]` entry's `description` text |
| `certifications`, `languages`, `achievements` (unchanged, as given) | `skills.*` — selection + ordering **only from strings already present in the source profile's skills**, no new strings |

The LLM may also reorder `experience`/`education`/`projects` entries and
**omit** an entry entirely (§12 explicitly allows "remove irrelevant
information") — but every entry present in its output must match a source
entry on locked fields exactly (by index reference, not free-text
company/title the LLM could subtly reword).

**Prompt shape**: system prompt states the anti-fabrication rules
explicitly (same discipline as `jd_analysis.py`'s SYSTEM_PROMPT) and the
exact JSON contract expected back. The user turn contains only:
`jd_analysis` (the cached `JobDescription.analysis`), and for each
experience/project entry an **index + its rewritable text only** (never
the locked fields) — the LLM literally cannot see company/title/dates as
something to rephrase, because they're never in the prompt. It returns:

```json
{
  "summary": "...",
  "experience_order": [2, 0],
  "experience_descriptions": {"0": "...", "2": "..."},
  "projects_order": [0],
  "projects_descriptions": {"0": "..."},
  "skills": {"programming": ["python", "..."], "cloud": ["..."], "...": []}
}
```

(indices refer to positions in the *source* profile's arrays. `*_order`
does double duty as both selection and ordering — an index simply absent
from the list is the omit case; no separate include/exclude field, one
list encodes both.)

**`_merge(source_profile, llm_output) -> dict`** — pure function,
reassembles a full `structured_profile`-shaped dict: rewritable fields
from `llm_output`, everything else (locked fields, `personal_information`,
`certifications`, `languages`, `achievements`) copied verbatim from
`source_profile`. An entry whose index is absent from `experience_order`/
`projects_order` is dropped from the output profile. Missing/empty
`*_order` (source had no entries in that array) defaults to `[]`.

**`validate_no_fabrication(tailored: dict, source: dict) -> list[str]`** —
pure function, zero FastAPI/SQLAlchemy/LLM imports (same discipline as
`matching.py`/`ats_score.py`), the safety net if the LLM ignores
instructions or `_merge` has a bug:
- Every experience/education entry's locked fields in `tailored` exist
  verbatim in `source`'s corresponding entry.
- Every string in `tailored["skills"][category]` exists somewhere in
  `source["skills"]` (any category — the LLM may recategorize, e.g. move
  a tool from `tools` to `cloud`, but may not invent a new skill string).
- `personal_information`, `certifications`, `languages`, `achievements`
  are byte-identical to `source`.

Returns a list of violation strings (empty = clean). Any violation → the
route raises `HTTPException(502, ...)` (same pattern as
`jd_analysis.py`'s `JdAnalysisError` → 502), **no version row is created**,
no PDF is generated. No retry loop this spec (YAGNI, same stance Spec 3
took for JD analysis parse failures).

**`generate_tailored_profile(llm, resume_profile, jd_analysis) -> dict`** —
orchestrates: build prompt → `llm.complete()` → parse JSON (same
fence-stripping as `jd_analysis.py`) → `_merge` → `validate_no_fabrication`
→ raise or return the merged profile.

## 4. Scoring & PDF (reuse + new rendering)

Once `generate_tailored_profile` returns a clean merged profile, the route
calls, directly, no new logic:

```python
ats_score = compute_ats_score(tailored_profile)
match_result = compute_match(tailored_profile, jd.analysis)
```

**PDF rendering** — `backend/app/pdf/`:

```python
# app/pdf/base.py
class ResumeTemplate(ABC):
    @abstractmethod
    def render(self, profile: dict) -> bytes: ...

# app/pdf/classic_ats.py
class ClassicAtsTemplate(ResumeTemplate):
    """Single-column, standard section headings (Summary / Experience /
    Education / Skills / Projects / Certifications), fpdf2-based —
    selectable text (not rasterized), no tables/multi-column/graphics,
    per §13's ATS-safety list. Page breaks between sections only, never
    mid-bullet."""

TEMPLATES: dict[str, ResumeTemplate] = {"classic_ats": ClassicAtsTemplate()}
```

Rendered immediately after scoring (still inside the same request), bytes
handed to the existing `StorageProvider.save(content, "pdf")`, the
returned `storage_path` saved on the `ResumeVersion` row. A render failure
(should be rare — `ClassicAtsTemplate` only ever sees the same
`structured_profile` shape the rest of the app already validates) also
raises 502 and rolls back the version — a version is only ever created
with a working PDF behind it, never a "score exists but no PDF" partial
state.

## 5. API Routes

New `backend/app/api/resume_versions.py`. Same conventions as every
existing route: envelope `{"data": ..., "error": ...}`, ownership derived
from `current_user.id` filtered in-query (shared `_get_owned_version`
helper, same pattern Spec 3's final review established for
`job_descriptions.py`), CSRF on the one mutating route, rate limit on the
LLM-calling route applied from the start (Spec 3 had to add this
after-the-fact in its final review — baking it in this time):

```
POST   /api/job-descriptions/{id}/tailor
    @limiter.limit("10/minute"), CSRF required.
    404 if job description not found/not owned. 404 "Upload a resume
    first" if no resume. If jd.analysis is None, analyzes it first
    (same implicit-analyze pattern Spec 3's MatchPanel uses client-side,
    done server-side here since tailoring always needs it) — one route,
    one round trip. Runs generate_tailored_profile → compute_ats_score →
    compute_match → render PDF → creates ResumeVersion. Returns the new
    version's full detail.

GET    /api/job-descriptions/{id}/versions
    List this JD's versions, newest first. Ownership via the JD.

GET    /api/resume-versions
    ALL of the current user's versions across every JD (for the global
    "Resume Tailor" page) — includes each version's JD title/company for
    display without N+1 lookups (one joined query).

GET    /api/resume-versions/{id}
    One version's full detail (structured_profile, ats_score, match_result).

DELETE /api/resume-versions/{id}
    Deletes the row and its stored PDF (StorageProvider.delete —
    idempotent, matches the existing delete-resume-file pattern).

GET    /api/resume-versions/{id}/pdf
    Streams the stored PDF (StorageProvider.read), Content-Type
    application/pdf, Content-Disposition attachment with a filename
    derived from the JD title + version number.

GET    /api/resume-versions/compare?a={id}&b={id}
    Both versions' scores/categories, ownership-checked on both
    independently (a and b could theoretically be for different JDs).
    Returns {"a": {...summary...}, "b": {...summary...}} — no full-text
    diff (confirmed out of scope).
```

## 6. Frontend

**Types** (append to `lib/types.ts`):
```typescript
export type ResumeVersionSummary = {
  id: string; job_description_id: string; job_title: string;
  version_number: number; overall_score: number; ats_score: number;
  created_at: string;
};
export type ResumeVersionDetail = ResumeVersionSummary & {
  structured_profile: StructuredProfile; // same type Spec 1 already defined
  match_result: MatchResult;             // Spec 3's existing type
  ats_result: AtsScoreResult;            // Spec 3's existing type
};
export type VersionComparison = { a: ResumeVersionDetail; b: ResumeVersionDetail };
```

**Proxy routes**: `POST /api/job-descriptions/[id]/tailor` (csrf),
`GET /api/job-descriptions/[id]/versions`, `GET /api/resume-versions`,
`GET /api/resume-versions/[id]`, `DELETE /api/resume-versions/[id]`,
`GET /api/resume-versions/[id]/pdf` (streams through, doesn't parse as
JSON), `GET /api/resume-versions/compare` — same `proxyToBackend`
pattern throughout.

**JD detail page** (existing, Spec 3): new `TailoredVersionsPanel` below
the existing `MatchPanel`. "Tailor Resume" button (disabled if no resume,
same pattern as `MatchPanel`'s buttons) → calls `/tailor` → on success,
prepends the new version to a list already on the page: each row shows
`v{n}`, overall score, ATS score, "Download PDF", "Delete" (confirm
first), and a checkbox to select for "Compare" (enabled once 2 are
checked). "Regenerate" is the same "Tailor Resume" button, worded
differently once at least one version exists.

**New nav item "Resume Tailor"** (§62) → `/resume-tailor` page: every
version across every JD, grouped or sortable by JD, reusing the same
version-row component as the JD-page panel. Empty state: "Tailor a
resume from any job description's page to see it here."

**Compare view**: side-by-side card per version (score, category bars,
ATS issues) — no full resume text, confirmed scope.

## 7. Testing

- `tailoring.py`'s `_merge` and `validate_no_fabrication` are pure
  functions — the bulk of this spec's real coverage, no mocking needed.
  Adversarial cases specifically: LLM output claims a company not in
  source, changes a date, invents a skill string not present anywhere in
  source skills, omits a `personal_information` field, reorders correctly
  without violation. `generate_tailored_profile`'s orchestration tested
  with a fake `LLMProvider` (same pattern as `jd_analysis.py`'s tests).
- PDF rendering: assert non-empty valid PDF bytes (`pypdf` can read the
  page count back, already a dependency) for a full profile and a
  minimal/near-empty one — not pixel-level content assertions.
- Routes: ownership, CSRF, rate limit, 404 cases (no resume, JD not
  found, JD not owned), the implicit-analyze-if-missing path, delete
  cascading to the stored PDF, compare with cross-JD version ids — same
  `TestClient` + real DB session + fake-LLM-provider-override pattern as
  Specs 2-3.
- One skip-if-no-key real integration test (same pattern as Spec 2/3)
  proving an actual Anthropic call produces a valid, fabrication-clean
  tailored profile end to end.

## 8. Out of Scope Summary (recap)

Manual editing of a tailored version, duplicating a version, full
text-diff compare, a second PDF template, async/background PDF
generation, admin-configurable tailoring prompts or weights, cover
letters, resume A/B testing, multiple base resumes per user (still
one-per-user per Spec 1), live-recomputing a version's frozen scores if
the JD's analysis later changes.
