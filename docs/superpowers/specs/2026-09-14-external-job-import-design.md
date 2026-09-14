# External Job Excel/CSV Import + Career Intelligence Pipeline — Design

A candidate should be able to import jobs discovered anywhere (Claude, LinkedIn, a company site, a recruiter, manual research) via Excel/CSV and have them enter the exact same canonical `Job` model, matching engine, tailoring engine, and TruthGuard validation that native (Adzuna) jobs already go through. No second scoring engine, no fabricated data, no cross-user leakage.

Five phases, all in this one design/plan cycle:
1. Import core (upload → column mapping → normalize → canonical `Job` rows → dedup)
2. Bulk operations (analyze-all / tailor-bulk, background + progress + retry)
3. Application tracking + priority scoring
4. Dashboard/export surface
5. Target-career-fit scoring + the mandatory consistency/contrast tests

## The core tension this design resolves

The existing `jobs` table is global/shared — native provider jobs are visible to every user, `JobState` is the per-user save/hide layer on top (see `app/models/job.py`, `app/core/job_dedup.py`). The import feature's own hard requirement (§25 of the request: "User B must NEVER see User A's imported jobs") is incompatible with also making imported rows globally shared. Resolution, confirmed with the user: **imports are private per user; dedup stays scoped to the importing user's own visible jobs, never merged across users.** Native jobs are completely unaffected — this only adds an ownership filter that's a no-op for every row where it's `NULL`.

## 1. Data model

