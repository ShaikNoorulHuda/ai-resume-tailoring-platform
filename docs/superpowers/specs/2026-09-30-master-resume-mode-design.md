# Master Resume Mode + Tailored Version Review & Edit — Design

Date: 2026-09-30
Status: approved in brainstorming, awaiting spec review

## Problem

1. Tailoring never removes anything. Every job, project, skill, certification
   and achievement from the base resume is kept; the PDF steps the font down to
   10pt and then spills onto a third page. A "master" resume holding everything
   the user has ever done therefore produces a long, over-stuffed CV instead of
   a focused two-page one.
2. A tailored version can only be downloaded or deleted. The user cannot see it
   before downloading, and cannot fix a weak bullet, remove an item, or bring
   back something that was left out.

## Goals

- Every tailor run selects the content most relevant to the job and fits it to
  **two pages**, never three.
- The user can **preview** the exact PDF in the app and **edit, delete,
  reorder, and replace** content before downloading.
- Honesty is preserved: selection only removes source content; user edits are
  never silently rewritten, and unbacked additions get a non-blocking warning.

## Non-goals (v1)

- Copying edits back into the base resume.
- Edit history / undo beyond "reset to generated".
- Drag-and-drop reordering.
- Template choice.
- Per-item "always include / never include" pins on the base resume (the
  review page's Add back / Swap covers this need).

## Decisions made in brainstorming

| Question | Decision |
|---|---|
| When does selection run? | Always, on every tailor run, by relevance |
| Irrelevant jobs? | Always kept (no gaps in history), shrunk to 2 bullets |
| Review UI | Form editor + live PDF side by side |
| Save semantics | Update the version in place; "Reset to generated" restores the original |
| Checks on user edits | Soft warning only, never blocks a save |
| Selection engine | Deterministic scorer + budgets + page-fit loop (not the LLM) |

---

## Part 1 — Selection engine (backend)

### Module

New `backend/app/core/selection.py`. Pure functions, no I/O, no LLM.

```python
def score_units(profile: dict, jd_analysis: dict) -> list[Unit]
def select(profile: dict, jd_analysis: dict) -> tuple[dict, Selection]
```

`Unit` = `{id, kind, index, sub_index, text, score}` where `kind` is one of
`experience`, `experience_bullet`, `project`, `project_bullet`, `skill`,
`certification`, `achievement`.

`Selection` = `{kept: [...], omitted: [...]}` — see *Report* below.

### Scoring

- Keyword list: `keywords.job_keywords(jd_analysis)` plus
  `required_skills` (weight 2), `preferred_skills` (weight 1), `technologies`
  (weight 1), `ats_keywords` (weight 1). A keyword appearing in several lists
  takes its highest weight.
- A unit's score = sum of weights of keywords present in the unit, checked with
  `keywords.keyword_present` against the unit's text **plus** the skills the
  user attested for that entry in `skill_evidence` (`entry_evidence(profile,
  "e{i}"/"p{i}")`).
- Experience entries get a recency bonus: `+1` for the most recent role,
  `+0.5` for the second (source order is assumed newest-first, as the parser
  produces it).
- A job/project's score is its heading + all its bullets; a bullet's score is
  the bullet alone (used for choosing which bullets survive).

### Budgets

| Section | Rule |
|---|---|
| Projects | Top 4 by score. Minimum 2 (if the source has ≥ 2). A project must score > 0 unless needed to reach the minimum. Ties keep source order. |
| Experience | All jobs kept. A job is **relevant** if its score ≥ 1. Relevant jobs keep up to 6 bullets; irrelevant jobs keep their top 2 bullets. Surviving bullets keep **source order** (ranking only decides which survive). |
| Skills | Skills matching a JD keyword + skills evidenced in kept entries, then remaining source skills in source order, cap 25 total. Category structure preserved. |
| Certifications | Matching ones, cap 3. If none match, the first 2 in source order. |
| Achievements | Top 3 by score (ties: source order). |
| Languages | Always kept. |
| Education | Always kept, verbatim (unchanged from today). |
| Summary, soft skills, personal info, links | Unchanged. |

All budget numbers live as module-level constants in `selection.py`.

### Pipeline placement

In `generate_tailored_profile` (`app/core/tailoring.py`):

1. `selected_profile, selection = select(source_profile, jd_analysis)` —
   **before** any LLM call, so omitted content costs no LLM calls and the
   summary prompt only sees kept content.
2. The existing per-entry bullet calls, summary call and referee run on
   `selected_profile` exactly as today.
3. **Index mapping:** entry ids sent to the LLM and used for
   `skill_evidence` lookups must still resolve to the **source** entry.
   `select` returns, for every kept entry, its original index; tailoring uses
   that mapping whenever it calls `entry_evidence` / `project_parts` on the
   source. (Regression test required: a project at source index 3 that
   becomes index 1 still gets its attested skills.)
4. After merging, the **page-fit loop** runs (below), and may add more items
   to `selection.omitted` with reason `"fit"`.

### Page-fit loop

`OriginalStyleTemplate` gains `render_with_pages(profile, *, highlight_terms,
min_body_size) -> tuple[bytes, int]`; `render()` keeps returning bytes (it
delegates), so `ResumeTemplate` and `classic_ats` are untouched.

New `fit_to_two_pages(profile, units, render) -> (profile, dropped)` in
`selection.py`:

1. Render at the font ladder 11.5 → 11.0 → 10.5pt (10.0 is removed from the
   ladder for tailoring runs). If ≤ 2 pages at any step, stop.
2. Otherwise drop the lowest-scoring droppable unit and re-render, in this
   order of preference:
   1. project bullets beyond the first 2 of each project (lowest score first),
   2. a whole project (never below the project minimum),
   3. bullets of irrelevant jobs beyond the first 1,
   4. bullets of relevant jobs beyond the first 3,
   5. skills not matching any JD keyword.
3. Stop when ≤ 2 pages or nothing droppable remains (then accept the result
   and record `report.selection.fit_failed = true`).

Hard cap of 40 re-renders to bound time (a render is ~50 ms).

### Report

`tailoring_report.selection`:

```json
{
  "kept":    [{"kind": "project", "source_index": 3, "title": "RAG chatbot", "score": 7}],
  "omitted": [{"kind": "project", "source_index": 5, "title": "Churn model",
               "score": 0, "reason": "low_match", "detail": "0 of 14 job keywords",
               "content": "<full original project text>"}],
  "fit_failed": false
}
```

- `reason` ∈ `low_match` | `budget` | `fit`.
- `content` is the item's full text (for a bullet: the bullet text plus
  `parent` = `{kind, title}`), so the review page can add it back even if the
  base resume later changes. Selection-stage items carry the source text and a
  `source_index`; page-fit drops carry the text as it was in the tailored
  profile when dropped (no `source_index`).
