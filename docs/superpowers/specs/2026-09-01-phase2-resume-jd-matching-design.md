# AI Career Intelligence Platform — Phase 2, Spec 3: Resume-JD Matching + ATS Scoring

Design spec. Status: approved by user 2026-09-01.

## 1. Scope

Phase 2 ("Resume Engine") decomposes into four specs (see Spec 1's design
doc). This spec covers #3: **two independent pieces, one LLM-touching, one
pure Python.**

**A. JD structured analysis** (LLM, cached) — raw JD text → structured
`JobDescriptionAnalysis` JSON (required skills, preferred skills,
responsibilities, experience/education requirements, technologies,
keywords, soft skills). The first real consumer of Spec 2's `LLMProvider`
abstraction. One `complete()` call per JD, cached on the `JobDescription`
row — JD text is immutable (no edit route exists), so the cached analysis
never goes stale; a manual "Re-analyze" action re-runs it on demand.

**B. Resume-JD match scoring** (pure Python, free, live) — compares the
cached JD analysis against the resume's `structured_profile`. Runs on
every JD detail-page view, never cached: cheap enough to always be fresh,
and it means editing the resume updates the match on the next view with
no extra action. Produces an overall score, a per-category breakdown, and
a missing/weakly-evidenced/strongly-matched classification of JD
requirements against the resume.

**C. Standalone resume ATS score** (pure Python, free, live) — a second,
independent deterministic check, resume-only, no JD involved. Runs on the
resume page every view, straight off `structured_profile`.

Deliberately **not** using the LLM for scoring or the ATS check: once both
sides are structured JSON, comparing them is exact/fuzzy string and
date-range arithmetic, not something that benefits from an LLM call — and
it means both checks are instant, free, deterministic, and rerun
automatically whenever the resume changes, matching the master prompt's
own guidance (§48) not to rely entirely on an LLM to compute match scores.

Out of scope for this spec (later specs): resume tailoring/rewriting, PDF
generation, resume versioning (all Spec 4). Also out of scope: multiple
resumes per user (resume stays one-per-user, established in Spec 1), an
LLM-generated "why this matches" narrative (dropped per user request —
the score + missing/weak/strong lists are the whole deliverable),
admin-configurable category weights (hardcoded constants this spec;
admin config is Phase 5).

## 2. JD Analysis

**Model change** — one column + one timestamp added to the existing
`JobDescription` model from Spec 2:

```python
analysis: Mapped[dict | None] = mapped_column(JSON, nullable=True)
analyzed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
```

Migration `0004_job_description_analysis`.

**`analysis`'s shape**, when present (matches master-prompt §10, minus
`job_title`/`company`/`location`/`salary`/`employment_type` — Spec 2's
`title` field already covers the JD's label, and the rest need no
structured extraction for matching purposes; adding them later is a
column-additive change if a future spec needs them):

```json
{
  "required_skills": [],
  "preferred_skills": [],
  "responsibilities": [],
  "qualifications": [],
  "experience_requirements": [],
  "education_requirements": [],
  "technologies": [],
  "certifications": [],
  "keywords": [],
  "soft_skills": []
}
```

All fields are flat string lists. `experience_requirements` and
`education_requirements` stay free-text strings (e.g. `"5+ years"`,
`"Bachelor's degree in Computer Science or related field"`) rather than
a structured min-years/degree-level schema — the LLM extracts what the JD
actually says, and the matching layer (§3) does lenient parsing on read,
the same "best-effort over structured" philosophy Spec 1's resume parser
uses for its own free-text dates.

**Prompt**: system prompt instructs Claude to extract only what the JD
text actually states (mirrors the resume parser's anti-hallucination
discipline — empty list, not invented content, when a category isn't
present), and to return **only** a JSON object matching the schema above,
nothing else. Response parsed with `json.loads`; on parse failure or a
schema mismatch (wrong top-level keys, non-list values), the route
returns a 502-shaped `{"error": {"message": "..."}}` rather than storing
malformed data — no retry loop this spec (YAGNI; add one if it proves
necessary in practice).

**Route**: `POST /api/job-descriptions/{id}/analyze` (CSRF, ownership-
checked same as every other JD route). If `analysis` is already cached
and `?force=true` isn't passed, returns the cached value without calling
the LLM. Otherwise calls `LLMProvider.complete()`, validates, stores
`analysis` + `analyzed_at`, returns it.

