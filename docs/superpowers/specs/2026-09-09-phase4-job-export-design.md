# Phase 4: Job Export — Design

## Context

Phase 4 ("Export") per [[career_intel_master_prompt]]'s §25 and the 6-phase build order. Phases 1-3 (Foundation, Resume Engine, Job Engine) are done and merged. This is the first spec in Phase 4 — a single-subsystem feature (Excel export of jobs), not decomposed into sub-specs.

**Scope, locked in during brainstorming (2026-09-09):**
- Export is available from both `/jobs` (current search results page) and `/jobs/saved` (saved list) — one shared backend contract, two entry points.
- Match/skills columns are populated **only from already-cached analysis** — export never triggers a new LLM call. A job whose `analysis` is `None` (never viewed on its detail page) exports with those columns blank. This keeps export synchronous and immune to the 10/minute match-analysis rate limit, consistent with Phase 3 Spec 4's "no match % at list scale" stance.
- Two sheets: **Matched Jobs** (always) and **Search Criteria** (only when the request carries the filters that produced the exported page — i.e. only from `/jobs`; `/jobs/saved` exports a single-sheet workbook, since a saved list can span many past searches and "the search that produced this" doesn't meaningfully exist for it).
- Exports are **ephemeral** — generated in memory, streamed as the HTTP response, never persisted (no DB row, no `StorageProvider` write, no export-history list).

**Explicitly out of scope** (deferred, matching two prior specs' own stated deferrals):
- A "AI Recommendation" column — no free-text match-explanation generator exists anywhere in the codebase; Spec 3 and Spec 4 (Phase 3) both already deferred this as future work. Adding it now would be new capability, not exporting existing data.
- A "Country" column — the `Job` model has no separate country field, only a free-text `location` string.
- A separate "Job Descriptions" sheet (master-prompt's §25 lists this as a *possible* sheet, not required).
- Triggering new match analysis at export time (see above).
- Persisting/listing past exports.

*(Correction, final-review fix round: the master prompt's Phase 4 bullet list — §25, "Implement: Excel export / Full JD export / Search criteria sheet / Summary sheet" — lists the Summary sheet as an implement item, not a possible one. The line above deferring it was wrong; see "Summary sheet" below.)*

## Data model

No schema changes. Nothing new is stored — export reads existing `Job` rows (and, for match columns, the caller's `Resume.structured_profile` and each job's cached `Job.analysis`) and writes bytes straight into the HTTP response.

## Backend modules

- **`app/core/job_export.py`** — pure workbook-building logic, no FastAPI imports:
  - `build_export_workbook(jobs: list[Job], match_results: dict[str, dict | None], search_criteria: dict | None) -> bytes` — `match_results` maps `job.id -> compute_job_match(...)` output (or `None` if uncached/no resume). Returns the finished `.xlsx` as bytes (via `openpyxl.Workbook` written to a `BytesIO`).
  - Internally: one function per sheet (`_write_matched_jobs_sheet`, `_write_search_criteria_sheet`) so each is independently testable by opening the returned workbook with `openpyxl.load_workbook(BytesIO(...))` and reading cells back.
- **`app/api/jobs.py`** (existing file) gains one new route: `POST /export`.
  - `POST /api/jobs/export` (CSRF, rate-limited `10/minute` — same policy as every other mutating-shaped POST in this codebase, e.g. `create_job_description`, even though this route triggers no LLM call):
    - Body: `{"job_ids": list[str], "search_criteria": dict | None}` (new schema `app/schemas/job_export.py`, `JobExportRequest`).
    - `job_ids`: 1-200 entries (Pydantic `Field(min_length=1, max_length=200)`) — a sane upper bound; `/jobs` pages are capped at 50 results and `/jobs/saved` realistically won't exceed low hundreds.
    - Looks up each id via `db.get(Job, id)`, silently skips any that don't exist (no 404 — a job could theoretically be deleted between page load and export click; not exposing that as a hard error keeps the UX simple, matching the codebase's existing "degrade gracefully" stance elsewhere).
    - For each found job: if `job.analysis is not None` and `current_user.resume is not None`, calls the existing `compute_job_match(resume.structured_profile or {}, _user_profile_dict(current_user.profile), job, job.analysis)` (already imported in `jobs.py` — zero new match logic, no LLM call since `job.analysis` is already cached). Otherwise that job's entry in `match_results` is `None`.
    - Calls `build_export_workbook(jobs, match_results, search_criteria)`, returns a `Response` with `media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"` and a `Content-Disposition: attachment; filename="..."` header (timestamped filename, e.g. `jobs-export-2026-09-09.xlsx`), same escaping pattern `resume_versions.py`'s PDF download already uses for user-influenced filename parts (not needed here since the filename is server-generated, but the `Response(content=..., media_type=..., headers=...)` shape is identical).
    - `job_ids: []` after filtering to nonexistent ids (i.e. *nothing* survived the lookup) returns 400 rather than emitting an empty/broken workbook.

## Column mapping (Matched Jobs sheet)

One row per job, in this order. Every value maps to an existing field — nothing new is computed beyond what `compute_job_match` already returns:

| Column | Source |
|---|---|
| Job Title | `job.title` |
| Company | `job.company` |
| Location | `job.location` |
| Salary Min / Salary Max | `job.salary_min` / `job.salary_max` |
| Currency | `job.currency` |
| Employment Type | `job.employment_type` |
| Remote Type | `job.remote_type` |
| Experience Level | `job.experience_level` |
| Posted Date | `job.posted_at` (real Excel date cell, blank if `None`) |
| Source | `job.source` |
| Job URL | `job.url` |
| Match Score | `match_result["overall_score"]` if present, else blank |
| Skills Match % / Experience Match % / Education Match % / Technology Match % | `match_result["categories"]["skills"/"experience"/"education"/"technology"]`, else blank |
| Matching Skills | `match_result["requirements"]` items with `status in ("strong", "weak")`, `.text` joined with `", "` — reuses the exact strong/weak/missing grouping the job detail page's `JobMatchPanel` already shows, just relabeled to the master-prompt's column name |
| Missing Skills | same, `status == "missing"` |
| Full Job Description | `job.description` (wrapped text) |
| Job Requirements | `job.requirements` (list, joined `"; "`) |
| Last Seen Date | `job.last_seen_at` (real Excel date cell) — stands in for the master-prompt's "Search Date": the most recent time this job appeared in any search |

## Search Criteria sheet

Only written when the request's `search_criteria` is non-null. Two columns (`Filter`, `Value`), one row per non-empty entry in the `JobFilterState` the frontend sent (keywords, location, country, salary_min, salary_max, job_type, posted_within_days) — reuses the same shape `jobFiltersToQueryString` already builds from, just rendered as rows instead of a query string.

## Summary sheet

A third worksheet, "Summary", always added last (after Matched Jobs, and after Search Criteria when present) — unlike Search Criteria, it's never conditional, since aggregate stats over the exported jobs make sense for both a filtered-search export and a saved-jobs export. Same `Filter`/`Value`-shaped two-column table as Search Criteria, built with the same `_autosize_and_style` helper, over `jobs`/`match_results` (no new data source):

| Metric | Source |
|---|---|
| Total Jobs | `len(jobs)` |
| Average Match Score | `mean()` of `match_result["overall_score"]` for jobs with a cached result; `"N/A"` if none |
| Median Match Score | `median()` of the same set; `"N/A"` if none |
| Top Companies | up to 5 most common `job.company` values with their counts, e.g. `"Acme (3), Globex (1)"`; `"N/A"` if `jobs` is empty |
| Salary Min | `min()` of `job.salary_min` across jobs where it's set; `"N/A"` if none set |
| Salary Max | `max()` of `job.salary_max` across jobs where it's set; `"N/A"` if none set |
| Export Generated At | `utcnow()` (tzinfo stripped — openpyxl rejects tz-aware datetime cells) |

A job with no cached `match_result` (never viewed on its detail page, or the caller has no resume) is excluded from the average/median rather than counted as a zero — consistent with how that same job's Match Score column is left blank in Matched Jobs. An empty `jobs` list produces a sheet with `Total Jobs: 0` and `"N/A"` for every stat that would otherwise divide by zero, rather than crashing.

## Formatting

- Header row: bold, frozen (`ws.freeze_panes = "A2"`).
- `AutoFilter` applied to the full header range.
- Column widths: computed from the max content length per column (capped at a max, e.g. 60 chars, so the description/requirements columns don't produce absurdly wide sheets) rather than Excel's manual default.
- Wrapped text (`Alignment(wrap_text=True)`) on Full Job Description, Job Requirements, Matching Skills, Missing Skills.
- Date columns use `openpyxl`'s native date-cell support (`cell.number_format = "yyyy-mm-dd"`) rather than pre-formatted strings, so the workbook is properly sortable/filterable in Excel.

## Frontend

- **`src/app/api/jobs/export/route.ts`** — POST proxy, but NOT using `proxyToBackend` (which forces `Content-Type: application/json` and would corrupt binary `.xlsx` bytes) — calls `backendFetch` directly and relays the raw response, mirroring `resume-versions/[id]/pdf/route.ts`'s existing binary-passthrough pattern.
- **`src/components/jobs/ExportButton.tsx`** — one shared client component, used on both pages:
  - Props: `jobIds: string[]`, `searchCriteria?: JobFilterState` (omitted entirely from the POST body, not sent as `null`, when the caller is `/jobs/saved`).
  - POSTs to the proxy route, reads the response as a `Blob`, and hands the browser a download via a client-created `<a>`/`URL.createObjectURL` — the standard pattern for a binary download triggered from a fetch response (not a plain `<a href>`, since the file doesn't exist at a stable URL).
  - Disabled with a loading state while the request is in flight; shows an inline error on failure (same pattern as every other button-triggered fetch in this codebase).
  - Disabled entirely (not rendered, or rendered with a tooltip) when `jobIds.length === 0` — nothing to export.
- Wired into `/jobs` (passing the currently-visible canonical job ids from `JobDashboardResults`'s state, plus the active `JobFilterState` from the page) and `/jobs/saved` (`SavedJobsList`'s job ids, no `searchCriteria`).

## Testing

- `test_job_export.py`: `build_export_workbook` — sheet names/order (`["Matched Jobs"]` vs `["Matched Jobs", "Search Criteria"]` depending on whether criteria is passed), header row content and order, one job's row values round-trip correctly (open with `openpyxl.load_workbook`), blank match columns when `match_results[job.id]` is `None`, frozen panes set, autofilter range covers the full data range, date cells are real dates not strings.
- `test_jobs_export_route.py`: 200 with a valid `.xlsx` body (`openpyxl.load_workbook(BytesIO(resp.content))` doesn't raise) for both request shapes; a job whose `analysis` is cached and the caller has a resume gets non-blank match columns computed via a fake/stubbed match — no LLM call happens (no `LLMProvider` dependency override needed at all, proving nothing tries to call it); a job with no cached `analysis` exports with blank match columns even when the caller has a resume; a caller with no resume gets blank match columns for every job even when `analysis` is cached; nonexistent job ids in the request are silently skipped; a request where every id is nonexistent returns 400; CSRF required; authentication required; `job_ids` length bounds (0 rejected by Pydantic, too many rejected).
- Frontend: no new pure-logic module — the export request body is built trivially from data the page already holds (job ids already in local state, filters already in `JobFilterState`), so there's nothing here that isn't already covered by the existing convention of not adding component-rendering tests to this codebase.