- Every omitted item has a unique `id` (`"{kind}-{8 hex}"`) for UI keys.
- The stored `selection.omitted` list is **never mutated** after tailoring.
- Omitted kinds recorded: `project`, `experience_bullet`, `project_bullet`,
  `skill` (with `category`), `certification`, `achievement`.

### Scope of effect

`_tailor_for_job_description` is shared by single and bulk tailoring, and demo
mode uses the same pipeline, so all three get selection automatically.
`FakeLLMProvider` / `demo_providers` must still produce valid output for a
selected (smaller) profile — `projects_order` is derived from the ids they are
given, which already holds.

### Honesty

Selection only removes source content. The evidence referee, forbidden-token
checks and invented-number checks are unchanged.

---

## Part 2 — Edit & preview backend

### Migration `0016_resume_version_edits`

On `resume_versions`:

| Column | Type | Meaning |
|---|---|---|
| `generated_profile` | JSON, nullable | Copy of the LLM-generated `structured_profile`, written on the **first** edit. Null ⇒ never edited. |
| `edited_at` | `UTCDateTime`, nullable | Last edit time. |
| `page_count` | Integer, nullable | Pages in the stored PDF. Backfill: null for old versions (UI shows nothing). |

`_serialize_version` adds `edited_at`, `page_count`, `is_edited`
(`generated_profile is not None`).

### Schema

New `TailoredProfile(ResumeProfile)` in `app/schemas/resume.py` adding
`key_skills: list[str] = []`. Used to validate edit payloads. Anything the
tailored profile carries today must be declared, or `model_dump()` silently
drops it (same rule as the `ResumeProfile` docstring).

### Endpoints (`app/api/resume_versions.py`)

All use `_get_owned_version` (404 if missing or not owned). Writes require
`require_csrf_header`.