Extend `Job` (`app/models/job.py`) — no parallel job table:
```python
source_type: str            # "native_provider" | "external_excel" | "external_csv" | "manual"
                             # default "native_provider" (existing rows/behavior unaffected)
imported_by_user_id: str | None   # FK users.id, indexed. NULL = global/native (today's behavior).
                                   # set = private to that user only.
import_batch_id: str | None       # FK import_batches.id, indexed, nullable
original_source_label: str | None # the spreadsheet's own free-text "Source" cell (e.g. "Claude",
                                   # "Company Website") -- never overwrites `source`, the existing
                                   # machine key job_upsert.py's (source, external_id) uniqueness
                                   # and job_dedup.py's cross-source scan already depend on
import_raw: dict | None           # JSON: {original_company, original_title, original_location,
                                   # original_description, original_url}, the untouched row as
                                   # uploaded -- traceability without 5 new flat columns. The
                                   # existing Job columns (title/company/location/description/
                                   # salary_*) ARE the "normalized_*" fields the request asks for;
                                   # no separate normalized_* columns are added.
```
`external_id` for an imported row (needed for the existing `(source, external_id)` unique constraint): the Apply URL when present and well-formed (stable — re-uploading the same file updates the row, doesn't duplicate it), else a hash of `(title, company, location)`, else a random id.

New `ImportBatch` model + `import_batches` table:
```
id, user_id (FK, indexed), original_filename, uploaded_at,
column_mapping (JSON), total_rows, valid_rows, duplicate_rows,
missing_description_rows, invalid_rows, status ("pending"|"analyzing"|"done")
```

New `BulkOperation` model + `bulk_operations` table (shared by bulk-analyze and bulk-tailor, not two parallel progress schemas):
```
id, user_id (FK, indexed), op_type ("analyze"|"tailor"), job_ids (JSON list),
status ("running"|"done"), started_at, processed_count, failed_count,
failed_job_ids (JSON list) -- what "retry failed" re-runs
```

Extend `JobState` (`app/models/job_state.py`) — reused for application tracking, no new `Application` table:
```python
application_status: str | None  # "applied" | "interviewing" | "rejected" | "offer"
applied_at: datetime | None      # stamped the first time application_status is set to "applied";
                                  # untouched on later transitions (applied -> interviewing, etc.)
```

Extend `JobDescription` (`app/models/job_description.py`) with one nullable FK:
```python
job_id: str | None  # FK jobs.id, indexed. Traces a tailor-flow JobDescription back to the Job
                     # it was bridged from (see §5 below) -- also what lets the dashboard derive
                     # "Tailored" status without a new field.
```

Alembic migration adds all of the above; every new column is nullable or has a safe default, so every existing row (all currently `source_type="native_provider"`, `imported_by_user_id=NULL`, `job_id=NULL` on `JobDescription`) is unaffected. `Job.description` stays `NOT NULL` (Text) — no nullability change; a row with no JD in the spreadsheet imports with `description=""`, and `""` is the "missing JD, can't AI-match" signal used both by the import-preview UI and by a new guard in the analyze path (below).

## 2. Import pipeline

```
Upload (.xlsx/.csv, <=10MB, <=2000 data rows -- rejected before parsing otherwise)
   |
Parse: openpyxl (already a dependency, used by job_export.py) for .xlsx,
   stdlib csv for .csv
   |
Column auto-detect: each header fuzzy-matched (case/whitespace/punctuation-
   insensitive substring + a synonym table) against: company, title,
   location, salary_min, salary_max, currency, description, url, source_label,
   employment_type, remote_type, experience, industry, skills, posted_at.
   Synonyms per the request's list (Company/Company Name/Employer -> company;
   Job Role/Job Title/Role/Position -> title; Full Job Description/Job
   Description/Description/JD -> description; Apply URL/Posting URL/URL/Job
   URL -> url; Source/Job Board -> source_label; etc).
   |
POST /api/jobs/import returns a PREVIEW: detected mapping + first ~10 mapped
   rows + per-row validation counts. Nothing persisted yet.
   |
User confirms or overrides any column's mapping (or marks it "Ignore") in
   the column-mapping screen.
   |
POST /api/jobs/import/confirm, given the final mapping, normalizes every row
   into the SAME NormalizedJob schema app/core/job_provider.py already
   produces from Adzuna (literally `app.schemas.job.NormalizedJob`) --
   there is no separate "imported job" schema.
   |
Per-row validation:
   - title missing -> row INVALID, not imported, counted in the batch report
   - description missing/blank -> row IS imported (visible, traceable) with
     description="", flagged "Cannot AI-match -- Job Description missing";
     the analyze/match path refuses on an empty description with a clear
     error instead of calling the LLM on empty text
   - url missing, or not http(s):// -> imported with url="", UI shows
     "External URL unavailable"; javascript:/data:/etc URLs are treated as
     malformed and dropped the same way, never stored as a clickable href
   - salary given as free text ("£50,000") -> parsed to a number only when
     unambiguous (strip currency symbols/commas, reject anything with
     letters beyond a recognized currency code); left null otherwise --
     never guessed
   |
Dedup: the existing app/core/job_dedup.find_canonical_match(source, title,
   company, location), run against the importing user's own visible jobs
   (native rows [imported_by_user_id IS NULL] + that same user's own prior
   imports) -- never against another user's private imports.
   |
Persist via the existing app/core/job_upsert.upsert_jobs (not a parallel
   writer), with source_type/imported_by_user_id/import_batch_id/
   original_source_label/import_raw set on each new/updated row.
   |
ImportBatch row's counts (valid/duplicate/missing_description/invalid)
   finalized; status stays "pending" until analysis is triggered.
```
Corrupt file / unsupported extension / zero data rows / no column that could plausibly map to title-or-description → rejected up front with one clear message, before any row processing — never a partial silent import.

## 3. Bulk operations (analyze-all, bulk tailor)

No task queue exists in this stack (FastAPI + SQLite + slowapi only — confirmed against `backend/requirements.txt`, no Celery/Redis/RQ). Given that, both bulk operations use FastAPI `BackgroundTasks` plus the `BulkOperation` row for progress, polled by the frontend — not a durable queue. Documented limitation, not hidden: a server restart mid-run leaves the row `status="running"` with a stale count; the UI shows a "stalled — retry" affordance after a timeout rather than claiming crash-proof durability.

```
POST /api/jobs/imports/{batch_id}/analyze
   -> creates a BulkOperation(op_type="analyze", job_ids=<batch's valid,
      non-empty-description jobs>), returns it immediately, kicks off a
      BackgroundTasks coroutine
   -> the coroutine processes job_ids with an asyncio.Semaphore(3) cap
      (protects the Anthropic account the same way the route's own
      10/minute limiter protects Adzuna), and for each job:
        - skip analysis entirely if job.analysis is already set (reuse,
          per the request's own cost-control section -- this already-
          exists behavior in app/api/jobs.py::match_job, not new)
        - else call the EXISTING analyze_job_description() +
          compute_job_match() -- zero duplication of the matching engine
        - success -> processed_count += 1
        - failure (LLM error/timeout) -> failed_count += 1, job_id appended
          to failed_job_ids; the loop continues, one bad job never aborts
          the batch
   -> status="done" when the loop finishes (regardless of failures)

GET /api/jobs/imports/{batch_id}  -- polled every ~2s while status=="analyzing";
   returns {processed_count, failed_count, total, status}; frontend stops
   polling once status=="done"

POST /api/jobs/imports/{batch_id}/retry-failed  -- re-runs analyze only for
   failed_job_ids from the last run
```
Bulk tailor (`POST /api/jobs/tailor-bulk`, body `{job_ids: [...]}`, not batch-scoped since a hand-picked selection across batches is also valid) is the identical shape against a `BulkOperation(op_type="tailor")`: for each `job_id`, find-or-create its bridging `JobDescription` (see §5), then call the existing JD analyze+tailor functions directly (in-process function calls, not the route re-entering itself over HTTP) — same TruthGuard/validator path, same PDF generator. Filenames sanitized: `{FirstName}_{JobTitle}_{Company}.pdf`, stripped of anything but alphanumerics/underscore/hyphen.

## 4. Application tracking + priority

**Priority** — deterministic from the score `compute_job_match()` already returns, no new LLM call, no hiring-probability claim:
```
overall_score >= 85  -> "Apply First"      (🔥)
overall_score >= 70  -> "Strong Match"     (🟢)
overall_score >= 55  -> "Consider"         (🟡)
overall_score >= 40  -> "Stretch"          (🟠)
overall_score <  40  -> "Low Match"        (🔴)
```
Labeled "Application Priority" in the UI with a tooltip: "Based on your profile fit — not a prediction of hiring outcome." If `UserProfile.work_authorization` is set and the JD analysis's extracted requirements mention a conflicting authorization/sponsorship signal, the band is downgraded one step with a stated reason (never silently) — this only fires on real extracted text, never inferred beyond what analyze_job_description already surfaced.

**Application tracking** — `JobState.application_status`/`applied_at` (§1). `PUT /api/jobs/{id}/application` sets/clears it. Dashboard status column is derived, not stored redundantly:
```
application_status set?                        -> that value
else a ResumeVersion exists for this job's JD?  -> "Tailored"
else                                             -> "New"
```

## 5. API surface

New:
```
POST /api/jobs/import                    multipart upload -> preview (no persistence)
POST /api/jobs/import/confirm            final mapping -> ImportBatch + Job rows
GET  /api/jobs/imports                   list caller's own batches
GET  /api/jobs/imports/{id}              batch detail/status (polled)
POST /api/jobs/imports/{id}/analyze
POST /api/jobs/imports/{id}/retry-failed
POST /api/jobs/tailor-bulk               {job_ids: [...]}
PUT  /api/jobs/{id}/application
```
Reused, extended in place (no parallel versions):
- `GET /api/jobs/{id}/match` — already provider-agnostic (operates on any `Job` row via `compute_job_match`). Only change: 404 when `job.imported_by_user_id` is set and isn't the caller's.
- `GET /api/jobs/search`, `GET /api/jobs/{id}` — gain the ownership filter (`imported_by_user_id IS NULL OR == caller`, the isolation enforcement point) and optional `source`/`import_batch_id` filters.
- `POST /api/jobs/export` — same `build_export_workbook`, new columns (Source Type, Original Source, Application Status, Import Batch, Date Imported, Date Analyzed); full original JD preserved (existing sheet already doesn't truncate description).
- **Tailoring bridge** (`TailorResumeButton`'s existing `POST /api/job-descriptions` call): today it unconditionally creates a new `JobDescription` on every click. With `JobDescription.job_id` added (§1), this becomes find-or-create by `(user_id, job_id)` — a small, justified fix to the existing native-job flow (repeat clicks currently spawn duplicate `JobDescription` rows) that bulk-tailor also needs to avoid the same problem at scale, and that the dashboard's derived "Tailored" status depends on. Everything downstream of that bridge (JD analyze, match, tailor, TruthGuard's structural field-locking + independent validator, PDF generation) is **completely untouched**.

## 6. Frontend

```
/jobs
  Tabs: Recommended | Search | Imported | Saved | Applied
```
`Recommended` = today's search results re-ranked by `overall_score`/priority band (no new engine). `Search` = today's filter form, unchanged from the P1 work. `Saved`/`Applied` filter by `JobState`.

Imported tab: upload (drag-and-drop, reusing this session's mobile-drawer dialog pattern for small screens) → column-mapping screen (detected mapping pre-filled, per-column override select, "Ignore" option, inline required-field warnings) → confirmation summary ("87 jobs detected — 81 ready, 4 duplicates, 2 missing descriptions") → batch list ("My Imports": filename, date, counts, Analyze All / progress bar) → batch detail (same `JobCard`/table component every other tab uses, with a source badge, priority badge, "View Original JD" showing `import_raw` verbatim and clearly labeled, and a select-jobs-then-bulk-tailor action bar).

Mobile: rides the layout/drawer/dialog fixes already shipped this session — no new responsive patterns invented.

## 7. Target-career-fit (§33)

Computed once per `(user, target_roles[0])`, separate from any per-job score:
```
UserProfile.target_roles[0]
   -> ONE cached LLM call through the EXISTING analyze_job_description(),
      given a generic "typical requirements for <role>" prompt instead of
      a real JD -- internally labeled synthetic, never presented as if it
      came from a real posting
   -> compute_match(resume_profile, synthetic_requirements) -- same engine,
      zero new scoring code
   -> stored as UserProfile.target_career_fit_score +
      target_career_fit_computed_at; recomputed only when the resume or
      target_roles[0] changes
```
Shown as one stat tile ("92% fit for target role: AI Engineer") with a tooltip clarifying it's a general-role estimate, not tied to any specific posting.

## 8. Testing

**Consistency (§20, mandatory):** one fixture JD. Route A: construct the `NormalizedJob` a real Adzuna response would produce for it → `upsert_jobs`. Route B: build a one-row xlsx/csv with the same fields → import pipeline → `upsert_jobs`. Assert identical normalized fields, identical `analyze_job_description()` output, identical `compute_job_match()` score/categories/requirements for one fixed candidate profile — same function called both ways, so no LLM variance to tolerate; if the fake/test double introduces any difference, the test documents why.

**Contrasting candidates (§21):** same imported job, a strong-fit and a weak-fit structured profile (same style as the original platform audit) — assert strong score > weak score.

**Security:** cross-user isolation (User B's search/detail/match/imports all exclude User A's private rows — the 404/exclusion enforced at the query layer in §5, not just UI hiding); formula-injection payload in an uploaded cell stays literal text through preview and any re-export (`_force_text_data_type`, already proven in `job_export.py`, covers re-export; a new test covers the import-preview render path too); XSS payload in an imported title/description renders inert (React's default escaping — asserted, not assumed); malicious (`javascript:`/`data:`) Apply URL never becomes a clickable `href`; oversized file/row-count returns a clean 4xx.

**Regression:** full existing backend pytest + frontend vitest + full Playwright E2E suite (including this session's mobile/filter specs) green before this is called done.

## Non-goals (this pass)

- No real task queue (Celery/Redis) — `BackgroundTasks` + polling, explicitly documented as non-durable across restarts.
- No cross-user job merging for private imports, even when two users import what is textually the same posting — isolation wins over corpus-wide dedup for anything not native/global.
- No new `Application` entity — `JobState` extended instead.
- No change to `job_dedup.find_canonical_match`'s linear-scan approach (already documented future work elsewhere) — reused as-is.
- No support for formats beyond .xlsx/.csv (no .xls, no Google Sheets link import).
- No file storage/re-download of the original uploaded spreadsheet — only the parsed `import_raw` per row is kept, not the binary file.
- No change to native-provider search behavior beyond the additive ownership filter (a no-op for every existing row, since it's always `NULL` there).