Existing `GET /api/job-descriptions/{id}` (Spec 2's `_serialize`) gets
`analysis`/`analyzed_at` added to its response, so the frontend knows
whether analysis already exists without an extra round trip.

**Test**: same skip-if-no-key integration-test pattern as Spec 2's
`AnthropicProvider` test — a real (non-mocked) call, `@pytest.mark.skipif`
when `ANTHROPIC_API_KEY` is unset. Route-level tests (caching behavior,
`force`, ownership, CSRF, malformed-JSON-response handling) use a fake
`LLMProvider` injected via the existing `get_llm_provider` FastAPI
dependency override — no real API calls needed for those.

## 3. Match Scoring (Pure Python)

New module `backend/app/core/matching.py`, no FastAPI/DB imports — a pure
function of `(resume_profile: dict, jd_analysis: dict) -> MatchResult`,
independently unit-testable.

**Skill normalization**: lowercase, strip whitespace, collapse a small
static synonym table for common abbreviations (`js`→`javascript`,
`py`→`python`, `k8s`→`kubernetes`, `ml`→`machine learning`, a couple dozen
entries covering the stack this platform's own job market cares about —
not an exhaustive NLP thesaurus). Two normalized strings are a "strong"
match if equal, a "weak" match if one contains the other or they share a
token after splitting on non-alphanumerics (catches `"AWS Lambda"` vs
`"AWS"`), otherwise "missing".

**Known input limitation, designed around**: Spec 1's heuristic parser
cannot reliably categorize skills into `skills.programming` vs.
`skills.cloud` etc. — most land in `skills.tools` regardless of what a
user later re-categorizes them to in the editor. Matching therefore
**flattens all of `skills.*` into one set** for comparison rather than
matching category-to-category; the JD's `technologies` and resume's
flattened skills are compared against the same flattened set.

**Category scoring**:

| Category | Weight | Resume source | JD source |
|---|---|---|---|
| Skills | 30% | flattened `skills.*` | `required_skills` (2x) + `preferred_skills` (1x) |
| Experience | 20% | total years, computed from `experience[].start_date`/`end_date` (lenient year-extraction regex; `"Present"`/`"Current"` → today) | `experience_requirements` (regex extracts a number + "year(s)"; entries with no extractable number are skipped, don't count against the score) |
| Responsibilities | 15% | `experience[].description` + `summary`, tokenized | `responsibilities` |
| Technology | 15% | flattened `skills.*` (same set as Skills) | `technologies` |
| Education | 10% | `education[].degree`, degree-level keyword match (`"bachelor"`/`"master"`/`"phd"`/etc.) | `education_requirements` |
| Keywords | 5% | full resume text (all sections concatenated) | `keywords` |
| ATS Compatibility | 5% | reuses the Skills+Keywords overlap fraction — a proxy for "would this resume's wording surface an ATS keyword search for this JD" | (derived, no separate JD source) |

Each category's score is `matched_weight / total_weight * 100` where a
strong hit counts fully, a weak hit counts half, missing counts zero.
Overall score is the weighted sum across categories. Weights are module-
level constants (`SKILL_WEIGHT = 0.30`, etc.), not user- or admin-
configurable this spec.

**Output shape** (`MatchResult`, returned as JSON):

```json
{
  "overall_score": 87,
  "categories": {
    "skills": 92, "experience": 84, "education": 100,
    "technology": 90, "keywords": 81, "responsibilities": 85,
    "ats_compatibility": 91
  },
  "requirements": [
    {"text": "Kubernetes", "category": "technology", "status": "missing"},
    {"text": "5+ years Python", "category": "experience", "status": "weak"},
    {"text": "AWS", "category": "technology", "status": "strong"}
  ]
}
```

`requirements` is every JD item checked (from `required_skills`,
`preferred_skills`, `technologies`, `experience_requirements`,
`education_requirements` — not `responsibilities`/`keywords`, which are
prose-overlap scored in aggregate rather than itemized) with its
match status, letting the UI render the "Missing / Weak Areas" list from
master-prompt §11 directly.

**Route**: `GET /api/job-descriptions/{id}/match` — ownership-checked,
404s if the JD has no `analysis` yet (client should call `/analyze`
first) or if the user has no resume yet (`{"error": {"message": "Upload
a resume first"}}`, distinct from the JD-not-analyzed case). No caching;
computed fresh from `db` on every call — cheap enough (~milliseconds,
no I/O beyond the two existing row reads) that this is not a concern.

**Testing**: this is where the spec gets real unit-test coverage — pure
function, no mocks needed. Cases: perfect match, no match, partial/weak
matches via synonyms, missing experience-requirement text (no extractable
number), empty resume sections, empty JD analysis lists, category weight
sum sanity check (weights sum to 1.0, guarded by a test so a future edit
can't silently unbalance them).

## 4. Resume ATS Score (Pure Python)

New module `backend/app/core/ats_score.py`, same pure-function shape:
`(resume_profile: dict) -> AtsScoreResult`.

Deterministic checks against `structured_profile`, each worth points
toward a 0–100 total (weights are constants, same YAGNI stance as §3):

- **Contact info complete** (20%): `personal_information.email` and
  `.phone` both present and non-empty.
- **Core sections present** (25%): `experience`, `education`, `skills`
  are all non-empty.
- **Summary present** (10%): `summary` is non-empty.
- **Quantified/action-oriented bullets** (25%): of all
  `experience[].description` lines, what fraction contain either a digit
  (a metric) or start with a common action verb (a small static list —
  "led", "built", "designed", "improved", "managed", "developed", etc.).
  Below a threshold fraction, specific offending entries are flagged.
- **Length sanity** (10%): total resume text length falls in a reasonable
  range (not near-empty, not absurdly long) — a proxy for "1-2 pages",
  since page count isn't knowable from parsed text alone.
- **No placeholder/empty required sections** (10%): none of
  `experience`/`education` entries have every field null (a sign of a
  parsing gap the user hasn't fixed in the editor yet).

**Output shape**:

```json
{
  "score": 78,
  "issues": [
    {"check": "quantified_bullets", "message": "3 of 8 experience bullets have no metric or action verb", "severity": "warning"},
    {"check": "summary", "message": "No professional summary found", "severity": "warning"}
  ]
}
```

**Route**: `GET /api/resume/ats-score` — 404s if the user has no resume.
No caching (same reasoning as match scoring — cheap, always fresh).

**Testing**: pure function, full deterministic coverage — perfect resume,
missing-everything resume, borderline bullet-quality cases, empty-profile
edge case.

## 5. Frontend

**Types** (append to `lib/types.ts`):
```typescript
export type JdRequirementStatus = "strong" | "weak" | "missing";
export type MatchResult = {
  overall_score: number;
  categories: Record<string, number>;
  requirements: { text: string; category: string; status: JdRequirementStatus }[];
};
export type AtsIssue = { check: string; message: string; severity: "warning" };
export type AtsScoreResult = { score: number; issues: AtsIssue[] };
```

**Proxy routes**: `POST /api/job-descriptions/[id]/analyze` (csrf),
`GET /api/job-descriptions/[id]/match`, `GET /api/resume/ats-score` — same
`proxyToBackend`/`serverGet` patterns as every existing route.

**JD detail page** (`/job-descriptions/[id]`, existing from Spec 2): adds
an "Analyze Match" button (client component). Click → calls `/analyze` if
`analysis` isn't already present (the detail `GET` response now includes
whether `analysis`/`analyzed_at` exist, so the page knows without a round
trip) → then calls `/match` → renders inline below the raw JD text: overall
score, a bar per category, and the missing/weak/strong requirement list
grouped by status. A small "Re-analyze" link re-runs `/analyze?force=true`
for the rare case the user wants to force a redo.

**Resume page** (`/resume`, existing from Spec 1): adds an ATS score panel
— score + issue list — always visible, no button, fetched server-side
alongside the existing resume data.

**Empty states**: JD detail page, before any resume exists — the "Analyze
Match" button is disabled with a tooltip/inline note ("Upload a resume
first"), not a route error. Resume page, if the ATS section returns no
issues, shows a green "No issues found" state rather than an empty list.

## 6. Testing & Out of Scope Summary

Backend: pure-Python unit tests for `matching.py` and `ats_score.py` (the
bulk of this spec's coverage, genuinely comprehensive since no mocking is
needed), route-level tests with a fake `LLMProvider` for the analyze
endpoint's caching/force/ownership/CSRF/malformed-response behavior, and
one skip-if-no-key real integration test proving the actual Anthropic call
works end to end. Frontend: unit tests for any pure formatting helpers
(score-to-color-band mapping, category-label formatting); no test for the
LLM path itself.

Out of scope (Spec 4 and later): resume tailoring/generation, PDF
export, resume versioning, admin-configurable match weights, an
LLM-generated match narrative, multiple resumes per user, re-running
match automatically on resume save (user revisits the JD page instead).