| Method | Path | Behaviour |
|---|---|---|
| `PUT` | `/api/resume-versions/{id}` | Body `{"structured_profile": TailoredProfile}`. If `generated_profile` is null, copy the current `structured_profile` into it. Render the PDF **as-is** (font ladder 11.5→10.0, **no** automatic dropping — never undo a user's choice). Save the new PDF, then update the row (`structured_profile`, `ats_score = compute_ats_score`, `match_result = compute_match(profile, jd.analysis)`, `page_count`, `edited_at`), commit, then delete the old PDF file. Response: full serialized version + `warnings`. |
| `POST` | `/api/resume-versions/{id}/reset` | 409 if `generated_profile` is null. Otherwise restore it, clear `generated_profile` and `edited_at`, re-render, recompute scores. Returns the serialized version. |
| `GET` | `/api/resume-versions/{id}` | Unchanged, plus `warnings` (computed only when the version is edited, else `[]`). |
| `GET` | `/api/resume-versions/{id}/pdf?inline=1` | Same bytes; `Content-Disposition: inline` when `inline=1`, `attachment` otherwise (unchanged default). |

Rate limit `PUT` and `reset` at 30/minute (existing `limiter`).

### Recomputing `omitted` after an edit

`recompute_omitted(original_omitted, generated, edited)` in
`app/core/version_edits.py`, called by `_serialize_version` whenever
`generated_profile` is set (the stored list stays untouched, so Reset simply
brings the original list back):
- Drop from the original list any item whose content is now present in the
  edited profile (project by title; bullet by normalised text;
  skill / certification / achievement / key skill by case-insensitive
  equality).
- Add items that were in the **generated** profile but are no longer in the
  edited one, with `reason: "removed_by_you"` and their content — so a
  deletion can be undone via Add back. Kinds: `project`,
  `experience` (whole entry, carried in `entry`), `experience_bullet`,
  `project_bullet`, `skill`, `certification`, `achievement`, `key_skill`.

### Soft warnings

`unbacked_terms(edited_profile, base_profile, jd_analysis) -> list[Warning]`
in `app/core/version_edits.py`, reusing the referee's tokenisation from
`app/core/evidence.py`:

- Tech-like tokens (`evidence._TECH_LIKE_RE`, e.g. "PyTorch", "AWS", "GPT-4")
  in edited text that do not appear in the base resume's full text
  (`profile_full_text`, which already includes `skill_evidence`).
- Job keywords (`job_keywords(jd_analysis)`) present in an edited field but
  not evidenced anywhere in the base resume (`keyword_present` against
  `cv_segments(base)`) — this is what catches plain words like "Kubernetes"
  that the tech-like pattern misses. Skipped when the job has no analysis.
- Numbers / percentages in edited summary, bullets, achievements and
  certifications not present in the base resume text (titles and dates are
  not checked for numbers).
- Security note: the backend sets `X-Frame-Options: DENY`; the Next.js PDF
  proxy copies only `Content-Type` and `Content-Disposition`, which is what
  lets the same-origin preview iframe load. Keep it that way.
- `Warning = {where: "experience[1].bullets[2]" | "summary" | ..., term: str, kind: "term" | "number"}`.
- If the user no longer has a base resume, return `[]`.
- Warnings never block the save and are not persisted (recomputed per save).

### Errors

- 422 for schema violations (FastAPI default body shows the field path).
- 404 missing / not owned.
- Render failure → 500; the row and old PDF are untouched because the row is
  only updated after the new PDF is saved.

### Backend tests (pytest)

- Selection: scoring weights, recency bonus, each budget, project minimum,
  zero-score projects excluded, source-order preservation, index mapping for
  `skill_evidence`.
- Page-fit loop: drop order, never exceeds 2 pages for a long master resume
  fixture, `fit_failed` path, re-render cap.
- Report shape: `kept` / `omitted` with full content.
- `PUT`: saves, re-renders, recomputes ATS/match/page_count, writes
  `generated_profile` only on first edit, deletes old PDF after commit,
  422, 404 for another user's version, CSRF required.
- `reset`: restores, 409 when never edited.
- `inline=1` header vs default attachment.
- Warnings: invented tech term flagged, invented number flagged, attested
  skill not flagged, no base resume → no warnings.
- `recompute_omitted`: added-back item leaves the list, deleted item appears
  with `removed_by_you`.

---

## Part 3 — Review page (frontend)

### Route and entry points

- New page `frontend/src/app/(app)/resume-versions/[id]/page.tsx`: server
  component, `serverGet` the version, 404 → `notFound()`; renders client
  `VersionReview`.
- Next.js proxy routes: add `PUT` to `app/api/resume-versions/[id]/route.ts`,
  new `app/api/resume-versions/[id]/reset/route.ts` (`POST`, csrf), and
  forward the `inline` query param in `[id]/pdf/route.ts`.
- `TailoredVersionsPanel`: each version row gets a **Review & edit** link;
  after a successful Tailor the new version row shows it as the primary
  button. Download PDF stays.
- Read `node_modules/next/dist/docs/` for this Next.js version's dynamic
  route / params conventions before writing the page (per `frontend/AGENTS.md`).

### Layout

Desktop (≥ 1024px): two columns.

- **Header (sticky):** back link to the job description · "{job title} —
  v{n}" · match % · ATS score · page count · Reset (only if `is_edited`) ·
  Save · Download.
- **Left, scrolling editor:**
  - Warnings list (only when non-empty).
  - Summary — textarea.
  - Key skills — chip list with remove and add.
  - Experience — one card per job: title / company / start / end inputs;
    `BulletListEditor` (edit text, ↑ ↓, delete, "+ Add bullet"); delete job.
  - Projects — one card per project: title input, `BulletListEditor`, ↑ ↓
    to reorder projects, delete project.
  - Skills — per category `ChipListEditor`.
  - Education, Certifications, Achievements, Languages — simple list editors.
  - **Left out of this version** (`OmittedItemsPanel`): each omitted item
    with its reason ("Low match — 0 of 14 job keywords", "Dropped to fit 2
    pages", "Removed by you"), an **Add back** button, and for projects a
    **Swap with…** select that replaces a chosen kept project (the replaced
    project moves to the left-out list after save).
- **Right, sticky:** `PdfPreviewPane` — `<iframe src="/api/resume-versions/{id}/pdf?inline=1&t={edited_at|created_at}">`,
  "Updating…" overlay while saving, fallback "Can't show the preview —
  download it instead" link.

Mobile (< 1024px): Editor | Preview tabs; header actions collapse into a
sticky bottom bar (Save, Download); 16px side gutter; no horizontal scroll.

### Behaviour

- Explicit **Save**; no autosave. Dirty state shows a dot on Save;
  `beforeunload` + in-app link guard prompt when there are unsaved changes.
- Save → `PUT` → replace local state with the response, refresh the iframe
  (`t` changes), update scores / page count / warnings.
- Page count: "2 pages" neutral; ">2 pages" amber with "Over the 2-page
  target — remove something".
- Warnings: yellow list, e.g. "'Kubernetes' in the Acme Corp role isn't in
  your base resume — make sure you can back it up in an interview." Clicking
  a warning scrolls to and focuses the field. Never blocks Save.
- Reset: visible only if edited; confirmation step (inline, not a browser
  dialog) → `POST reset` → replace state.
- Download while dirty: prompt to save first (inline).
- Errors: inline error on save failure, edits kept; 404 page with a back
  link; iframe failure → download link.

### Components (each one job)

| Component | Responsibility |
|---|---|
| `VersionReview` | Owns profile state, dirty tracking, save / reset calls |
| `BulletListEditor` | Edit / reorder / delete / add bullets; used by jobs and projects |
| `ChipListEditor` | Add / remove string chips; used by key skills and skill categories |
| `OmittedItemsPanel` | Left-out list, Add back, Swap |
| `PdfPreviewPane` | iframe + loading overlay + fallback |
| `WarningsList` | Render warnings, scroll-to-field |

Pure helpers in `frontend/src/lib/versionProfile.ts`: `splitBullets`,
`joinBullets`, `splitProject`, `joinProject` (mirroring
`backend/app/core/resume_text.py` exactly), `moveItem`, `removeItem`,
`addBack(profile, omittedItem)`, `swapProject(profile, keptIndex, omittedItem)`.

### Design standards

Invoke dataviz, frontend-design, ui-ux-pro-max and web-design-guidelines when
implementing (standing user preference). Match the existing shadcn / Tailwind
look of the app; icon buttons get `aria-label`s; ↑ ↓ buttons are keyboard
reachable; focus returns sensibly after delete.

### Frontend tests

- vitest: `versionProfile.ts` round-trips (`join(split(x)) == x` for the
  backend's formats), `moveItem`, `removeItem`, `addBack`, `swapProject`.
- vitest: proxy route tests for the new `PUT` / `reset` / `inline` forwarding.
- Playwright (extend the fake-provider E2E): tailor → Review & edit → delete a
  bullet → add "Kubernetes" to a bullet → warning shown → Save → iframe `src`
  changes and scores update → Reset → Download returns a PDF.

---

## Build order

1. Selection engine + page-fit loop + report (Part 1) — backend only, fully
   testable on its own.
2. Edit/preview backend (Part 2).
3. Review page (Part 3).

Each step ends with the full backend pytest, frontend tsc / eslint / vitest,
and the Playwright suite green.
