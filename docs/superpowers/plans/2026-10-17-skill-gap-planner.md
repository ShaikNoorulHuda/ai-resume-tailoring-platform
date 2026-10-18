# Skill-Gap Planner + "Transit Map" Video Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rank the skills a user's saved, applied and pasted jobs ask for by how many of those jobs each skill would lift into Strong Match (70+) or Apply First (85+), show it on a new Skill Planner page, and make a ~90 s voiced "Transit Map" video whose every number comes from a real `/api/skill-gaps` response.

**Architecture:** A pure module `backend/app/core/skill_gaps.py` re-runs the existing deterministic matcher (`compute_job_match` for jobs, `compute_match` for unlinked pasted job descriptions) on a deep copy of the resume profile with one candidate skill added under `skills["_planner"]`. A precomputed `ResumeIndex` (added to `app/core/matching.py`, proven score-identical) makes those counterfactual re-scores cheap. `GET /api/skill-gaps` (`backend/app/api/skill_gaps.py`) does the DB reads and returns the ranking, per-job band moves and a greedy three-skill learning path. A server-rendered Next.js page `/skill-planner` displays it, and a seekable HTML timeline in `video/` is rendered to MP4 with the existing `render.py`/`narrate.py` pipeline.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy, slowapi, Pydantic v2, pytest (backend). Next.js 16.3.3 App Router, React 19, Tailwind v4 + shadcn UI kit, lucide-react, Vitest + Testing Library, Playwright (frontend). Playwright for Python + ffmpeg + Piper `en_GB-cori-high` (video).

## Global Constraints

Every task's requirements implicitly include this whole section.

### Repo, branch, commits

- Repo: `E:\career-intel-platform` (Git Bash: `/e/career-intel-platform`). Plan written against master `ea5984a`.
- Branch `feat/skill-gap-planner` is created off master at execution time (Task 1, Step 0). Every task commits on that branch. **Never push** (the repo has no remote). Task 13 merges to master with `--no-ff`.
- Commit recipe (use exactly this; replace `<files>` and `<message>`):
  ```
  cd /e/career-intel-platform && git add <files> && git -c user.name="Noorulhuda Shaik" -c user.email=noorulshaffi@gmail.com commit -q -F - <<'EOF'
  <message>

  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01UWCQJkzrqBGpoUS7H8MYvj
  EOF
  ```
- Edit text files only with the Edit/Write tools. Never with PowerShell `Get-Content`/`Set-Content` (they re-encode files).
- Backend commands run from `backend/` with the venv interpreter: `cd /e/career-intel-platform/backend && ./venv/Scripts/python -m pytest -q -p no:cacheprovider <paths>`. `tests/conftest.py` already pins `JWT_SECRET`, `DATABASE_URL`, `AI_PROVIDER` and `JOB_PROVIDER`.
- Frontend commands run from `frontend/`: `npx tsc --noEmit`, `npx eslint --max-warnings=0 src`, `npx vitest run`, `npx next build`, `npx playwright test`.
- Full gate: `powershell -ExecutionPolicy Bypass -File scripts\check.ps1` (pytest, tsc, eslint, vitest, next build) and `... check.ps1 -E2E` (Playwright instead of the bare build). Before this change it was green with **1019 pytest, tsc, eslint, 145 vitest, next build**. It must stay green, and pytest must stay at **0 warnings** (register any new marker in `backend/pytest.ini`).
- Shell environment: `run_in_background: true` Bash calls have **no network** here, and that includes localhost HTTP. Run every server, test and HTTP call in a **foreground** call (timeout up to 600000 ms). Never sleep-poll. A script that needs servers starts them as its own child processes, as `frontend/playwright.config.ts` does, and stops them itself.
- Frontend: Next.js 16 has breaking changes (`frontend/AGENTS.md`). Before writing page or route code, read the relevant guide in `frontend/node_modules/next/dist/docs/`. `params` and `searchParams` are Promises in this version.
- **UI and video HTML tasks (5, 6 and 11):** before writing any UI or video HTML code, invoke the skills `dataviz`, `frontend-design:frontend-design`, `ui-ux-pro-max:ui-ux-pro-max` and `web-design-guidelines` with the Skill tool, and apply their guidance. Do not change the text, roles, labels or props that the task's tests assert.

### Product rules (from the spec, verbatim values)

- Strong Match is a score of 70 or more and Apply First is 85 or more. They are the existing `app.core.application_priority.priority_for_score` bands: Apply First ≥85, Strong Match ≥70, Consider ≥55, Stretch ≥40, Low Match below 40.
- Scope of jobs:
  - jobs with a `JobState` row for the user where `state = "saved"` or `application_status` is set, and an analysis;
  - plus the user's pasted or URL `JobDescription` rows with `analysis`, including ones with no linked job;
  - a job description is counted once: a pasted JD linked to an in-scope job is not counted twice;
  - jobs without an analysis are reported as "N jobs not analysed yet", each with a link, and are not scored;
  - capped at the **200** most recently updated, with the cap stated in the response.
- Candidate skills:
  - requirements with `category` in {`skills`, `technology`} and `status == "missing"`;
  - merged with the matcher's own `_normalize` and abbreviation handling ("PyTorch" = "pytorch", "K8s" = "kubernetes");
  - anything in `_flatten_skills(resume_profile)` is dropped;
  - ranked by jobs asking, top **15** kept, with up to **3** original requirement texts each (the ad wording).
- Ranking sort order: `jobs_to_strong` desc, then `avg_gain` desc, then the skill name.
- Learning path: greedy, **3** steps, stops early when no remaining skill moves any job.
- No LLM calls. No cross-request cache. The CV and profile are never changed.
- Performance budget: **100 jobs × 15 skills plus a 3-step path in under 2 s** on this machine (marked test).
- API: `GET /api/skill-gaps`. Auth required and reads only the caller's rows. The existing rate limiter applies. With no resume profile it returns 409 with "Upload or build your resume first". With no jobs in scope it returns 200 with empty lists and a hint to save jobs.
- Page: `frontend/src/app/(app)/skill-planner/page.tsx`, with sidebar item "Skill Planner" after "Applications". Header line: "If you learned one more skill, which jobs would move?" It uses the existing UI kit and tokens. The transit-map look is for the video only.

### Honesty rules (spec, verbatim)

- Copy says "if you learned" and "would", never "you match".
- Nothing on this page writes to the profile or CV. A test asserts the profile row is unchanged after the call.
- A skill is excluded only when the matcher already sees it. Skills the user has but has not written down are
  added through "I have this", which already has its own rules.

The spec's goals add:
- every number is a counterfactual ("if you learned X");
- the CV and profile are never changed;
- skills the user already has go through the existing "I have this" attestation flow.

Never fabricate skills, metrics or claims. Use only the user's real profile and resume data and real job-ad text, in code, tests, copy, docs and the video.

### Measured numbers this plan relies on (from the prototype; no new profiling)

All of these were recorded under cProfile, which inflates wall time severalfold on call-heavy code. They are relative evidence, not wall-clock budgets.
- **Unindexed matcher** (`sgp/out.prof`): `baseline()` over 34 real analysed items (the local resume, the JDs in `career_intel.db`, and `DEMO_JOBS`) took **5.06 s**. `compute_match` took 4.75 s cumulative, about **140 ms per call**. `evidence.stem` was called 187,299 times (3.32 s).
- **Indexed matcher** (`sgp/o2.prof`): the same 34 items through the resume-index variant took **0.208 s**, about **6 ms per call**, roughly **23× faster**. `sgp/perf3.py` asserted `overall_score` and `requirements` identical to `compute_match` for all 34, and asserted that the extended index equals the re-indexed profile.
- **Prototype planner on the 100-job perf fixture**, indexed but without a keyword cache (`proto/o.prof`):
  - **7.25 s** in total;
  - **884** `match_item` calls: 100 baseline calls plus 784 re-scores across **60** `simulate` calls (15 for the ranking, 15+14+13 for the path's re-ranks, and 3 for the chosen-skill simulations);
  - `job_keywords` took **2.92 s (40%)**, recomputed on every call even though it depends only on the job;
  - `keyword_coverage` took 1.40 s;
  - `job_keys` took 1.08 s over 100 calls;
  - `learning_path` took 4.01 s.
- There is no wall-clock figure for the indexed planner. The prototype's `matching.py` raises `TypeError: _score_prose_overlap() got an unexpected keyword argument 'text_tokens'`, so the one allowed timing run failed. Task 3's perf test is the first wall-clock measurement. If it measures 2.0 s or more, stop and report the number. Do not loosen the budget.

### Decisions taken from those numbers

1. **Adopt the resume index** (Task 1). Without it, 884 calls × ~140 ms (cProfiled) is about two minutes, which is far outside 2 s.
2. **Pass each job's `job_keywords` through, computed once per job per request** (Task 1 adds the `keywords=` parameter; Task 2 computes it in `baseline`). This removes the 40% hot spot. The spec allows it ("cache each job's parsed analysis inside one request").
3. **`learning_path` reuses `plan`'s own ranking for step 1, and takes each chosen skill's new scores from its `band_moves`** (Task 3). That cuts the simulate calls from 60 to 42 (15 + 14 + 13). Every job whose score changes is in `band_moves` by construction, so the result is identical.
4. **Caps:**
   - `MAX_JOBS = 200` and `CANDIDATE_LIMIT = 15`, both from the spec;
   - `PATH_STEPS = 3` and `AD_WORDING_LIMIT = 3`;
   - `MAX_SKILL_WORDS = 4`, the same 4-word rule as `matching._atomic` and `keywords._MAX_WORDS`, so a candidate is always a term the matcher scores as one unit and never a whole sentence.

### Spec ambiguities resolved here

- **Which analysis a tracked job uses:** `Job.analysis`, which is what `app/api/jobs.py` scores everywhere else. If that is missing, the newest analysed `JobDescription` of the same user with `job_id == job.id` is used. A JD whose `job_id` is an in-scope job is not counted again. A JD linked to an out-of-scope job counts as its own item, scored with `compute_match` as on its own page.
- **"Most recently updated":** `JobState.updated_at` for jobs, and `JobDescription.analyzed_at or created_at` for JDs, since JDs have no `updated_at`.
- **Analyse links:** `/jobs/{id}` for a job, since its detail page analyses on open, and `/job-descriptions/{id}` for a JD. Band-move rows link the same way.
- **"I already have this"** links to the skill-evidence editor on `/resume` at `/resume#skill-evidence`. Task 6 adds `id="skill-evidence"` to that existing section of `ResumeEditor.tsx`.
- **The cap is stated** as `"cap": 200` plus `"capped": bool`. **The empty-state hint** is a `"hint"` string (otherwise `null`).
- **No Next.js proxy route:** the page is a server component and calls the backend through `serverGet`, so YAGNI applies.
- **The perf test is registered as `perf`** in `backend/pytest.ini` and runs in `check.ps1`. CI deselects it (`-m "not perf"`), because the budget is "on this machine".
- **Video data privacy:** `video/data/` is git-ignored, like `video/assets/`, because it holds real saved-job titles and companies. Its JSON is regenerated by Task 9.

### Shared contract: `GET /api/skill-gaps` → `{"data": SkillGaps, "error": null}`

```json
{
  "jobs_considered": 42,
  "jobs_unanalysed": [{"id": "uuid", "kind": "job", "title": "ML Engineer", "analyse_url": "/jobs/uuid"}],
  "capped": false,
  "cap": 200,
  "current_bands": {"Apply First": 3, "Strong Match": 9, "Consider": 14, "Stretch": 11, "Low Match": 5},
  "skills": [{
    "key": "kubernetes", "skill": "Kubernetes", "jobs_asking": 12, "jobs_to_strong": 5, "jobs_to_apply_first": 1,
    "avg_gain": 6.4,
    "band_moves": [{"job_id": "uuid", "title": "...", "company": "Acme", "url": "/jobs/uuid",
                    "from": "Consider", "to": "Strong Match", "before": 66, "after": 74}],
    "ad_wording": ["Experience deploying on Kubernetes"]
  }],
  "path": [{"skill": "Kubernetes", "new_strong": 5, "cumulative_strong": 14}],
  "hint": null
}
```

- `kind` is `"job" | "jd"`. `company` is `null` for a JD. `current_bands` always has all five keys in the order Apply First, Strong Match, Consider, Stretch, Low Match.
- `band_moves` lists every job that asks for the skill or whose score changes, biggest gain first.
- `cumulative_strong` counts every job at 70+ after learning this stop and all the earlier ones.
- `hint` is a string only when nothing at all is in scope (no analysed and no unanalysed items).

---

## Task index

Execution order is top to bottom. Parallel options:
- **Task 5 can run in a separate worktree in parallel with Tasks 1–4.** It needs only the shared contract above. Create its worktree branch `feat/skill-gap-planner-ui` from `feat/skill-gap-planner` right after Task 1 Step 0. When both are done, merge it back with `git merge --no-ff feat/skill-gap-planner-ui`, using the commit recipe via `--no-commit` and then `commit -F -`, before Task 6 starts.
- **Tasks 7 and 8 can run in parallel** after Task 6, also with a worktree branch merged back the same way. They touch disjoint files.

Everything else is sequential, because each video task reads the previous task's outputs.

1. Task 1: Resume index and keyword pass-through in the matcher
2. Task 2: Skill-gap core: candidates, simulation and ranking
3. Task 3: Learning path, plan and the performance budget
4. Task 4: `GET /api/skill-gaps` API
5. Task 5: Skill Planner view component and types (parallel with 1–4)
6. Task 6: Skill Planner page, sidebar item and skill-evidence anchor
7. Task 7: Playwright journey (parallel with 8)
8. Task 8: Docs, version and CI (parallel with 7)
9. Task 9: Video capture: real API response, proof counts and screenshot
10. Task 10: Video narration: cue builder, script and narrate.py options
11. Task 11: Video timeline HTML ("Transit Map")
12. Task 12: Video render, voice and mux
13. Task 13: Final verification and `--no-ff` merge

---

### Task 1: Resume index and keyword pass-through in the matcher

The planner re-scores one resume (plus one added skill) against many jobs. Today `compute_match` re-tokenises the whole resume and re-derives the job's keywords on every call. This task lets a caller compute both once. Scores must stay **bit-identical**: with no new arguments, every existing caller behaves exactly as before.

**Files:**
- Modify: `backend/app/core/matching.py`: imports (lines 1-4), `_status` (55-87), `_score_terms` (90-114), `_score_prose_overlap` (218-230), and `compute_match` (270-321); add `ResumeIndex`, `index_resume`, `extend_index`, `_skill_tokens`, `_prose_overlap`
- Modify: `backend/app/core/job_matching.py`: import (line 1) and `compute_job_match` (57-69)
- Modify: `backend/app/core/keywords.py`: `keyword_coverage` (211-217)
- Create: `backend/tests/test_matching_index.py`

**Interfaces:**
- Consumes: nothing new (existing `_flatten_skills`, `_full_resume_text`, `_experience_text`, `content_tokens`, `cv_segments`, `job_keywords`, `_segment_stems`, `_SEGMENT_SPLIT`).
- Produces (later tasks import these exact names):
  - `matching.ResumeIndex`: frozen dataclass with fields `terms: frozenset[str]`, `skill_tokens: frozenset[str]`, `text_tokens: frozenset[str]`, `segment_stems: tuple[set[str], ...]` and `experience_tokens: frozenset[str]`
  - `matching.index_resume(profile: dict) -> ResumeIndex`
  - `matching.extend_index(index: ResumeIndex, skills: list[str]) -> ResumeIndex`
  - `matching.compute_match(resume_profile: dict, jd_analysis: dict, index: ResumeIndex | None = None, keywords: list[str] | None = None) -> dict`
  - `job_matching.compute_job_match(resume_profile: dict, user_profile: dict, job: Job, jd_analysis: dict, index: ResumeIndex | None = None, keywords: list[str] | None = None) -> dict`
  - `keywords.keyword_coverage(segments: list[str] | str | list[set[str]], keywords: list[str]) -> dict`, which also accepts precomputed `_segment_stems` output

- [ ] **Step 0: Create the feature branch**

```bash
cd /e/career-intel-platform && git status --short && git checkout master && git checkout -b feat/skill-gap-planner && git log --oneline -1
```
Expected: an empty status (stop and ask if the tree is dirty), then `Switched to a new branch 'feat/skill-gap-planner'`, then the plan commit on top of `ea5984a`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_matching_index.py`:

```python
import copy

from app.core.job_matching import compute_job_match
from app.core.keywords import _segment_stems, cv_segments, job_keywords, keyword_coverage
from app.core.matching import compute_match, extend_index, index_resume
from app.models.job import Job

PROFILE = {
    "summary": "Data engineer building batch and streaming pipelines; LLM-based tooling for analysts.",
    "key_skills": ["Python", "Airflow"],
    "experience": [
        {"title": "Data Engineer", "company": "Acme", "start_date": "2019", "end_date": "Present",
         "description": "Built ETL pipelines in Python and Airflow.\nModelled warehouse tables in dbt."},
        {"title": "Analyst", "company": "Beta", "start_date": "2016", "end_date": "2019",
         "description": "Reported KPIs to stakeholders using SQL and Excel."},
    ],
    "education": [{"degree": "BSc Computer Science", "institution": "Leeds"}],
    "projects": ["Churn model | Trained gradient boosting on 2M rows"],
    "skills": {
        "programming": ["Python", "R and SQL"], "data": ["Airflow", "dbt"],
        "cloud": ["AWS (Glue, Athena)"], "ai_ml": ["Generative AI (LLMs, RAG)"], "databases": ["PostgreSQL"], "tools": [],
    },
    "certifications": ["AWS Certified Data Engineer"], "achievements": [], "soft_skills": ["Mentoring"],
    "languages": ["English"],
    "skill_evidence": {"e0": {"skills": ["Airflow"], "notes": ["Tracked experiments in MLflow"]}},
}

ANALYSES = [
    {
        "required_skills": ["Python", "Kubernetes", "hands-on experience with vLLM, SGLang or TGI"],
        "preferred_skills": ["Terraform"], "technologies": ["Docker", "AWS"],
        "responsibilities": ["Build data pipelines", "Mentor junior engineers"],
        "experience_requirements": ["3+ years of data engineering"],
        "education_requirements": ["Bachelor's degree in Computer Science"],
        "keywords": ["pipelines", "LLMs"], "ats_keywords": ["Airflow", "Kubernetes"],
    },
    {"required_skills": ["SQL"], "preferred_skills": [], "technologies": [], "responsibilities": [],
     "experience_requirements": [], "education_requirements": [], "keywords": []},
    {"required_skills": [], "preferred_skills": [], "technologies": ["k8s"], "responsibilities": [],
     "experience_requirements": [], "education_requirements": ["PhD in Physics"], "keywords": ["NLP"]},
    {},
]


def _segment_multiset(index) -> list[tuple[str, ...]]:
    return sorted(tuple(sorted(s)) for s in index.segment_stems)


def test_compute_match_with_an_index_returns_exactly_the_same_result():
    index = index_resume(PROFILE)
    for analysis in ANALYSES:
        assert compute_match(PROFILE, analysis, index) == compute_match(PROFILE, analysis)


def test_compute_match_with_precomputed_keywords_returns_exactly_the_same_result():
    index = index_resume(PROFILE)
    for analysis in ANALYSES:
        expected = compute_match(PROFILE, analysis)
        assert compute_match(PROFILE, analysis, index, job_keywords(analysis)) == expected
        assert compute_match(PROFILE, analysis, keywords=job_keywords(analysis)) == expected


def test_compute_match_on_an_empty_profile_is_unchanged_by_the_index():
    empty = {"skills": {}}
    for analysis in ANALYSES:
        assert compute_match(empty, analysis, index_resume(empty)) == compute_match(empty, analysis)


def test_compute_job_match_passes_the_index_and_keywords_through_unchanged():
    job = Job(source="adzuna", external_id="1", title="Engineer", company="Acme", location="London",
              description="x", requirements=[], skills=[], url="https://example.com/1")
    user = {"remote_preference": None, "preferred_cities": ["London"], "preferred_countries": [],
            "salary_min": None, "salary_currency": None}
    index = index_resume(PROFILE)
    for analysis in ANALYSES:
        expected = compute_job_match(PROFILE, user, job, analysis)
        assert compute_job_match(PROFILE, user, job, analysis, index) == expected
        assert compute_job_match(PROFILE, user, job, analysis, index, job_keywords(analysis)) == expected


def test_extend_index_equals_indexing_the_profile_with_the_skills_added():
    added = ["Kubernetes", "K8s", "Generative AI (LLMs)", "CI/CD; GitHub Actions"]
    extended_profile = copy.deepcopy(PROFILE)
    extended_profile["skills"]["_planner"] = list(added)

    extended = extend_index(index_resume(PROFILE), added)
    rebuilt = index_resume(extended_profile)

    assert extended.terms == rebuilt.terms
    assert extended.skill_tokens == rebuilt.skill_tokens
    assert extended.text_tokens == rebuilt.text_tokens
    assert extended.experience_tokens == rebuilt.experience_tokens
    assert _segment_multiset(extended) == _segment_multiset(rebuilt)
    for analysis in ANALYSES:
        assert compute_match(extended_profile, analysis, extended) == compute_match(extended_profile, analysis)


def test_extend_index_does_not_change_the_index_it_was_given():
    index = index_resume(PROFILE)
    terms_before = set(index.terms)
    segments_before = len(index.segment_stems)
    extend_index(index, ["Kubernetes"])
    assert set(index.terms) == terms_before
    assert len(index.segment_stems) == segments_before


def test_keyword_coverage_accepts_precomputed_segment_stems():
    segments = cv_segments(PROFILE)
    keywords = ["Airflow", "Kubernetes", "Natural Language Processing", "LLMs"]
    assert keyword_coverage(_segment_stems(segments), keywords) == keyword_coverage(segments, keywords)
    assert keyword_coverage([], keywords) == keyword_coverage("", keywords)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd /e/career-intel-platform/backend && ./venv/Scripts/python -m pytest -q -p no:cacheprovider tests/test_matching_index.py`
Expected: collection error `ImportError: cannot import name 'extend_index' from 'app.core.matching'`.

- [ ] **Step 3: Implement the index in `backend/app/core/matching.py`**

Replace the imports at lines 1-4 with:

```python
import re
from dataclasses import dataclass

from app.core.evidence import STOPWORDS, content_tokens, stem
from app.core.keywords import _SEGMENT_SPLIT, _fragments, _segment_stems, cv_segments, job_keywords, keyword_coverage
```

Replace the whole `_status` function (lines 55-87) with:

```python
def _skill_tokens(resume_terms: set[str] | frozenset[str]) -> set[str]:
    """Content tokens of every listed skill, abbreviations expanded."""
    out: set[str] = set()
    for resume_term in resume_terms:
        out |= _tokens(resume_term) | _abbreviation_tokens(resume_term)
    return out


def _status(
    jd_term: str,
    resume_terms: set[str],
    resume_text_tokens: set[str] | None = None,
    skill_tokens: set[str] | frozenset[str] | None = None,
) -> str:
    """strong: the JD term (or its synonym) is a listed skill, or every
    content token of a short JD phrase is covered by the listed skills'
    own tokens ("SQL" is covered by "R and SQL", "Python" by "Python 3").
    weak: at least half its content tokens are covered by the skills list,
    or by the rest of the resume's prose (`resume_text_tokens`).
    missing: otherwise. `skill_tokens` is `_skill_tokens(resume_terms)`,
    passed in by callers that score many terms against one resume."""
    norm = _normalize(jd_term)
    if norm in resume_terms:
        return "strong"
    jd_tokens = _tokens(norm)
    if not jd_tokens:
        return "missing"
    if skill_tokens is None:
        skill_tokens = _skill_tokens(resume_terms)
    covered = jd_tokens & skill_tokens
    if len(jd_tokens) <= 4 and covered == jd_tokens:
        return "strong"
    if len(covered) / len(jd_tokens) >= 0.5:
        return "weak"
    if resume_text_tokens:
        if norm != jd_term.strip().lower():
            # An abbreviation: the prose must name it ("AWS") or spell all of
            # it out -- half of "amazon web services" is just "web services".
            short, long_form = content_tokens(jd_term), content_tokens(norm)
            if (short and short <= resume_text_tokens) or (long_form and long_form <= resume_text_tokens):
                return "weak"
            return "missing"
        stemmed = content_tokens(norm)
        if stemmed and len(stemmed & resume_text_tokens) / len(stemmed) >= 0.5:
            return "weak"
    return "missing"
```

Replace the whole `_score_terms` function (lines 90-114) with:

```python
def _score_terms(
    jd_terms: list[str],
    resume_terms: set[str],
    weight_map: dict[str, float] | None,
    category: str,
    resume_text_tokens: set[str] | None = None,
    skill_tokens: set[str] | frozenset[str] | None = None,
) -> tuple[float, list[dict]]:
    if not jd_terms:
        return 100.0, []

    if skill_tokens is None:
        skill_tokens = _skill_tokens(resume_terms)
    total_weight = 0.0
    matched_weight = 0.0
    requirements = []
    for term in jd_terms:
        weight = (weight_map or {}).get(term, 1.0)
        total_weight += weight
        status = _status(term, resume_terms, resume_text_tokens, skill_tokens)
        if status == "strong":
            matched_weight += weight
        elif status == "weak":
            matched_weight += weight * 0.5
        requirements.append({"text": term, "category": category, "status": status})

    score = (matched_weight / total_weight) * 100 if total_weight else 100.0
    return round(score, 10), requirements
```

Replace the whole `_score_prose_overlap` function (lines 218-230) with:

```python
def _score_prose_overlap(jd_phrases: list[str], text: str) -> float:
    return _prose_overlap([content_tokens(phrase) for phrase in jd_phrases], content_tokens(text))


def _prose_overlap(phrase_tokens: list[set[str]], text_tokens: set[str] | frozenset[str]) -> float:
    """`_score_prose_overlap` on already-tokenised phrases and text: the
    share of phrases at least half of whose content tokens appear."""
    if not phrase_tokens:
        return 100.0
    hits = 0
    for tokens in phrase_tokens:
        if not tokens:
            continue
        if len(tokens & text_tokens) / len(tokens) >= 0.5:
            hits += 1
    return round((hits / len(phrase_tokens)) * 100, 10)
```

Replace the line `def compute_match(resume_profile: dict, jd_analysis: dict) -> dict:` and the two lines after it (`resume_terms = ...` and `resume_text_tokens = ...`, lines 270-272) with the index block plus the new head of `compute_match`:

```python
@dataclass(frozen=True)
class ResumeIndex:
    """Everything compute_match derives from the resume alone, computed once
    so a caller scoring one resume against many jobs (the skill-gap planner)
    doesn't re-tokenise the whole resume for every job. Passing an index
    never changes a score: compute_match builds the same one itself when
    none is given."""

    terms: frozenset[str]
    skill_tokens: frozenset[str]
    text_tokens: frozenset[str]
    segment_stems: tuple[set[str], ...]
    experience_tokens: frozenset[str]


def index_resume(profile: dict) -> ResumeIndex:
    terms = frozenset(_flatten_skills(profile))
    return ResumeIndex(
        terms=terms,
        skill_tokens=frozenset(_skill_tokens(terms)),
        text_tokens=frozenset(content_tokens(_full_resume_text(profile))),
        segment_stems=tuple(_segment_stems(cv_segments(profile))),
        experience_tokens=frozenset(content_tokens(_experience_text(profile))),
    )


def extend_index(index: ResumeIndex, skills: list[str]) -> ResumeIndex:
    """The index of the same profile with `skills` appended to one of its
    skills lists -- equal to `index_resume` of that profile, without
    re-reading the rest of the resume. Skills never touch the experience
    text, so `experience_tokens` carries over. `index` is not modified."""
    new_terms = {_normalize(s) for s in skills if _normalize(s)}
    text_tokens: set[str] = set()
    segments: list[str] = []
    for skill in skills:
        text_tokens |= content_tokens(skill)
        segments += [s for s in _SEGMENT_SPLIT.split(skill) if s.strip()]
    return ResumeIndex(
        terms=index.terms | new_terms,
        skill_tokens=index.skill_tokens | _skill_tokens(new_terms),
        text_tokens=index.text_tokens | text_tokens,
        segment_stems=index.segment_stems + tuple(_segment_stems(segments)),
        experience_tokens=index.experience_tokens,
    )


def compute_match(
    resume_profile: dict,
    jd_analysis: dict,
    index: ResumeIndex | None = None,
    keywords: list[str] | None = None,
) -> dict:
    """`index` must be `index_resume(resume_profile)` (or an equal
    `extend_index` result) and `keywords` must be `job_keywords(jd_analysis)`;
    omit either and it is computed here. Neither ever changes the result."""
    if index is None:
        index = index_resume(resume_profile)
    if keywords is None:
        keywords = job_keywords(jd_analysis)
    resume_terms = set(index.terms)
    resume_text_tokens = set(index.text_tokens)
```

In the rest of `compute_match`, make exactly these four changes:
1. In the `skills_score, skills_reqs = _score_terms(` call, replace the argument line `resume_text_tokens=resume_text_tokens,` with `resume_text_tokens=resume_text_tokens, skill_tokens=index.skill_tokens,`.
2. Make the same replacement in the `tech_score, tech_reqs = _score_terms(` call.
3. Replace `resp_score = _score_prose_overlap(jd_analysis.get("responsibilities", []), _experience_text(resume_profile))` with:
   ```python
   resp_score = _prose_overlap(
       [content_tokens(phrase) for phrase in jd_analysis.get("responsibilities", [])], index.experience_tokens
   )
   ```
4. Replace `keyword_match = keyword_coverage(cv_segments(resume_profile), job_keywords(jd_analysis))` with `keyword_match = keyword_coverage(list(index.segment_stems), keywords)`.

(The prototype in the scratchpad called `_score_prose_overlap(..., text_tokens=...)`, which raised a TypeError. Change 3 is the fix, so do not copy the prototype's line.)

- [ ] **Step 4: Accept precomputed stems in `backend/app/core/keywords.py`**

Replace the head of `keyword_coverage` (its `def` line, docstring and `stems = _segment_stems(segments)` line) with:

```python
def keyword_coverage(segments: list[str] | str | list[set[str]], keywords: list[str]) -> dict:
    """{"score": 0-100, "matched": [...], "missing": [...], "total": n} in the job's wording.
    `segments` may already be `_segment_stems` output (one set per segment)."""
    if segments and isinstance(segments, list) and isinstance(segments[0], set):
        stems = segments
    else:
        stems = _segment_stems(segments)  # type: ignore[arg-type]
```

Leave the rest of the function unchanged.

- [ ] **Step 5: Pass both through in `backend/app/core/job_matching.py`**

Change line 1 to `from app.core.matching import ResumeIndex, compute_match`, and replace the `def compute_job_match` line, its docstring and the `base = compute_match(...)` line with:

```python
def compute_job_match(
    resume_profile: dict,
    user_profile: dict,
    job: Job,
    jd_analysis: dict,
    index: ResumeIndex | None = None,
    keywords: list[str] | None = None,
) -> dict:
    """Wraps compute_match's 7 categories + requirements breakdown
    unchanged, adding `location`/`salary` on top and recombining with
    JOB_MATCH_WEIGHTS instead of matching.WEIGHTS. `index` and `keywords`
    are passed through to compute_match unchanged."""
    base = compute_match(resume_profile, jd_analysis, index, keywords)
```

- [ ] **Step 6: Run the new and existing matcher tests**

Run: `cd /e/career-intel-platform/backend && ./venv/Scripts/python -m pytest -q -p no:cacheprovider tests/test_matching_index.py tests/test_matching.py tests/test_job_matching.py tests/test_keywords.py tests/test_target_career_fit.py tests/test_jobs_match_route.py tests/test_job_description_match_route.py`
Expected: all pass, 0 failed, no warnings summary.

- [ ] **Step 7: Run the whole backend suite**

Run: `cd /e/career-intel-platform/backend && ./venv/Scripts/python -m pytest -q -p no:cacheprovider`
Expected: `1026 passed` (1019 plus the 7 new tests), no warnings.

- [ ] **Step 8: Commit**

```bash
cd /e/career-intel-platform && git add backend/app/core/matching.py backend/app/core/job_matching.py backend/app/core/keywords.py backend/tests/test_matching_index.py && git -c user.name="Noorulhuda Shaik" -c user.email=noorulshaffi@gmail.com commit -q -F - <<'EOF'
perf(matching): optional resume index and precomputed job keywords

compute_match/compute_job_match accept an index_resume() result and the
job's job_keywords(); omitted, both are computed as before. Scores are
bit-identical (tested), so every existing caller is unchanged.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UWCQJkzrqBGpoUS7H8MYvj
EOF
```

---

### Task 2: Skill-gap core: candidates, simulation and ranking

Pure functions over plain dicts, adopted from the prototype (`scratchpad/proto/app/core/skill_gaps.py`), plus the keyword pass-through. Task 3 appends `learning_path`, `current_bands` and `plan` to the same module.

**Files:**
- Create: `backend/app/core/skill_gaps.py`
- Create: `backend/tests/test_skill_gaps.py`

**Interfaces:**
- Consumes (Task 1): `ResumeIndex`, `index_resume(profile) -> ResumeIndex`, `extend_index(index, skills) -> ResumeIndex`, `compute_match(resume_profile, jd_analysis, index=None, keywords=None) -> dict` and `compute_job_match(resume_profile, user_profile, job, jd_analysis, index=None, keywords=None) -> dict`. Also uses the existing `priority_for_score(int) -> str`, `job_keywords(analysis) -> list[str]` and the matcher helpers `SYNONYMS`, `_normalize`, `_tokens`, `_abbreviation_tokens`, `_atomic`, `_flatten_skills`, `content_tokens`, `_stems`, `_expand` and `_fragments`.
- Produces (Tasks 3 and 4 rely on these exact names):
  - constants: `STRONG_MATCH_MIN = 70`, `APPLY_FIRST_MIN = 85`, `CANDIDATE_LIMIT = 15`, `PATH_STEPS = 3`, `MAX_JOBS = 200`, `AD_WORDING_LIMIT = 3`, `MAX_SKILL_WORDS = 4`, `PLANNER_SKILL_KEY = "_planner"` and `BAND_ORDER = ["Apply First", "Strong Match", "Consider", "Stretch", "Low Match"]`
  - a **job item** is `{"id": str, "kind": "job" | "jd", "title": str, "company": str | None, "url": str, "updated_at": datetime, "analysis": dict, "job_fields": {"location", "remote_type", "salary_max", "currency"} | None}`
  - `cap_jobs(items: list[dict], limit: int = MAX_JOBS) -> tuple[list[dict], bool]`
  - `match_item(resume_profile: dict, user_profile: dict, item: dict, index: ResumeIndex | None = None, keywords: list[str] | None = None) -> dict`
  - `skill_key(text: str) -> str`
  - `job_keys(analysis: dict) -> frozenset[str]`
  - `with_skills(resume_profile: dict, variants: list[str]) -> dict`
  - `baseline(resume_profile, user_profile, jobs, index=None) -> list[dict]`. Each entry ("match") is `{"job": item, "score": int, "band": str, "requirements": list[dict], "keys": frozenset[str], "job_keywords": list[str]}`.
  - `candidate_skills(matches, resume_profile, limit=CANDIDATE_LIMIT) -> list[dict]`. Each entry is `{"key", "skill", "variants", "jobs_asking", "job_ids", "ad_wording"}`.
  - `simulate(resume_profile, user_profile, matches, skills, index=None) -> list[dict]`. Each entry is `{"id", "before", "after", "band_before", "band_after", "rescored"}`.
  - `rank(resume_profile, user_profile, matches, candidates, index=None) -> list[dict]`. Each entry is `{"key", "skill", "jobs_asking", "jobs_to_strong", "jobs_to_apply_first", "avg_gain", "band_moves", "ad_wording"}`, and each band move is `{"job_id", "title", "company", "url", "from", "to", "before", "after"}`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_skill_gaps.py`. The fixture scores in the comments were checked by hand against `JOB_MATCH_WEIGHTS`. For example, t1 has skills 0, experience 100, responsibilities 100, technology 0, education 100, keywords 0, ATS 0, location 100 and salary 100, which gives 55.

```python
import copy
from datetime import datetime, timedelta, timezone

from app.core.application_priority import priority_for_score
from app.core.skill_gaps import (
    APPLY_FIRST_MIN,
    BAND_ORDER,
    MAX_JOBS,
    STRONG_MATCH_MIN,
    baseline,
    candidate_skills,
    cap_jobs,
    match_item,
    rank,
    simulate,
    skill_key,
    with_skills,
)

PROFILE = {
    "summary": "Data engineer who builds batch pipelines.",
    "experience": [{"title": "Data Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present",
                    "description": "Built ETL pipelines in Python and Airflow for reporting."}],
    "education": [], "projects": [],
    "skills": {"programming": ["Python"], "data": ["Airflow"], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "achievements": [], "soft_skills": [], "languages": [], "skill_evidence": {},
}
USER = {"remote_preference": None, "preferred_cities": [], "preferred_countries": [],
        "salary_min": None, "salary_currency": None}


def _analysis(required=(), preferred=(), tech=(), keywords=()):
    return {"required_skills": list(required), "preferred_skills": list(preferred), "technologies": list(tech),
            "responsibilities": [], "qualifications": [], "experience_requirements": [],
            "education_requirements": [], "certifications": [], "keywords": list(keywords), "soft_skills": []}


def _job(job_id, **analysis):
    return {"id": job_id, "kind": "job", "title": f"Job {job_id}", "company": "Co", "url": f"/jobs/{job_id}",
            "analysis": _analysis(**analysis),
            "job_fields": {"location": "London", "remote_type": None, "salary_max": None, "currency": None}}


def _jd(jd_id, **analysis):
    return {"id": jd_id, "kind": "jd", "title": f"JD {jd_id}", "company": None,
            "url": f"/job-descriptions/{jd_id}", "analysis": _analysis(**analysis), "job_fields": None}


JOBS = [
    _job("k1", required=["Python", "Kubernetes"]),                      # 84 Strong Match
    _job("k2", required=["Python", "Airflow", "Kubernetes"], tech=["Docker"]),  # 76 Strong Match
    _job("k3", required=["Python", "Kubernetes", "Terraform"]),         # 78 Strong Match
    _job("t1", required=["PyTorch"], tech=["pytorch"]),                 # 55 Consider
    _job("x1", required=["Excel"]),                                     # 67 Consider
    _jd("d1", required=["Python", "K8s"]),                              # 80 Strong Match (compute_match)
    _job("own", required=["Python", "Airflow"]),                        # 100 Apply First
    _job("s1", required=["Experience deploying services on Kubernetes in production"]),  # Strong Match
]


def _candidates(jobs=JOBS, profile=PROFILE):
    return candidate_skills(baseline(profile, USER, jobs), profile)


def _by_skill(ranked):
    return {r["skill"]: r for r in ranked}


def test_thresholds_match_the_app_bands():
    assert priority_for_score(STRONG_MATCH_MIN) == "Strong Match"
    assert priority_for_score(STRONG_MATCH_MIN - 1) == "Consider"
    assert priority_for_score(APPLY_FIRST_MIN) == "Apply First"
    assert BAND_ORDER == ["Apply First", "Strong Match", "Consider", "Stretch", "Low Match"]


def test_baseline_scores_jobs_with_job_match_and_unlinked_jds_with_plain_match():
    from app.core.keywords import job_keywords
    from app.core.matching import compute_match

    matches = baseline(PROFILE, USER, JOBS)
    by_id = {m["job"]["id"]: m for m in matches}
    assert [m["job"]["id"] for m in matches] == [j["id"] for j in JOBS]
    assert by_id["t1"]["score"] == 55 and by_id["t1"]["band"] == "Consider"
    assert by_id["own"]["score"] == 100 and by_id["own"]["band"] == "Apply First"
    assert by_id["d1"]["score"] == compute_match(PROFILE, JOBS[5]["analysis"])["overall_score"]
    assert by_id["k1"]["job_keywords"] == job_keywords(JOBS[0]["analysis"])


def test_candidates_merge_synonyms_and_case_and_rank_by_jobs_asking():
    cands = _candidates()
    assert [c["skill"] for c in cands] == ["Kubernetes", "Docker", "Excel", "PyTorch", "Terraform"]
    kube = cands[0]
    assert kube["key"] == "kubernetes"
    assert kube["variants"] == ["Kubernetes", "K8s"]
    assert kube["jobs_asking"] == 4
    assert kube["job_ids"] == ["k1", "k2", "k3", "d1"]
    torch = next(c for c in cands if c["key"] == "pytorch")
    assert torch["variants"] == ["PyTorch", "pytorch"]
    assert torch["jobs_asking"] == 1


def test_candidates_never_include_skills_the_matcher_already_sees():
    keys = {c["key"] for c in _candidates()}
    assert "python" not in keys and "airflow" not in keys

    profile = copy.deepcopy(PROFILE)
    profile["skills"]["tools"] = ["k8s"]
    assert "kubernetes" not in {c["key"] for c in _candidates(profile=profile)}


def test_candidates_skip_sentence_length_requirements():
    assert all(len(c["skill"].split()) <= 4 for c in _candidates())
    assert not any("deploying" in c["skill"] for c in _candidates())


def test_candidates_respect_the_limit():
    matches = baseline(PROFILE, USER, JOBS)
    assert len(candidate_skills(matches, PROFILE, limit=2)) == 2


def test_ad_wording_is_the_job_ads_own_phrase():
    jobs = [_job("a1", required=["Hands-on experience with Kubernetes, Helm and Terraform in production"])]
    kube = next(c for c in _candidates(jobs) if c["key"] == "kubernetes")
    assert kube["ad_wording"] == ["Hands-on experience with Kubernetes, Helm and Terraform in production"]


def test_skill_key_folds_case_abbreviations_and_plural_abbreviations():
    assert skill_key("PyTorch") == skill_key("pytorch") == "pytorch"
    assert skill_key("K8s") == "kubernetes"
    assert skill_key("LLMs") == skill_key("LLM") == "large language model"


def test_simulated_scores_equal_a_full_rescore_of_every_job():
    matches = baseline(PROFILE, USER, JOBS)
    for cand in candidate_skills(matches, PROFILE):
        full_profile = with_skills(PROFILE, cand["variants"])
        for match, sim in zip(matches, simulate(PROFILE, USER, matches, [cand])):
            assert sim["after"] == match_item(full_profile, USER, match["job"])["overall_score"], (cand["skill"], sim)


def test_unrelated_jobs_are_not_rescored_and_do_not_change():
    matches = baseline(PROFILE, USER, JOBS)
    kube = next(c for c in candidate_skills(matches, PROFILE) if c["key"] == "kubernetes")
    sims = {s["id"]: s for s in simulate(PROFILE, USER, matches, [kube])}
    for job_id in ("t1", "x1", "own"):
        assert sims[job_id]["rescored"] is False
        assert sims[job_id]["after"] == sims[job_id]["before"]
    assert sims["k1"]["rescored"] is True and sims["k1"]["after"] > sims["k1"]["before"]


def test_rank_reports_band_moves_and_counts():
    matches = baseline(PROFILE, USER, JOBS)
    ranked = rank(PROFILE, USER, matches, candidate_skills(matches, PROFILE))
    torch = _by_skill(ranked)["PyTorch"]
    assert torch["jobs_asking"] == 1
    assert torch["jobs_to_strong"] == 1
    assert torch["jobs_to_apply_first"] == 1
    assert torch["avg_gain"] == 45.0
    assert torch["band_moves"] == [{
        "job_id": "t1", "title": "Job t1", "company": "Co", "url": "/jobs/t1",
        "from": "Consider", "to": "Apply First", "before": 55, "after": 100,
    }]

    kube = _by_skill(ranked)["Kubernetes"]
    assert kube["jobs_to_strong"] == 0
    assert kube["jobs_to_apply_first"] == 4
    assert kube["avg_gain"] == 14.5  # (16 + 11 + 11 + 20) / 4
    assert [m["job_id"] for m in kube["band_moves"]] == ["d1", "k1", "k3", "k2"]
    assert kube["ad_wording"] == ["Kubernetes", "K8s"]
    for move in kube["band_moves"]:
        assert move["from"] == priority_for_score(move["before"])
        assert move["to"] == priority_for_score(move["after"])


def test_rank_sorts_by_jobs_to_strong_then_avg_gain_then_name():
    matches = baseline(PROFILE, USER, JOBS)
    ranked = rank(PROFILE, USER, matches, candidate_skills(matches, PROFILE))
    assert [r["skill"] for r in ranked] == ["PyTorch", "Excel", "Kubernetes", "Docker", "Terraform"]


def test_simulate_and_rank_never_mutate_the_profile():
    before = copy.deepcopy(PROFILE)
    matches = baseline(PROFILE, USER, JOBS)
    rank(PROFILE, USER, matches, candidate_skills(matches, PROFILE))
    assert PROFILE == before
    assert "_planner" not in PROFILE["skills"]


def test_with_skills_copies():
    out = with_skills(PROFILE, ["Kubernetes"])
    assert out["skills"]["_planner"] == ["Kubernetes"]
    assert "_planner" not in PROFILE["skills"]


def test_cap_keeps_the_200_most_recently_updated():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    items = [{**_job(f"j{i}"), "updated_at": start + timedelta(minutes=i)} for i in range(MAX_JOBS + 5)]
    kept, capped = cap_jobs(items)
    assert capped is True
    assert len(kept) == MAX_JOBS == 200
    assert kept[0]["id"] == f"j{MAX_JOBS + 4}"
    assert {"j0", "j1", "j2", "j3", "j4"}.isdisjoint({k["id"] for k in kept})

    kept, capped = cap_jobs(items[:3])
    assert capped is False and [k["id"] for k in kept] == ["j2", "j1", "j0"]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd /e/career-intel-platform/backend && ./venv/Scripts/python -m pytest -q -p no:cacheprovider tests/test_skill_gaps.py`
Expected: collection error `ModuleNotFoundError: No module named 'app.core.skill_gaps'`.

- [ ] **Step 3: Write `backend/app/core/skill_gaps.py`**

```python
"""Skill-gap planner: which one skill, if learned, would move the most of the
user's saved, applied and pasted jobs into Strong Match (70+) or Apply
First (85+)?

Pure functions over plain dicts; app/api/skill_gaps.py does every DB read.
Every number is a counterfactual: the deterministic matcher
(compute_job_match, or compute_match for a pasted job description with no
linked job) re-run on a deep copy of the resume profile with the skill
added under skills["_planner"]. The caller's profile is never modified,
nothing here writes anywhere, and no LLM is called.

A job item (built by the API layer) is a dict:
    {"id": str, "kind": "job" | "jd", "title": str, "company": str | None,
     "url": str, "updated_at": datetime, "analysis": dict,
     "job_fields": {"location", "remote_type", "salary_max", "currency"} | None}
`job_fields` is None for a pasted job description with no linked job.
"""

from __future__ import annotations

import copy
from types import SimpleNamespace

from app.core.application_priority import priority_for_score
from app.core.evidence import content_tokens
from app.core.job_matching import compute_job_match
from app.core.keywords import _expand, _fragments, _stems, job_keywords
from app.core.matching import (
    SYNONYMS,
    ResumeIndex,
    _abbreviation_tokens,
    _atomic,
    _flatten_skills,
    _normalize,
    _tokens,
    compute_match,
    extend_index,
    index_resume,
)

STRONG_MATCH_MIN = 70
APPLY_FIRST_MIN = 85
CANDIDATE_LIMIT = 15
PATH_STEPS = 3
MAX_JOBS = 200
AD_WORDING_LIMIT = 3
MAX_SKILL_WORDS = 4
PLANNER_SKILL_KEY = "_planner"
BAND_ORDER = ["Apply First", "Strong Match", "Consider", "Stretch", "Low Match"]

_CANDIDATE_CATEGORIES = {"skills", "technology"}
# Every analysis field a resume skill can influence: compute_match's skills
# and technology terms, and keywords.job_keywords' sources. Experience,
# education and responsibilities are scored against parts of the profile
# the planner never touches.
_SKILL_SENSITIVE_KEYS = ("required_skills", "preferred_skills", "technologies", "keywords", "ats_keywords")


def cap_jobs(items: list[dict], limit: int = MAX_JOBS) -> tuple[list[dict], bool]:
    """The `limit` most recently updated items (by item["updated_at"]),
    newest first, and whether any were cut."""
    ordered = sorted(items, key=lambda item: item["updated_at"], reverse=True)
    return ordered[:limit], len(ordered) > limit


def match_item(
    resume_profile: dict,
    user_profile: dict,
    item: dict,
    index: ResumeIndex | None = None,
    keywords: list[str] | None = None,
) -> dict:
    """The score the rest of the app shows for this item: compute_job_match
    for a job (location and salary included), compute_match for a pasted
    job description with no linked job (what its own page shows)."""
    if item.get("job_fields") is not None:
        job = SimpleNamespace(**item["job_fields"])
        return compute_job_match(resume_profile, user_profile, job, item["analysis"], index, keywords)  # type: ignore[arg-type]
    return compute_match(resume_profile, item["analysis"], index, keywords)


def skill_key(text: str) -> str:
    """The matcher's own normalisation (lower-case, known abbreviations to
    their long form), plus the plural `_abbreviation_tokens` accepts:
    "PyTorch" and "pytorch" merge, "K8s" becomes "kubernetes", "LLMs"
    becomes "large language model"."""
    key = _normalize(text)
    if key.endswith("s") and key[:-1] in SYNONYMS:
        key = SYNONYMS[key[:-1]]
    return key


def _match_keys(text: str) -> set[str]:
    """Every token form any matcher path compares, for `text` and its
    normalised form. Two strings whose keys don't intersect cannot change
    each other's score."""
    keys: set[str] = set()
    for form in {text, _normalize(text)}:
        stems = _stems(form)
        keys |= _tokens(form) | _abbreviation_tokens(form) | content_tokens(form) | stems | _expand(stems)
        keys.add(form.strip().lower())
    return keys


def job_keys(analysis: dict) -> frozenset[str]:
    """Match keys of every analysis string a resume skill can influence,
    including the atomic terms and keyword fragments the matcher splits
    them into. Computed once per job per request."""
    keys: set[str] = set()
    for field in _SKILL_SENSITIVE_KEYS:
        for text in analysis.get(field) or []:
            if not isinstance(text, str):
                continue
            for part in {text, *_atomic(text), *_fragments(text, curated=False)}:
                keys |= _match_keys(part)
    return frozenset(keys)


def with_skills(resume_profile: dict, variants: list[str]) -> dict:
    """A deep copy of the profile with `variants` appended under
    skills["_planner"]. The input is never modified."""
    profile = copy.deepcopy(resume_profile)
    skills = profile.get("skills")
    if not isinstance(skills, dict):
        skills = {}
        profile["skills"] = skills
    skills[PLANNER_SKILL_KEY] = list(skills.get(PLANNER_SKILL_KEY) or []) + list(variants)
    return profile


def baseline(
    resume_profile: dict, user_profile: dict, jobs: list[dict], index: ResumeIndex | None = None
) -> list[dict]:
    """One entry per job, same order: {"job": item, "score": int,
    "band": str, "requirements": list[dict], "keys": frozenset[str],
    "job_keywords": list[str]}. `job_keywords` depends only on the job, so
    it is computed here once and reused by every re-score in the request."""
    if index is None:
        index = index_resume(resume_profile)
    matches = []
    for item in jobs:
        keywords = job_keywords(item["analysis"])
        result = match_item(resume_profile, user_profile, item, index, keywords)
        matches.append({
            "job": item,
            "score": result["overall_score"],
            "band": priority_for_score(result["overall_score"]),
            "requirements": result["requirements"],
            "keys": job_keys(item["analysis"]),
            "job_keywords": keywords,
        })
    return matches


def _ad_sources(analysis: dict) -> dict[str, str]:
    """Requirement text -> the analysis string it came from, so ad wording
    is the job ad's own phrase, not the matcher's fragment of it."""
    sources: dict[str, str] = {}
    for field in ("required_skills", "preferred_skills"):
        for text in analysis.get(field) or []:
            for term in _atomic(text):
                sources.setdefault(term, text)
    for text in analysis.get("technologies") or []:
        sources.setdefault(text, text)
    return sources


def candidate_skills(matches: list[dict], resume_profile: dict, limit: int = CANDIDATE_LIMIT) -> list[dict]:
    """Missing skills/technology requirements of at most MAX_SKILL_WORDS
    words, merged by `skill_key`, minus anything the matcher already sees
    in the profile, ranked by how many jobs ask for them (then key). Each:
    {"key", "skill", "variants", "jobs_asking", "job_ids", "ad_wording"};
    `skill` is the wording the most jobs use, `variants` every wording."""
    owned = _flatten_skills(resume_profile)
    found: dict[str, dict] = {}
    for match in matches:
        sources = _ad_sources(match["job"]["analysis"])
        for req in match["requirements"]:
            if req["category"] not in _CANDIDATE_CATEGORIES or req["status"] != "missing":
                continue
            text = req["text"].strip()
            if not text or len(text.split()) > MAX_SKILL_WORDS:
                continue
            key = skill_key(text)
            if key in owned or _normalize(text) in owned:
                continue
            entry = found.setdefault(key, {"counts": {}, "job_ids": [], "ad_wording": []})
            entry["counts"][text] = entry["counts"].get(text, 0) + 1
            if match["job"]["id"] not in entry["job_ids"]:
                entry["job_ids"].append(match["job"]["id"])
            wording = sources.get(req["text"], text)
            if wording not in entry["ad_wording"] and len(entry["ad_wording"]) < AD_WORDING_LIMIT:
                entry["ad_wording"].append(wording)
    candidates = []
    for key, entry in found.items():
        variants = sorted(entry["counts"], key=lambda v: (-entry["counts"][v], v))
        candidates.append({
            "key": key,
            "skill": variants[0],
            "variants": variants,
            "jobs_asking": len(entry["job_ids"]),
            "job_ids": entry["job_ids"],
            "ad_wording": entry["ad_wording"],
        })
    candidates.sort(key=lambda c: (-c["jobs_asking"], c["key"]))
    return candidates[:limit]


def simulate(
    resume_profile: dict,
    user_profile: dict,
    matches: list[dict],
    skills: list[dict],
    index: ResumeIndex | None = None,
) -> list[dict]:
    """Per job, same order as `matches`: {"id", "before", "after",
    "band_before", "band_after", "rescored"} for `resume_profile` plus every
    variant of every skill in `skills`. Only jobs whose analysis shares a
    match key with one of the skills are re-scored; every other job keeps
    `after == before` (a skill a job does not ask for cannot change its
    score -- tests check this against a full re-score). `index` must be
    `index_resume(resume_profile)` if given."""
    if index is None:
        index = index_resume(resume_profile)
    variants = [v for skill in skills for v in skill["variants"]]
    profile = with_skills(resume_profile, variants)
    profile_index = extend_index(index, variants)
    keys: set[str] = set()
    for variant in variants:
        keys |= _match_keys(variant)
    out = []
    for match in matches:
        before = match["score"]
        rescored = bool(match["keys"] & keys)
        after = (
            match_item(profile, user_profile, match["job"], profile_index, match["job_keywords"])["overall_score"]
            if rescored
            else before
        )
        out.append({
            "id": match["job"]["id"],
            "before": before,
            "after": after,
            "band_before": priority_for_score(before),
            "band_after": priority_for_score(after),
            "rescored": rescored,
        })
    return out


def rank(
    resume_profile: dict,
    user_profile: dict,
    matches: list[dict],
    candidates: list[dict],
    index: ResumeIndex | None = None,
) -> list[dict]:
    """Each candidate's effect on its own: {"key", "skill", "jobs_asking",
    "jobs_to_strong", "jobs_to_apply_first", "avg_gain", "band_moves",
    "ad_wording"}. `band_moves` lists every job that asks for the skill or
    whose score changes, biggest gain first. Sorted by jobs_to_strong, then
    avg_gain (both descending), then skill name."""
    if index is None:
        index = index_resume(resume_profile)
    jobs_by_id = {m["job"]["id"]: m["job"] for m in matches}
    ranked = []
    for cand in candidates:
        asking = set(cand["job_ids"])
        sims = simulate(resume_profile, user_profile, matches, [cand], index)
        affected = [s for s in sims if s["id"] in asking or s["after"] != s["before"]]
        gains = [s["after"] - s["before"] for s in sims if s["id"] in asking]
        moves = [
            {
                "job_id": s["id"],
                "title": jobs_by_id[s["id"]]["title"],
                "company": jobs_by_id[s["id"]].get("company"),
                "url": jobs_by_id[s["id"]]["url"],
                "from": s["band_before"],
                "to": s["band_after"],
                "before": s["before"],
                "after": s["after"],
            }
            for s in affected
        ]
        moves.sort(key=lambda m: (-(m["after"] - m["before"]), -m["after"], m["title"]))
        ranked.append({
            "key": cand["key"],
            "skill": cand["skill"],
            "jobs_asking": cand["jobs_asking"],
            "jobs_to_strong": sum(1 for s in affected if s["before"] < STRONG_MATCH_MIN <= s["after"]),
            "jobs_to_apply_first": sum(1 for s in affected if s["before"] < APPLY_FIRST_MIN <= s["after"]),
            "avg_gain": round(sum(gains) / len(gains), 1) if gains else 0.0,
            "band_moves": moves,
            "ad_wording": cand["ad_wording"],
        })
    ranked.sort(key=lambda r: (-r["jobs_to_strong"], -r["avg_gain"], r["skill"].lower()))
    return ranked
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd /e/career-intel-platform/backend && ./venv/Scripts/python -m pytest -q -p no:cacheprovider tests/test_skill_gaps.py`
Expected: `15 passed`.

If an exact fixture number differs (55, 100, 14.5, 45.0, or the orders `["Kubernetes", "Docker", "Excel", "PyTorch", "Terraform"]` and `["PyTorch", "Excel", "Kubernetes", "Docker", "Terraform"]`), do **not** edit the expectation to match. Recompute that job's categories by hand from `matching.WEIGHTS` / `job_matching.JOB_MATCH_WEIGHTS` and find which side is wrong. These values came from the prototype and were re-derived by hand when this plan was written.

- [ ] **Step 5: Commit**

```bash
cd /e/career-intel-platform && git add backend/app/core/skill_gaps.py backend/tests/test_skill_gaps.py && git -c user.name="Noorulhuda Shaik" -c user.email=noorulshaffi@gmail.com commit -q -F - <<'EOF'
feat(skill-gaps): candidate skills, counterfactual re-scoring and ranking

Pure functions over the deterministic matcher: missing skills merged by
the matcher's own normalisation, each re-scored on a deep copy of the
profile (never the profile itself), ranked by jobs moved to Strong Match.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UWCQJkzrqBGpoUS7H8MYvj
EOF
```

---

### Task 3: Learning path, plan and the performance budget

**Files:**
- Modify: `backend/app/core/skill_gaps.py` (append after `rank`)
- Modify: `backend/tests/test_skill_gaps.py` (extend the import list; append tests)
- Create: `backend/tests/test_skill_gaps_perf.py`
- Modify: `backend/pytest.ini` (register the `perf` marker)

**Interfaces:**
- Consumes (Task 2): `baseline`, `candidate_skills`, `rank`, `simulate`, `with_skills`, `match_item`, `priority_for_score`, `STRONG_MATCH_MIN`, `PATH_STEPS`, `BAND_ORDER`, `CANDIDATE_LIMIT`, and the match, candidate and ranked-entry shapes listed in Task 2. Consumes (Task 1): `index_resume` and `extend_index`.
- Produces (Task 4 relies on these):
  - `learning_path(resume_profile: dict, user_profile: dict, matches: list[dict], candidates: list[dict], steps: int = PATH_STEPS, index: ResumeIndex | None = None, ranked: list[dict] | None = None) -> list[dict]`. Each stop is `{"skill": str, "new_strong": int, "cumulative_strong": int}`.
  - `current_bands(matches: list[dict]) -> dict[str, int]`. All five bands are present, in `BAND_ORDER`.
  - `plan(resume_profile: dict, user_profile: dict, jobs: list[dict]) -> dict`, returning `{"current_bands": dict[str, int], "skills": list[ranked entry], "path": list[stop]}`. `jobs` must already be capped and analysed.

- [ ] **Step 1: Write the failing tests**

In `backend/tests/test_skill_gaps.py`, add `current_bands`, `learning_path` and `plan` to the `from app.core.skill_gaps import (...)` list, keeping it alphabetical. Then append:

```python
def test_learning_path_is_greedy_with_cumulative_counts():
    matches = baseline(PROFILE, USER, JOBS)
    path = learning_path(PROFILE, USER, matches, candidate_skills(matches, PROFILE))
    assert path == [
        {"skill": "PyTorch", "new_strong": 1, "cumulative_strong": 7},
        {"skill": "Excel", "new_strong": 1, "cumulative_strong": 8},
        {"skill": "Kubernetes", "new_strong": 0, "cumulative_strong": 8},
    ]


def test_learning_path_respects_steps():
    matches = baseline(PROFILE, USER, JOBS)
    assert len(learning_path(PROFILE, USER, matches, candidate_skills(matches, PROFILE), steps=1)) == 1


def test_learning_path_stops_when_no_skill_moves_a_band():
    # Apply First already (88); adding Scala raises it to 100 but moves no band.
    jobs = [_job("p1", required=["Python"], preferred=["Scala"])]
    matches = baseline(PROFILE, USER, jobs)
    assert matches[0]["band"] == "Apply First"
    cands = candidate_skills(matches, PROFILE)
    assert [c["skill"] for c in cands] == ["Scala"]
    assert rank(PROFILE, USER, matches, cands)[0]["avg_gain"] > 0
    assert learning_path(PROFILE, USER, matches, cands) == []


def test_learning_path_with_a_precomputed_ranking_is_identical():
    matches = baseline(PROFILE, USER, JOBS)
    cands = candidate_skills(matches, PROFILE)
    ranked = rank(PROFILE, USER, matches, cands)
    assert learning_path(PROFILE, USER, matches, cands, ranked=ranked) == learning_path(PROFILE, USER, matches, cands)


def test_learning_path_cumulative_count_equals_a_full_rescore_with_every_chosen_skill():
    matches = baseline(PROFILE, USER, JOBS)
    cands = candidate_skills(matches, PROFILE)
    path = learning_path(PROFILE, USER, matches, cands)
    chosen = [next(c for c in cands if c["skill"] == stop["skill"]) for stop in path]
    learned = with_skills(PROFILE, [v for c in chosen for v in c["variants"]])
    rescored = [match_item(learned, USER, job)["overall_score"] for job in JOBS]
    assert path[-1]["cumulative_strong"] == sum(1 for s in rescored if s >= STRONG_MATCH_MIN)


def test_plan_returns_bands_skills_and_path():
    result = plan(PROFILE, USER, JOBS)
    assert result["current_bands"] == {"Apply First": 1, "Strong Match": 5, "Consider": 2, "Stretch": 0, "Low Match": 0}
    assert list(result["current_bands"]) == BAND_ORDER
    assert result["skills"][0]["skill"] == "PyTorch"
    assert [stop["skill"] for stop in result["path"]] == ["PyTorch", "Excel", "Kubernetes"]


def test_plan_with_no_jobs_is_empty():
    assert plan(PROFILE, USER, []) == {
        "current_bands": {band: 0 for band in BAND_ORDER}, "skills": [], "path": [],
    }
    assert current_bands([]) == {band: 0 for band in BAND_ORDER}


def test_plan_never_mutates_the_profile():
    before = copy.deepcopy(PROFILE)
    plan(PROFILE, USER, JOBS)
    assert PROFILE == before
    assert "_planner" not in PROFILE["skills"]
```

Create `backend/tests/test_skill_gaps_perf.py`:

```python
import time

import pytest

from app.core.skill_gaps import CANDIDATE_LIMIT, plan

# A master-resume-sized profile (~70 skills, long role descriptions, a dozen
# projects) and 100 jobs drawn from a 40-skill vocabulary the profile does
# not have, so at least CANDIDATE_LIMIT skills are missing. Synthetic test
# data only -- never shown to users or in the video.
OWNED = [
    "Python", "SQL", "Pandas", "NumPy", "scikit-learn", "Airflow", "dbt", "PostgreSQL", "MySQL", "Snowflake",
    "AWS (Glue, Athena)", "Generative AI (LLMs, RAG)", "LangChain", "FastAPI", "Flask", "Git", "Linux", "Bash",
    "Tableau", "Power BI", "Excel", "Statistics", "A/B testing", "Regression", "Time series", "XGBoost",
    "LightGBM", "Feature engineering", "ETL", "Data modelling", "REST APIs", "Jupyter", "Matplotlib", "Seaborn",
    "Plotly", "Streamlit", "Hugging Face", "OpenAI API", "Prompt engineering", "Vector databases", "FAISS",
    "Elasticsearch", "Redis", "MongoDB", "Kafka", "Spark", "PySpark", "Hadoop", "Hive", "Looker",
    "Google Analytics", "BigQuery", "Azure Data Factory", "Databricks", "MLflow", "Pytest", "CI/CD", "Jira",
    "Confluence", "Agile", "Scrum", "Stakeholder management", "Mentoring", "Technical writing", "NLP",
    "Computer vision", "OpenCV", "spaCy",
]
VOCAB = [
    "Kubernetes", "Docker", "Terraform", "Go", "Rust", "Scala", "Java", "C++", "CUDA", "TensorRT",
    "PyTorch", "TensorFlow", "JAX", "Ray", "Kubeflow", "SageMaker", "Vertex AI", "Triton", "vLLM", "ONNX",
    "Helm", "Prometheus", "Grafana", "Datadog", "Flink", "Beam", "Dagster", "Prefect", "Delta Lake", "Iceberg",
    "GraphQL", "gRPC", "React", "TypeScript", "Node.js", "Neo4j", "Cassandra", "DynamoDB", "Redshift", "Synapse",
]


def _profile() -> dict:
    sentence = ("Designed and shipped {x} pipelines in Python and SQL for finance, marketing and operations teams, "
                "cutting report latency and mentoring two analysts.")
    return {
        "summary": "Data scientist and ML engineer. " + " ".join(sentence.format(x=s) for s in OWNED[:6]),
        "key_skills": OWNED[:10],
        "experience": [
            {"title": f"Role {i}", "company": f"Company {i}", "start_date": str(2014 + i), "end_date": str(2015 + i),
             "description": "\n".join(sentence.format(x=s) for s in OWNED[i * 6:(i + 1) * 6])}
            for i in range(8)
        ],
        "education": [{"degree": "MSc Data Science", "institution": "Leeds"}],
        "projects": [f"Project {i} | " + sentence.format(x=OWNED[i]) for i in range(12)],
        "skills": {"programming": OWNED[:20], "data": OWNED[20:40], "cloud": OWNED[40:50],
                   "ai_ml": OWNED[50:60], "databases": OWNED[60:], "tools": []},
        "certifications": ["AWS Certified Data Engineer"], "achievements": [], "soft_skills": ["Mentoring"],
        "languages": ["English"], "skill_evidence": {},
    }


def _jobs() -> list[dict]:
    jobs = []
    for i in range(100):
        pick = [VOCAB[(i * 7 + k * 3) % len(VOCAB)] for k in range(5)]
        owned = [OWNED[(i * 5 + k) % len(OWNED)] for k in range(4)]
        analysis = {
            "required_skills": owned[:3] + pick[:3] + [f"Hands-on experience with {pick[3]} and {owned[3]} in production"],
            "preferred_skills": [pick[4], owned[3]],
            "technologies": [pick[0], pick[2], owned[0]],
            "responsibilities": [f"Build and run {pick[0]} services", "Partner with product and analytics",
                                 "Own data quality end to end", "Mentor engineers"],
            "experience_requirements": ["3+ years in data or ML engineering"],
            "education_requirements": ["Bachelor's degree in a quantitative subject"],
            "keywords": pick[:3] + owned[:2] + ["stakeholders", "production"],
        }
        jobs.append({"id": f"j{i}", "kind": "job", "title": f"Job {i}", "company": "Co", "url": f"/jobs/j{i}",
                     "analysis": analysis,
                     "job_fields": {"location": "London", "remote_type": "hybrid", "salary_max": 70000.0,
                                    "currency": "GBP"}})
    return jobs


@pytest.mark.perf
def test_plan_for_100_jobs_and_15_skills_runs_under_2_seconds():
    profile, jobs = _profile(), _jobs()
    user = {"remote_preference": "hybrid", "preferred_cities": ["London"], "preferred_countries": [],
            "salary_min": 60000, "salary_currency": "GBP"}
    plan(profile, user, jobs[:5])  # warm imports and regex caches

    start = time.perf_counter()
    result = plan(profile, user, jobs)
    elapsed = time.perf_counter() - start
    print(f"\nplan(100 jobs, {len(result['skills'])} skills, {len(result['path'])}-step path): {elapsed:.3f}s")

    assert len(result["skills"]) == CANDIDATE_LIMIT
    assert len(result["path"]) == 3
    assert elapsed < 2.0, f"planner took {elapsed:.2f}s for 100 jobs"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd /e/career-intel-platform/backend && ./venv/Scripts/python -m pytest -q -p no:cacheprovider tests/test_skill_gaps.py tests/test_skill_gaps_perf.py`
Expected: collection errors `ImportError: cannot import name 'current_bands' from 'app.core.skill_gaps'` and `cannot import name 'plan'`.

- [ ] **Step 3: Append to `backend/app/core/skill_gaps.py`**

```python
def _moves_a_band(ranked_skill: dict) -> bool:
    return any(m["from"] != m["to"] for m in ranked_skill["band_moves"])


def learning_path(
    resume_profile: dict,
    user_profile: dict,
    matches: list[dict],
    candidates: list[dict],
    steps: int = PATH_STEPS,
    index: ResumeIndex | None = None,
    ranked: list[dict] | None = None,
) -> list[dict]:
    """Greedy: take the best-ranked skill that moves at least one job into
    another band, add it to the profile copy, re-rank the rest against the
    new scores, repeat. Each stop: {"skill", "new_strong",
    "cumulative_strong"}; cumulative_strong counts every job at 70+ after
    learning this stop and all earlier ones. Stops early when no remaining
    skill moves any job's band.

    `ranked`, if given, must be `rank(resume_profile, user_profile, matches,
    candidates, index)`; plan() passes its own so step 1 isn't ranked twice.
    A chosen skill's new scores are read from its band_moves, which list
    every job whose score changed, so no extra re-score is needed."""
    profile = resume_profile
    profile_index = index if index is not None else index_resume(resume_profile)
    current = list(matches)
    remaining = list(candidates)
    path: list[dict] = []
    for step in range(steps):
        if not remaining:
            break
        if step == 0 and ranked is not None:
            step_ranked = ranked
        else:
            step_ranked = rank(profile, user_profile, current, remaining, profile_index)
        movers = [r for r in step_ranked if _moves_a_band(r)]
        if not movers:
            break
        top = movers[0]
        chosen = next(c for c in remaining if c["key"] == top["key"])
        new_scores = {move["job_id"]: move["after"] for move in top["band_moves"]}
        current = [
            {**m, "score": new_scores[m["job"]["id"]], "band": priority_for_score(new_scores[m["job"]["id"]])}
            if m["job"]["id"] in new_scores
            else m
            for m in current
        ]
        profile = with_skills(profile, chosen["variants"])
        profile_index = extend_index(profile_index, chosen["variants"])
        remaining = [c for c in remaining if c["key"] != chosen["key"]]
        path.append({
            "skill": chosen["skill"],
            "new_strong": top["jobs_to_strong"],
            "cumulative_strong": sum(1 for m in current if m["score"] >= STRONG_MATCH_MIN),
        })
    return path


def current_bands(matches: list[dict]) -> dict[str, int]:
    """Job count per band, every band present, in BAND_ORDER."""
    counts = {band: 0 for band in BAND_ORDER}
    for match in matches:
        counts[match["band"]] += 1
    return counts


def plan(resume_profile: dict, user_profile: dict, jobs: list[dict]) -> dict:
    """{"current_bands", "skills", "path"} for analysed, already-capped job
    items. The resume is tokenised once and each job's keywords derived once
    for the whole request; there is no cache across requests."""
    index = index_resume(resume_profile)
    matches = baseline(resume_profile, user_profile, jobs, index)
    candidates = candidate_skills(matches, resume_profile)
    ranked = rank(resume_profile, user_profile, matches, candidates, index)
    return {
        "current_bands": current_bands(matches),
        "skills": ranked,
        "path": learning_path(resume_profile, user_profile, matches, candidates, index=index, ranked=ranked),
    }
```

- [ ] **Step 4: Register the marker in `backend/pytest.ini`**

Add this block directly after the `testpaths = tests` line:

```ini
markers =
    perf: wall-clock budget tests for this machine; scripts/check.ps1 runs them, CI deselects them with -m "not perf"
```

- [ ] **Step 5: Run the tests to verify they pass, and record the timing**

Run: `cd /e/career-intel-platform/backend && ./venv/Scripts/python -m pytest -q -p no:cacheprovider -s tests/test_skill_gaps.py tests/test_skill_gaps_perf.py`
Expected: `24 passed`, and one printed line `plan(100 jobs, 15 skills, 3-step path): X.XXXs` with X below 2.0. Paste that exact line into the commit message body.

If the perf test fails on time, do not raise the budget and do not lower `CANDIDATE_LIMIT`, `PATH_STEPS` or the fixture size. Stop and report the printed time, together with a cProfile of one `plan()` call (`python -m cProfile -s tottime`, top 15 lines, foreground, timeout 120000).

- [ ] **Step 6: Run the whole backend suite**

Run: `cd /e/career-intel-platform/backend && ./venv/Scripts/python -m pytest -q -p no:cacheprovider`
Expected: `1050 passed` (1026 after Task 1, plus 15 from Task 2 and 9 here), with no warnings summary. A `PytestUnknownMarkWarning` means Step 4 was missed.

- [ ] **Step 7: Commit**

```bash
cd /e/career-intel-platform && git add backend/app/core/skill_gaps.py backend/tests/test_skill_gaps.py backend/tests/test_skill_gaps_perf.py backend/pytest.ini && git -c user.name="Noorulhuda Shaik" -c user.email=noorulshaffi@gmail.com commit -q -F - <<'EOF'
feat(skill-gaps): greedy three-skill learning path and plan()

Greedy path re-ranks the remaining skills against each stop's new scores
and stops when no skill moves a band. plan() tokenises the resume and
derives each job's keywords once per request and reuses its own ranking
for the first stop. Budget test: <paste the printed plan(100 jobs...) line>.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UWCQJkzrqBGpoUS7H8MYvj
EOF
```

---

### Task 4: `GET /api/skill-gaps` API

**Files:**
- Create: `backend/app/schemas/skill_gaps.py`
- Create: `backend/app/api/skill_gaps.py`
- Modify: `backend/app/main.py`: the `from app.api import ...` line (line 14) and the router block (after line 205, the `search_history` include)
- Create: `backend/tests/test_skill_gaps_api.py`

**Interfaces:**
- Consumes (Tasks 2 and 3): `cap_jobs(items, limit=MAX_JOBS) -> (kept, capped)`, `plan(resume_profile, user_profile, jobs) -> {"current_bands", "skills", "path"}`, `MAX_JOBS`, and the job-item shape `{"id", "kind", "title", "company", "url", "updated_at", "analysis", "job_fields"}`.
- Also consumes these existing pieces:
  - `app.api.jobs._user_profile_dict(profile: UserProfile | None) -> dict`
  - `app.core.deps.get_current_user`
  - `app.core.rate_limit.limiter`
  - `app.core.job_visibility.is_visible_to(job, user_id) -> bool`
  - `User.resume` (`Resume | None`, `.structured_profile: dict | None`) and `User.profile`
  - the models `Job`, `JobState` and `JobDescription`
- Produces: `GET /api/skill-gaps` → `{"data": SkillGaps, "error": null}`, exactly the **Shared contract** in Global Constraints. The response models are `SkillGapsResponse`, `SkillGap`, `BandMove`, `PathStop` and `UnanalysedJob` in `app/schemas/skill_gaps.py`. Through the real app, the errors are `401 {"data": null, "error": {"message": "Not authenticated"}}`, `409 {"data": null, "error": {"message": "Upload or build your resume first"}}` and 429 from the limiter.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_skill_gaps_api.py`. It uses a bare FastAPI app, as `tests/test_search_history.py` does, so `HTTPException` bodies are `{"detail": ...}` here. The real app's handler in `main.py` wraps them in the envelope.

```python
import copy
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import select

from app.api.skill_gaps import router as skill_gaps_router
from app.core.security import create_access_token
from app.database import get_db
from app.models.job import Job
from app.models.job_description import JobDescription
from app.models.job_state import JobState
from app.models.profile import UserProfile
from app.models.resume import Resume
from app.models.user import User, UserRole

BANDS = ["Apply First", "Strong Match", "Consider", "Stretch", "Low Match"]
HINT = "Save or apply to jobs, or paste a job description, to see which skills would move them."
PROFILE = {
    "summary": "Data engineer who builds batch pipelines.",
    "experience": [{"title": "Data Engineer", "company": "Acme", "start_date": "2020", "end_date": "Present",
                    "description": "Built ETL pipelines in Python and Airflow for reporting."}],
    "education": [], "projects": [],
    "skills": {"programming": ["Python"], "data": ["Airflow"], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "achievements": [], "soft_skills": [], "languages": [], "skill_evidence": {},
}


def _analysis(required):
    return {"required_skills": list(required), "preferred_skills": [], "technologies": [], "responsibilities": [],
            "qualifications": [], "experience_requirements": [], "education_requirements": [],
            "certifications": [], "keywords": [], "soft_skills": []}


def _user(db, email):
    user = User(id=str(uuid.uuid4()), email=email, password_hash="x", full_name="U", role=UserRole.USER)
    db.add(user)
    db.commit()
    return user


def _resume(db, user, profile=PROFILE):
    resume = Resume(user_id=user.id, original_filename="cv.pdf", storage_path="x/cv.pdf", file_type="pdf",
                    file_size_bytes=1, structured_profile=copy.deepcopy(profile) if profile is not None else None)
    db.add(resume)
    db.commit()
    return resume


def _job(db, title, analysis=None):
    job = Job(source="adzuna", external_id=str(uuid.uuid4()), title=title, company="Acme", location="London",
              description="x", requirements=[], skills=[], url=f"https://example.com/{uuid.uuid4()}",
              analysis=analysis)
    db.add(job)
    db.commit()
    return job


def _state(db, user, job, state="saved", application_status=None):
    row = JobState(user_id=user.id, job_id=job.id, state=state, application_status=application_status)
    db.add(row)
    db.commit()
    return row


def _jd(db, user, title, analysis=None, job=None):
    jd = JobDescription(user_id=user.id, title=title, source="pasted", raw_text="x", analysis=analysis,
                        job_id=job.id if job else None)
    db.add(jd)
    db.commit()
    return jd


@pytest.fixture()
def client(db_session):
    app = FastAPI()
    app.include_router(skill_gaps_router, prefix="/api/skill-gaps")
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.dependency_overrides[get_db] = lambda: db_session
    return TestClient(app)


def _login(client, user):
    client.cookies.set("access_token", create_access_token(user.id))


def test_requires_auth(client):
    assert client.get("/api/skill-gaps").status_code == 401


def test_409_without_a_resume(client, db_session):
    user = _user(db_session, "a@example.com")
    _login(client, user)
    resp = client.get("/api/skill-gaps")
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Upload or build your resume first"


def test_409_when_the_resume_has_no_structured_profile(client, db_session):
    user = _user(db_session, "a@example.com")
    _resume(db_session, user, profile=None)
    _login(client, user)
    assert client.get("/api/skill-gaps").status_code == 409


def test_no_jobs_in_scope_returns_empty_lists_and_a_hint(client, db_session):
    user = _user(db_session, "a@example.com")
    _resume(db_session, user)
    _login(client, user)
    body = client.get("/api/skill-gaps").json()["data"]
    assert body == {
        "jobs_considered": 0, "jobs_unanalysed": [], "capped": False, "cap": 200,
        "current_bands": {band: 0 for band in BANDS}, "skills": [], "path": [], "hint": HINT,
    }
    assert list(body["current_bands"]) == BANDS


def test_scope_counts_saved_applied_and_pasted_once_and_lists_unanalysed(client, db_session):
    user = _user(db_session, "a@example.com")
    _resume(db_session, user)
    saved = _job(db_session, "Saved", _analysis(["Python", "Kubernetes"]))
    _state(db_session, user, saved)
    applied = _job(db_session, "Applied", _analysis(["Python", "Kubernetes", "Terraform"]))
    _state(db_session, user, applied, state=None, application_status="applied")
    hidden = _job(db_session, "Hidden", _analysis(["Kubernetes"]))
    _state(db_session, user, hidden, state="hidden")
    bare = _job(db_session, "Not analysed")
    _state(db_session, user, bare)
    _jd(db_session, user, "Linked copy", _analysis(["Kubernetes"]), job=saved)
    pasted = _jd(db_session, user, "Pasted", _analysis(["Python", "K8s"]))
    raw = _jd(db_session, user, "Raw paste")
    _login(client, user)

    resp = client.get("/api/skill-gaps")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["jobs_considered"] == 3  # saved + applied + pasted; hidden excluded, linked copy not double-counted
    assert body["capped"] is False and body["cap"] == 200 and body["hint"] is None
    assert sorted((u["kind"], u["title"], u["analyse_url"]) for u in body["jobs_unanalysed"]) == [
        ("jd", "Raw paste", f"/job-descriptions/{raw.id}"),
        ("job", "Not analysed", f"/jobs/{bare.id}"),
    ]
    assert list(body["current_bands"]) == BANDS
    assert sum(body["current_bands"].values()) == 3

    kube = next(s for s in body["skills"] if s["key"] == "kubernetes")
    assert set(kube) == {"key", "skill", "jobs_asking", "jobs_to_strong", "jobs_to_apply_first", "avg_gain",
                         "band_moves", "ad_wording"}
    assert kube["jobs_asking"] == 3
    assert {m["job_id"] for m in kube["band_moves"]} == {saved.id, applied.id, pasted.id}
    assert hidden.id not in {m["job_id"] for s in body["skills"] for m in s["band_moves"]}
    move = next(m for m in kube["band_moves"] if m["job_id"] == saved.id)
    assert set(move) == {"job_id", "title", "company", "url", "from", "to", "before", "after"}
    assert move["url"] == f"/jobs/{saved.id}" and move["company"] == "Acme"
    assert move["from"] in BANDS and move["to"] in BANDS and move["after"] >= move["before"]
    pasted_move = next(m for m in kube["band_moves"] if m["job_id"] == pasted.id)
    assert pasted_move["url"] == f"/job-descriptions/{pasted.id}" and pasted_move["company"] is None
    for stop in body["path"]:
        assert set(stop) == {"skill", "new_strong", "cumulative_strong"}


def test_a_linked_job_description_supplies_the_analysis_of_an_unanalysed_saved_job(client, db_session):
    user = _user(db_session, "a@example.com")
    _resume(db_session, user)
    job = _job(db_session, "Saved, analysed via its JD")
    _state(db_session, user, job)
    _jd(db_session, user, "Its JD", _analysis(["Python", "Kubernetes"]), job=job)
    _login(client, user)

    body = client.get("/api/skill-gaps").json()["data"]
    assert body["jobs_considered"] == 1 and body["jobs_unanalysed"] == []
    kube = next(s for s in body["skills"] if s["key"] == "kubernetes")
    assert [(m["job_id"], m["url"]) for m in kube["band_moves"]] == [(job.id, f"/jobs/{job.id}")]


def test_user_b_never_sees_user_a_jobs(client, db_session):
    a = _user(db_session, "a@example.com")
    _resume(db_session, a)
    b = _user(db_session, "b@example.com")
    _resume(db_session, b)
    a_job = _job(db_session, "A's job", _analysis(["Kubernetes"]))
    _state(db_session, a, a_job)
    _jd(db_session, a, "A's paste", _analysis(["Terraform"]))
    _jd(db_session, a, "A's raw paste")
    _login(client, b)

    body = client.get("/api/skill-gaps").json()["data"]
    assert body["jobs_considered"] == 0
    assert body["jobs_unanalysed"] == [] and body["skills"] == [] and body["path"] == []
    assert body["hint"] == HINT


def test_the_resume_and_profile_rows_are_unchanged_after_the_call(client, db_session):
    user = _user(db_session, "a@example.com")
    resume = _resume(db_session, user)
    job = _job(db_session, "Saved", _analysis(["Python", "Kubernetes"]))
    _state(db_session, user, job)
    before_profile = copy.deepcopy(resume.structured_profile)
    before_updated = resume.updated_at
    _login(client, user)

    assert client.get("/api/skill-gaps").status_code == 200
    assert resume.structured_profile == before_profile  # not mutated in memory
    db_session.expire_all()
    stored = db_session.get(Resume, resume.id)
    assert stored.structured_profile == before_profile  # nor in the database
    assert "_planner" not in stored.structured_profile["skills"]
    assert stored.updated_at == before_updated
    assert db_session.scalars(select(UserProfile)).all() == []


def test_the_rate_limiter_applies(client, db_session):
    user = _user(db_session, "a@example.com")
    _resume(db_session, user)
    _login(client, user)
    for _ in range(10):
        assert client.get("/api/skill-gaps").status_code == 200
    assert client.get("/api/skill-gaps").status_code == 429


def test_router_is_registered_in_the_app():
    from app.main import app

    assert "/api/skill-gaps" in {route.path for route in app.routes}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd /e/career-intel-platform/backend && ./venv/Scripts/python -m pytest -q -p no:cacheprovider tests/test_skill_gaps_api.py`
Expected: collection error `ModuleNotFoundError: No module named 'app.api.skill_gaps'`.

- [ ] **Step 3: Write `backend/app/schemas/skill_gaps.py`**

```python
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Band = Literal["Apply First", "Strong Match", "Consider", "Stretch", "Low Match"]


class BandMove(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    job_id: str
    title: str
    company: str | None
    url: str
    from_band: Band = Field(alias="from")
    to_band: Band = Field(alias="to")
    before: int
    after: int


class SkillGap(BaseModel):
    key: str
    skill: str
    jobs_asking: int
    jobs_to_strong: int
    jobs_to_apply_first: int
    avg_gain: float
    band_moves: list[BandMove]
    ad_wording: list[str]


class PathStop(BaseModel):
    skill: str
    new_strong: int
    cumulative_strong: int


class UnanalysedJob(BaseModel):
    id: str
    kind: Literal["job", "jd"]
    title: str
    analyse_url: str


class SkillGapsResponse(BaseModel):
    """GET /api/skill-gaps `data`. Every count is a counterfactual ("if you
    learned this skill"); see app/core/skill_gaps.py."""

    jobs_considered: int
    jobs_unanalysed: list[UnanalysedJob]
    capped: bool
    cap: int
    current_bands: dict[Band, int]
    skills: list[SkillGap]
    path: list[PathStop]
    hint: str | None
```

- [ ] **Step 4: Write `backend/app/api/skill_gaps.py`**

```python
"""GET /api/skill-gaps: which one skill, if learned, would move the most of
the caller's saved, applied and pasted jobs into Strong Match or Apply
First. Read-only -- every number is a counterfactual from
app.core.skill_gaps, and nothing here writes to the resume, the profile or
any other row."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.jobs import _user_profile_dict
from app.core.deps import get_current_user
from app.core.job_visibility import is_visible_to
from app.core.rate_limit import limiter
from app.core.skill_gaps import MAX_JOBS, cap_jobs, plan
from app.database import get_db
from app.models.job import Job
from app.models.job_description import JobDescription
from app.models.job_state import JobState
from app.models.user import User
from app.schemas.skill_gaps import SkillGapsResponse

router = APIRouter()

NO_RESUME_MESSAGE = "Upload or build your resume first"
EMPTY_HINT = "Save or apply to jobs, or paste a job description, to see which skills would move them."


def _jd_updated(jd: JobDescription) -> datetime:
    # JobDescription has no updated_at; analysing it is its last change.
    return jd.analyzed_at or jd.created_at


def _job_fields(job: Job) -> dict:
    return {"location": job.location, "remote_type": job.remote_type, "salary_max": job.salary_max,
            "currency": job.currency}


def _collect(db: Session, user_id: str) -> tuple[list[dict], list[dict]]:
    """(analysed job items, unanalysed entries), the caller's rows only.

    In scope: jobs the caller saved or set an application status on, and
    the caller's own job descriptions. A tracked job is scored on
    Job.analysis (what every other page scores), else on its newest
    analysed linked JobDescription; a JD linked to a tracked job is never
    counted a second time. Both lists carry `updated_at` for cap_jobs."""
    rows = [
        (job, state)
        for job, state in db.execute(
            select(Job, JobState)
            .join(JobState, JobState.job_id == Job.id)
            .where(
                JobState.user_id == user_id,
                or_(JobState.state == "saved", JobState.application_status.isnot(None)),
            )
        ).all()
        if is_visible_to(job, user_id)
    ]
    descriptions = db.scalars(select(JobDescription).where(JobDescription.user_id == user_id)).all()
    tracked_ids = {job.id for job, _ in rows}

    linked: dict[str, JobDescription] = {}
    for jd in descriptions:
        if jd.job_id in tracked_ids and jd.analysis is not None:
            current = linked.get(jd.job_id)
            if current is None or _jd_updated(jd) > _jd_updated(current):
                linked[jd.job_id] = jd

    analysed: list[dict] = []
    unanalysed: list[dict] = []
    for job, state in rows:
        analysis = job.analysis if job.analysis is not None else getattr(linked.get(job.id), "analysis", None)
        if analysis is None:
            unanalysed.append({"id": job.id, "kind": "job", "title": job.title, "analyse_url": f"/jobs/{job.id}",
                               "updated_at": state.updated_at})
            continue
        analysed.append({"id": job.id, "kind": "job", "title": job.title, "company": job.company,
                         "url": f"/jobs/{job.id}", "updated_at": state.updated_at, "analysis": analysis,
                         "job_fields": _job_fields(job)})
    for jd in descriptions:
        if jd.job_id in tracked_ids:
            continue
        if jd.analysis is None:
            unanalysed.append({"id": jd.id, "kind": "jd", "title": jd.title,
                               "analyse_url": f"/job-descriptions/{jd.id}", "updated_at": _jd_updated(jd)})
            continue
        analysed.append({"id": jd.id, "kind": "jd", "title": jd.title, "company": None,
                         "url": f"/job-descriptions/{jd.id}", "updated_at": _jd_updated(jd),
                         "analysis": jd.analysis, "job_fields": None})
    return analysed, unanalysed


@router.get("")
@limiter.limit("10/minute")
def get_skill_gaps(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resume = current_user.resume
    if resume is None or not resume.structured_profile:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=NO_RESUME_MESSAGE)

    analysed, unanalysed = _collect(db, current_user.id)
    kept, capped = cap_jobs(analysed)
    unanalysed_kept, _ = cap_jobs(unanalysed)
    result = plan(resume.structured_profile, _user_profile_dict(current_user.profile), kept)
    payload = SkillGapsResponse(
        jobs_considered=len(kept),
        jobs_unanalysed=[
            {"id": u["id"], "kind": u["kind"], "title": u["title"], "analyse_url": u["analyse_url"]}
            for u in unanalysed_kept
        ],
        capped=capped,
        cap=MAX_JOBS,
        current_bands=result["current_bands"],
        skills=result["skills"],
        path=result["path"],
        hint=EMPTY_HINT if not analysed and not unanalysed else None,
    )
    return {"data": payload.model_dump(by_alias=True), "error": None}
```

`plan()` deep-copies the profile before adding any skill (`with_skills`), so `resume.structured_profile` is never touched. The route never calls `db.add`, `db.commit` or `db.flush`.

- [ ] **Step 5: Register the router in `backend/app/main.py`**

On line 14, add `skill_gaps` to the end of the `from app.api import ...` list:
`from app.api import admin, admin_analytics, admin_providers, auth, job_descriptions, job_imports, job_states, jobs, profile, resume, resume_versions, search_history, skill_gaps`

After the `app.include_router(search_history.router, ...)` line, add:

```python
app.include_router(skill_gaps.router, prefix="/api/skill-gaps", tags=["skill-gaps"])
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `cd /e/career-intel-platform/backend && ./venv/Scripts/python -m pytest -q -p no:cacheprovider tests/test_skill_gaps_api.py tests/test_app_wiring.py`
Expected: all pass (10 new plus the existing wiring tests), with no warnings summary.

- [ ] **Step 7: Run the whole backend suite**

Run: `cd /e/career-intel-platform/backend && ./venv/Scripts/python -m pytest -q -p no:cacheprovider`
Expected: `1060 passed`, with no warnings summary.

- [ ] **Step 8: Commit**

```bash
cd /e/career-intel-platform && git add backend/app/schemas/skill_gaps.py backend/app/api/skill_gaps.py backend/app/main.py backend/tests/test_skill_gaps_api.py && git -c user.name="Noorulhuda Shaik" -c user.email=noorulshaffi@gmail.com commit -q -F - <<'EOF'
feat(api): GET /api/skill-gaps

Auth-gated, rate-limited and read-only. Scores the caller's saved, applied
and pasted jobs (each counted once, newest 200), lists unanalysed ones
with a link, 409 without a resume. A test asserts the resume row is
unchanged after the call.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UWCQJkzrqBGpoUS7H8MYvj
EOF
```

---

### Task 5: Skill Planner view component and types (parallel with 1–4)

This task can run in its own worktree while Tasks 1–4 run, because it depends only on the **Shared contract**. It renders every state of the page from props. Task 6 adds the server page that fetches the data.

**Files:**
- Modify: `frontend/src/lib/types.ts` (append)
- Create: `frontend/src/components/skill-planner/SkillPlanner.tsx`
- Create: `frontend/src/components/skill-planner/SkillPlanner.test.tsx`

**Interfaces:**
- Consumes: the **Shared contract** JSON, and the existing `cn` from `@/lib/utils` and `Link` from `next/link`.
- Produces (Task 6 imports these):
  - types `PriorityBand`, `SkillBandMove`, `SkillGap`, `SkillPathStop`, `UnanalysedJob` and `SkillGaps` from `@/lib/types`
  - `SkillPlanner({ status, data, errorMessage }: { status: number; data: SkillGaps | null; errorMessage: string | null })` from `@/components/skill-planner/SkillPlanner`. A status of 409 shows the no-resume state. A status other than 200, or `data === null`, shows the error state. `data.hint` shows the empty state. Otherwise it shows the planner.
- Copy contract (the tests assert it, so keep it while restyling):
  - the header line is "If you learned one more skill, which jobs would move?";
  - the table caption is "Band moves if you learned {skill}";
  - the link is "I already have this" → `/resume#skill-evidence`;
  - the path list's `aria-label` is "Suggested learning path", with each stop reading "+N job(s) at Strong Match · M in total";
  - the unanalysed notice reads "N job(s) not analysed yet", with links "Analyse “{title}”";
  - the no-resume state shows "Upload or build your resume first" and the link "Go to My Resume" → `/resume`;
  - the empty state shows `data.hint` and the links "Find jobs" → `/jobs` and "Paste a job description" → `/job-descriptions`;
  - the error state is a `role="alert"` containing "Couldn't load the skill planner.";
  - the words "you match" never appear.

- [ ] **Step 0: Invoke the design skills**

Invoke `dataviz`, `frontend-design:frontend-design`, `ui-ux-pro-max:ui-ux-pro-max` and `web-design-guidelines` with the Skill tool. Use only the existing tokens (`bg-primary`, `text-muted-foreground`, `border-border/60`, `bg-accent`, `bg-muted`) and the band-chip colours `JobCard.tsx` already uses (lines 57-66). The transit-map look is for the video only, not this page. You may refine spacing, typography and the bar styling. The copy contract and the roles stay as they are.

- [ ] **Step 1: Add the types**

First check that the names are free: `cd /e/career-intel-platform/frontend && grep -nE "type (PriorityBand|SkillBandMove|SkillGap|SkillGaps|SkillPathStop|UnanalysedJob)\b" src/lib/types.ts`. The expected output is empty. Then append to `frontend/src/lib/types.ts`:

```ts
// GET /api/skill-gaps (backend/app/schemas/skill_gaps.py). Every number is
// a counterfactual: the matcher re-run as if the resume listed the skill.
export type PriorityBand = "Apply First" | "Strong Match" | "Consider" | "Stretch" | "Low Match";

export type SkillBandMove = {
  job_id: string;
  title: string;
  company: string | null;
  url: string;
  from: PriorityBand;
  to: PriorityBand;
  before: number;
  after: number;
};

export type SkillGap = {
  key: string;
  skill: string;
  jobs_asking: number;
  jobs_to_strong: number;
  jobs_to_apply_first: number;
  avg_gain: number;
  band_moves: SkillBandMove[];
  ad_wording: string[];
};

export type SkillPathStop = { skill: string; new_strong: number; cumulative_strong: number };

export type UnanalysedJob = { id: string; kind: "job" | "jd"; title: string; analyse_url: string };

export type SkillGaps = {
  jobs_considered: number;
  jobs_unanalysed: UnanalysedJob[];
  capped: boolean;
  cap: number;
  current_bands: Record<PriorityBand, number>;
  skills: SkillGap[];
  path: SkillPathStop[];
  hint: string | null;
};
```

- [ ] **Step 2: Write the failing test**

Create `frontend/src/components/skill-planner/SkillPlanner.test.tsx`:

```tsx
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";

import type { SkillGaps } from "@/lib/types";
import { SkillPlanner } from "./SkillPlanner";

afterEach(cleanup);

const HINT = "Save or apply to jobs, or paste a job description, to see which skills would move them.";

const DATA: SkillGaps = {
  jobs_considered: 4,
  jobs_unanalysed: [{ id: "u1", kind: "job", title: "Platform Engineer", analyse_url: "/jobs/u1" }],
  capped: false,
  cap: 200,
  current_bands: { "Apply First": 0, "Strong Match": 1, Consider: 2, Stretch: 1, "Low Match": 0 },
  skills: [
    {
      key: "kubernetes", skill: "Kubernetes", jobs_asking: 2, jobs_to_strong: 2, jobs_to_apply_first: 0, avg_gain: 9.5,
      band_moves: [
        { job_id: "j1", title: "Data Engineer", company: "Acme", url: "/jobs/j1", from: "Consider", to: "Strong Match", before: 64, after: 74 },
        { job_id: "j2", title: "ML Engineer", company: null, url: "/job-descriptions/j2", from: "Consider", to: "Strong Match", before: 62, after: 71 },
      ],
      ad_wording: ["Experience deploying services on Kubernetes"],
    },
    {
      key: "terraform", skill: "Terraform", jobs_asking: 1, jobs_to_strong: 0, jobs_to_apply_first: 0, avg_gain: 5,
      band_moves: [
        { job_id: "j3", title: "Cloud Engineer", company: "Beta", url: "/jobs/j3", from: "Stretch", to: "Consider", before: 50, after: 55 },
      ],
      ad_wording: ["Terraform"],
    },
  ],
  path: [
    { skill: "Kubernetes", new_strong: 2, cumulative_strong: 3 },
    { skill: "Terraform", new_strong: 0, cumulative_strong: 3 },
  ],
  hint: null,
};

function selected(name: RegExp) {
  return screen.getByRole("option", { name }).getAttribute("aria-selected");
}

describe("SkillPlanner", () => {
  it("shows the question, today's bands and the top skill's band moves", () => {
    render(<SkillPlanner status={200} data={DATA} errorMessage={null} />);
    expect(screen.getByText("If you learned one more skill, which jobs would move?")).toBeTruthy();
    expect(selected(/Kubernetes/)).toBe("true");
    const table = screen.getByRole("table", { name: "Band moves if you learned Kubernetes" });
    expect(within(table).getByRole("link", { name: "Data Engineer" }).getAttribute("href")).toBe("/jobs/j1");
    expect(within(table).getByText("74")).toBeTruthy();
    expect(screen.getByText("Experience deploying services on Kubernetes")).toBeTruthy();
  });

  it("selects a skill by click and by keyboard", () => {
    render(<SkillPlanner status={200} data={DATA} errorMessage={null} />);
    fireEvent.click(screen.getByRole("option", { name: /Terraform/ }));
    expect(screen.getByRole("table", { name: "Band moves if you learned Terraform" })).toBeTruthy();

    const listbox = screen.getByRole("listbox");
    fireEvent.keyDown(listbox, { key: "Home" });
    expect(selected(/Kubernetes/)).toBe("true");
    fireEvent.keyDown(listbox, { key: "ArrowDown" });
    expect(selected(/Terraform/)).toBe("true");
    fireEvent.keyDown(listbox, { key: "ArrowDown" });
    expect(selected(/Terraform/)).toBe("true");
    fireEvent.keyDown(listbox, { key: "ArrowUp" });
    expect(selected(/Kubernetes/)).toBe("true");
  });

  it("links 'I already have this' to the skill-evidence editor", () => {
    render(<SkillPlanner status={200} data={DATA} errorMessage={null} />);
    expect(screen.getByRole("link", { name: "I already have this" }).getAttribute("href")).toBe("/resume#skill-evidence");
  });

  it("shows the learning path and the jobs not analysed yet", () => {
    render(<SkillPlanner status={200} data={DATA} errorMessage={null} />);
    const path = screen.getByRole("list", { name: "Suggested learning path" });
    expect(within(path).getAllByRole("listitem")).toHaveLength(2);
    expect(within(path).getByText("+2 jobs at Strong Match · 3 in total")).toBeTruthy();
    expect(screen.getByText("1 job not analysed yet")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Analyse “Platform Engineer”" }).getAttribute("href")).toBe("/jobs/u1");
  });

  it("only ever says what would happen", () => {
    const { container } = render(<SkillPlanner status={200} data={DATA} errorMessage={null} />);
    expect(container.textContent).not.toMatch(/you match/i);
    expect(container.textContent).toMatch(/would/);
  });

  it("asks for a resume when the API returns 409", () => {
    render(<SkillPlanner status={409} data={null} errorMessage="Upload or build your resume first" />);
    expect(screen.getByText("Upload or build your resume first")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Go to My Resume" }).getAttribute("href")).toBe("/resume");
  });

  it("shows the hint when nothing is in scope", () => {
    const empty: SkillGaps = {
      ...DATA, jobs_considered: 0, jobs_unanalysed: [], skills: [], path: [], hint: HINT,
      current_bands: { "Apply First": 0, "Strong Match": 0, Consider: 0, Stretch: 0, "Low Match": 0 },
    };
    render(<SkillPlanner status={200} data={empty} errorMessage={null} />);
    expect(screen.getByText(HINT)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Find jobs" }).getAttribute("href")).toBe("/jobs");
    expect(screen.getByRole("link", { name: "Paste a job description" }).getAttribute("href")).toBe("/job-descriptions");
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("shows an error state", () => {
    render(<SkillPlanner status={500} data={null} errorMessage={null} />);
    expect(screen.getByRole("alert").textContent).toMatch(/Couldn't load the skill planner\./);
  });
});
```

- [ ] **Step 3: Run the test to verify it fails**

Run: `cd /e/career-intel-platform/frontend && npx vitest run src/components/skill-planner/SkillPlanner.test.tsx`
Expected: FAIL with `Failed to resolve import "./SkillPlanner"`.

- [ ] **Step 4: Write `frontend/src/components/skill-planner/SkillPlanner.tsx`**

```tsx
"use client";

import Link from "next/link";
import { useId, useState, type KeyboardEvent } from "react";

import type { PriorityBand, SkillGap, SkillGaps, SkillPathStop, UnanalysedJob } from "@/lib/types";
import { cn } from "@/lib/utils";

const BANDS: PriorityBand[] = ["Apply First", "Strong Match", "Consider", "Stretch", "Low Match"];

// Same band colours as JobCard's priority badge.
function bandChipClass(band: PriorityBand): string {
  if (band === "Apply First") return "bg-red-500/10 text-red-600 dark:text-red-400";
  if (band === "Strong Match") return "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400";
  if (band === "Consider") return "bg-amber-500/10 text-amber-600 dark:text-amber-400";
  return "bg-muted text-muted-foreground";
}

function BandChip({ band }: { band: PriorityBand }) {
  return <span className={cn("inline-flex shrink-0 rounded-full px-2 py-0.5 text-xs", bandChipClass(band))}>{band}</span>;
}

function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

type Props = { status: number; data: SkillGaps | null; errorMessage: string | null };

export function SkillPlanner({ status, data, errorMessage }: Props) {
  if (status === 409) return <NoResume />;
  if (status !== 200 || !data) return <LoadError message={errorMessage} />;
  if (data.hint) return <Empty hint={data.hint} />;
  return <Planner data={data} />;
}

function NoResume() {
  return (
    <section className="flex flex-col items-start gap-3 rounded-lg border border-border/60 p-6">
      <h2 className="text-lg font-medium">Upload or build your resume first</h2>
      <p className="text-sm text-muted-foreground">
        The planner re-scores your saved jobs against your resume, so it needs one to start from.
      </p>
      <Link href="/resume" className="text-sm font-medium text-primary hover:underline">
        Go to My Resume
      </Link>
    </section>
  );
}

function LoadError({ message }: { message: string | null }) {
  return (
    <div role="alert" className="rounded-lg border border-border/60 p-6 text-sm">
      <p className="font-medium">Couldn&apos;t load the skill planner.</p>
      {message && <p className="mt-1 text-muted-foreground">{message}</p>}
      <Link href="/skill-planner" className="mt-3 inline-block font-medium text-primary hover:underline">
        Try again
      </Link>
    </div>
  );
}

function Empty({ hint }: { hint: string }) {
  return (
    <section className="flex flex-col items-start gap-3 rounded-lg border border-border/60 p-6">
      <p className="text-lg font-medium">If you learned one more skill, which jobs would move?</p>
      <p className="text-sm text-muted-foreground">{hint}</p>
      <div className="flex flex-wrap gap-4 text-sm">
        <Link href="/jobs" className="font-medium text-primary hover:underline">Find jobs</Link>
        <Link href="/job-descriptions" className="font-medium text-primary hover:underline">Paste a job description</Link>
      </div>
    </section>
  );
}

function Planner({ data }: { data: SkillGaps }) {
  const [selectedKey, setSelectedKey] = useState<string | null>(data.skills[0]?.key ?? null);
  const selected = data.skills.find((s) => s.key === selectedKey) ?? data.skills[0] ?? null;

  return (
    <div className="flex flex-col gap-8">
      <section>
        <p className="text-lg font-medium">If you learned one more skill, which jobs would move?</p>
        <p className="mt-1 text-sm text-muted-foreground">
          {`Today, across your ${plural(data.jobs_considered, "analysed job", "analysed jobs")}:`}
        </p>
        <dl className="mt-3 flex flex-wrap gap-2">
          {BANDS.map((band) => (
            <div key={band} className="flex items-center gap-2 rounded-lg border border-border/60 px-3 py-2">
              <dt><BandChip band={band} /></dt>
              <dd className="text-sm font-semibold tabular-nums">{data.current_bands[band]}</dd>
            </div>
          ))}
        </dl>
        {data.capped && (
          <p className="mt-2 text-xs text-muted-foreground">{`Showing your ${data.cap} most recently updated jobs.`}</p>
        )}
      </section>

      {data.skills.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          None of your analysed jobs asks for a skill your resume doesn&apos;t already list.
        </p>
      ) : (
        <>
          <PathStrip path={data.path} />
          <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
            <SkillList skills={data.skills} selectedKey={selected?.key ?? null} onSelect={setSelectedKey} />
            {selected && <SkillDetail skill={selected} />}
          </div>
        </>
      )}

      <Unanalysed jobs={data.jobs_unanalysed} />

      <p className="text-xs text-muted-foreground">
        Every number here is a what-if: the same matcher re-scores each job as if your resume listed the skill. Nothing
        on this page changes your resume or profile.
      </p>
    </div>
  );
}

function SkillList({
  skills,
  selectedKey,
  onSelect,
}: {
  skills: SkillGap[];
  selectedKey: string | null;
  onSelect: (key: string) => void;
}) {
  const id = useId();
  const max = Math.max(1, ...skills.map((s) => s.jobs_asking));
  const index = Math.max(0, skills.findIndex((s) => s.key === selectedKey));

  function onKeyDown(event: KeyboardEvent<HTMLUListElement>) {
    const next =
      event.key === "ArrowDown" ? Math.min(skills.length - 1, index + 1)
      : event.key === "ArrowUp" ? Math.max(0, index - 1)
      : event.key === "Home" ? 0
      : event.key === "End" ? skills.length - 1
      : null;
    if (next === null) return;
    event.preventDefault();
    onSelect(skills[next].key);
  }

  return (
    <section>
      <h2 id={`${id}-heading`} className="text-base font-semibold">Skills your jobs ask for</h2>
      <p className="mb-3 text-xs text-muted-foreground">
        Dark bar: jobs that would reach Strong Match. Light bar: jobs that ask for the skill.
      </p>
      <ul
        role="listbox"
        tabIndex={0}
        aria-labelledby={`${id}-heading`}
        aria-activedescendant={`${id}-option-${index}`}
        onKeyDown={onKeyDown}
        className="flex flex-col gap-1 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        {skills.map((s, i) => (
          <li
            key={s.key}
            id={`${id}-option-${i}`}
            role="option"
            aria-selected={i === index}
            onClick={() => onSelect(s.key)}
            className={cn("cursor-pointer rounded-md px-3 py-2", i === index ? "bg-accent" : "hover:bg-muted/60")}
          >
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="font-medium">{s.skill}</span>
              <span className="text-xs tabular-nums text-muted-foreground" aria-hidden="true">
                {`${s.jobs_to_strong} of ${s.jobs_asking}`}
              </span>
            </div>
            <div className="relative mt-1.5 h-2 rounded-full bg-muted" aria-hidden="true">
              <div className="absolute inset-y-0 left-0 rounded-full bg-primary/25" style={{ width: `${(s.jobs_asking / max) * 100}%` }} />
              <div className="absolute inset-y-0 left-0 rounded-full bg-primary" style={{ width: `${(s.jobs_to_strong / max) * 100}%` }} />
            </div>
            <span className="sr-only">
              {`: ${s.jobs_to_strong} of the ${plural(s.jobs_asking, "job", "jobs")} that ask for it would reach Strong Match`}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function SkillDetail({ skill }: { skill: SkillGap }) {
  return (
    <section className="flex flex-col gap-4 rounded-lg border border-border/60 p-4">
      <div>
        <h2 className="text-base font-semibold">{`If you learned ${skill.skill}`}</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          {`${plural(skill.jobs_to_strong, "job", "jobs")} would move up to Strong Match or higher and ` +
            `${plural(skill.jobs_to_apply_first, "job", "jobs")} to Apply First. The ` +
            `${plural(skill.jobs_asking, "job", "jobs")} that ask for it would gain ${skill.avg_gain} points on average.`}
        </p>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="sr-only">{`Band moves if you learned ${skill.skill}`}</caption>
          <thead>
            <tr className="text-left text-xs text-muted-foreground">
              <th scope="col" className="py-1 pr-3 font-medium">Job</th>
              <th scope="col" className="py-1 pr-3 text-right font-medium">Now</th>
              <th scope="col" className="py-1 pr-3 text-right font-medium">Would be</th>
              <th scope="col" className="py-1 font-medium">Band</th>
            </tr>
          </thead>
          <tbody>
            {skill.band_moves.map((m) => (
              <tr key={m.job_id} className="border-t border-border/60">
                <td className="py-2 pr-3">
                  <Link href={m.url} className="font-medium hover:underline">{m.title}</Link>
                  {m.company && <span className="block text-xs text-muted-foreground">{m.company}</span>}
                </td>
                <td className="py-2 pr-3 text-right tabular-nums">{m.before}</td>
                <td className="py-2 pr-3 text-right tabular-nums">{m.after}</td>
                <td className="py-2">
                  <span className="flex flex-wrap items-center gap-1">
                    <BandChip band={m.from} />
                    {m.from !== m.to && (
                      <>
                        <span aria-hidden="true">→</span>
                        <span className="sr-only">would become</span>
                        <BandChip band={m.to} />
                      </>
                    )}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {skill.ad_wording.length > 0 && (
        <div>
          <h3 className="text-xs font-medium text-muted-foreground">How the ads put it</h3>
          <ul className="mt-1 flex flex-col gap-1">
            {skill.ad_wording.map((wording) => (
              <li key={wording} className="text-sm italic">
                <q>{wording}</q>
              </li>
            ))}
          </ul>
        </div>
      )}

      <p className="text-sm">
        <Link href="/resume#skill-evidence" className="font-medium text-primary hover:underline">
          I already have this
        </Link>
        <span className="text-muted-foreground">
          {" "}— record where you used it in Skill evidence on your resume. The planner only counts what your resume says.
        </span>
      </p>
    </section>
  );
}

function PathStrip({ path }: { path: SkillPathStop[] }) {
  if (path.length === 0) {
    return <p className="text-sm text-muted-foreground">No single skill would move any of these jobs into a higher band.</p>;
  }
  return (
    <section>
      <h2 className="text-base font-semibold">If you learned them in this order</h2>
      <p className="text-xs text-muted-foreground">
        Picked one at a time: each stop is the skill that would move the most jobs after the stops before it.
      </p>
      <ol aria-label="Suggested learning path" className="mt-3 flex flex-col gap-3 sm:flex-row sm:items-start sm:gap-0">
        {path.map((stop, i) => (
          <li key={stop.skill} className="relative flex items-start gap-3 sm:flex-1 sm:flex-col sm:items-center sm:text-center">
            {i < path.length - 1 && (
              <span
                aria-hidden="true"
                className="absolute left-3 top-6 h-[calc(100%-0.5rem)] w-0.5 bg-border sm:left-1/2 sm:top-3 sm:h-0.5 sm:w-full"
              />
            )}
            <span
              aria-hidden="true"
              className="relative z-10 flex size-6 shrink-0 items-center justify-center rounded-full border-2 border-primary bg-background text-xs font-semibold"
            >
              {i + 1}
            </span>
            <div className="sm:mt-2">
              <p className="text-sm font-medium">{stop.skill}</p>
              <p className="text-xs text-muted-foreground">
                {`+${plural(stop.new_strong, "job", "jobs")} at Strong Match · ${stop.cumulative_strong} in total`}
              </p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Unanalysed({ jobs }: { jobs: UnanalysedJob[] }) {
  if (jobs.length === 0) return null;
  return (
    <section className="rounded-lg border border-border/60 p-4">
      <h2 className="text-sm font-semibold">{`${plural(jobs.length, "job", "jobs")} not analysed yet`}</h2>
      <p className="mt-1 text-xs text-muted-foreground">They aren&apos;t scored above. Open one to analyse it, then come back.</p>
      <ul className="mt-2 flex flex-col gap-1 text-sm">
        {jobs.map((job) => (
          <li key={job.id}>
            <Link href={job.analyse_url} className="text-primary hover:underline">{`Analyse “${job.title}”`}</Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

- [ ] **Step 5: Run the test, types and lint**

Run: `cd /e/career-intel-platform/frontend && npx vitest run src/components/skill-planner/SkillPlanner.test.tsx && npx tsc --noEmit && npx eslint --max-warnings=0 src`
Expected: `8 passed`, then no tsc output, then no eslint output.

- [ ] **Step 6: Run the whole vitest suite**

Run: `cd /e/career-intel-platform/frontend && npx vitest run`
Expected: `153 passed` (145 + 8).

- [ ] **Step 7: Commit**

```bash
cd /e/career-intel-platform && git add frontend/src/lib/types.ts frontend/src/components/skill-planner/SkillPlanner.tsx frontend/src/components/skill-planner/SkillPlanner.test.tsx && git -c user.name="Noorulhuda Shaik" -c user.email=noorulshaffi@gmail.com commit -q -F - <<'EOF'
feat(frontend): Skill Planner view with keyboard-selectable ranking

Ranked skills (jobs moved to Strong Match over jobs asking), band-move
table, the ads' own wording, a three-stop path strip, and the empty,
no-resume and error states. Copy only ever says what would happen.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UWCQJkzrqBGpoUS7H8MYvj
EOF
```

---

### Task 6: Skill Planner page, sidebar item and skill-evidence anchor

**Files:**
- Create: `frontend/src/app/(app)/skill-planner/page.tsx`
- Modify: `frontend/src/components/layout/Sidebar.tsx`: the lucide import (lines 7-21) and `NAV_ITEMS` (lines 31-42)
- Modify: `frontend/src/components/resume/ResumeEditor.tsx`: the "Skill evidence" `<section>` (around line 386)

**Interfaces:**
- Consumes (Task 5): `SkillPlanner({ status, data, errorMessage })` and `type SkillGaps`. Consumes (Task 4): `GET /api/skill-gaps` through the existing `serverGet<T>(path): Promise<{ status: number; body: ApiEnvelope<T> }>` from `@/lib/api`, which forwards the auth cookie. `ApiEnvelope<T> = { data: T | null; error: { message: string } | null }` comes from `@/lib/types`.
- Produces: the route `/skill-planner` (behind the `(app)` layout's existing auth redirect), the sidebar link "Skill Planner" placed directly after "Applications", and the element `id="skill-evidence"` on `/resume`, which is the target of "I already have this". Task 7's E2E and Task 9's screenshot use all three.

- [ ] **Step 0: Read the docs and invoke the design skills**

Read `frontend/node_modules/next/dist/docs/` for async server components in the App Router. `src/app/(app)/jobs/saved/page.tsx` is the in-repo pattern. Invoke `dataviz`, `frontend-design:frontend-design`, `ui-ux-pro-max:ui-ux-pro-max` and `web-design-guidelines` before writing the page.

- [ ] **Step 1: Create `frontend/src/app/(app)/skill-planner/page.tsx`**

```tsx
import { SkillPlanner } from "@/components/skill-planner/SkillPlanner";
import { serverGet } from "@/lib/api";
import type { ApiEnvelope, SkillGaps } from "@/lib/types";

export default async function SkillPlannerPage() {
  let result: { status: number; body: ApiEnvelope<SkillGaps> };
  try {
    result = await serverGet<SkillGaps>("/api/skill-gaps");
  } catch {
    // Backend unreachable: show the page's own error state, not Next's.
    result = { status: 503, body: { data: null, error: null } };
  }

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-6 text-2xl font-semibold sm:mb-8">Skill Planner</h1>
      <SkillPlanner status={result.status} data={result.body.data} errorMessage={result.body.error?.message ?? null} />
    </main>
  );
}
```

- [ ] **Step 2: Add the sidebar item**

In `frontend/src/components/layout/Sidebar.tsx`, add `Route,` to the lucide-react import list, between `Menu,` and `Search,`. The icon exists at `node_modules/lucide-react/dist/esm/icons/route.mjs`. Then, in `NAV_ITEMS`, add this line directly after the `Applications` line:

```tsx
  { label: "Skill Planner", href: "/skill-planner", enabled: true, icon: Route },
```

- [ ] **Step 3: Anchor the skill-evidence editor**

In `frontend/src/components/resume/ResumeEditor.tsx`, replace

```tsx
      <section className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Skill evidence</h2>
```

with

```tsx
      <section id="skill-evidence" className="flex scroll-mt-6 flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-medium">Skill evidence</h2>
```

- [ ] **Step 4: Run types, lint, unit tests and the build**

Run: `cd /e/career-intel-platform/frontend && npx tsc --noEmit && npx eslint --max-warnings=0 src && npx vitest run && npx next build`
Expected: no tsc or eslint output, then `153 passed`, then a build that lists `○ /skill-planner` or `ƒ /skill-planner` in the route table and has no errors.

- [ ] **Step 5: Commit**

```bash
cd /e/career-intel-platform && git add "frontend/src/app/(app)/skill-planner/page.tsx" frontend/src/components/layout/Sidebar.tsx frontend/src/components/resume/ResumeEditor.tsx && git -c user.name="Noorulhuda Shaik" -c user.email=noorulshaffi@gmail.com commit -q -F - <<'EOF'
feat(frontend): Skill Planner page and sidebar entry

Server-rendered /skill-planner reading GET /api/skill-gaps; sidebar item
after Applications; "I already have this" lands on the resume's existing
skill-evidence editor (#skill-evidence).

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UWCQJkzrqBGpoUS7H8MYvj
EOF
```

---

### Task 7: Playwright journey (parallel with 8)

**Files:**
- Create: `frontend/e2e/skill-planner.spec.ts`

**Interfaces:**
- Consumes (Tasks 4 and 6): the sidebar link "Skill Planner", the page header line, the listbox options (accessible name starting with the skill), the table named "Band moves if you learned {skill}", and the link "I already have this" → `/resume#skill-evidence`.
- Consumes these existing pieces:
  - the E2E user from `e2e/auth.setup.ts`;
  - the fake providers, where every JD analysis is required Python and SQL, preferred FastAPI, and technologies Python, FastAPI and SQL;
  - `e2e/fixtures/resume-no-sql.txt`, whose skills are Python, FastAPI, Git and Docker, with no SQL anywhere;
  - the resume-replace and JD-analyse steps already used in `e2e/resume-review.spec.ts` and `e2e/resume-tailor.spec.ts`.
- Produces: one Playwright test. SQL is the one skill the matcher sees as missing, so it must be ranked, and selecting it must show this spec's JD as a band move.

- [ ] **Step 1: Write the spec**

Create `frontend/e2e/skill-planner.spec.ts`:

```ts
import path from "node:path";

import { expect, test } from "@playwright/test";

const JD_TITLE = "E2E Skill Planner Backend Engineer";

// Log in (shared storageState), make sure the no-SQL resume and one analysed
// job description exist, open Skill Planner, select SQL and see the band
// moves. Backed by the fake providers: every JD analysis asks for Python
// and SQL (backend/app/core/fake_providers.py) and resume-no-sql.txt lists
// Python and FastAPI but never SQL, so SQL is a missing skill the planner
// must rank -- with this JD among the jobs it would move.
test("open Skill Planner, select a skill and see its band moves", async ({ page }) => {
  // All specs share one E2E user; an earlier spec may have uploaded
  // resume.txt (which HAS SQL). Replace it with the no-SQL resume.
  await page.goto("/resume");
  if (await page.getByRole("button", { name: "Delete resume" }).isVisible()) {
    await page.getByRole("button", { name: "Delete resume" }).click();
    await page.getByRole("button", { name: "Yes, delete my resume" }).click();
    await expect(page.getByText("Drag and drop your resume here")).toBeVisible({ timeout: 15_000 });
  }
  await page.setInputFiles('input[type="file"]', path.join(__dirname, "fixtures", "resume-no-sql.txt"));
  await expect(page.getByText("Drag and drop your resume here")).toBeHidden({ timeout: 15_000 });

  await page.goto("/job-descriptions");
  await page.locator("#jd-title").fill(JD_TITLE);
  await page.locator("#jd-text").fill("Backend Engineer. Must have Python and SQL. FastAPI is a plus.");
  await page.getByRole("button", { name: "Save job description" }).click();
  await page.getByRole("link", { name: JD_TITLE }).click();
  await page.getByRole("button", { name: "Analyze Match" }).click();
  await expect(page.getByText(/% Match/)).toBeVisible({ timeout: 15_000 });

  await page.getByRole("link", { name: "Skill Planner" }).click();
  await expect(page).toHaveURL(/\/skill-planner$/);
  await expect(page.getByText("If you learned one more skill, which jobs would move?")).toBeVisible();

  await page.getByRole("option", { name: /^SQL\b/ }).click();
  const table = page.getByRole("table", { name: "Band moves if you learned SQL" });
  await expect(table).toBeVisible();
  await expect(table.getByRole("link", { name: JD_TITLE })).toBeVisible();
  await expect(page.getByRole("link", { name: "I already have this" })).toHaveAttribute("href", "/resume#skill-evidence");
});
```

- [ ] **Step 2: Run the new spec**

This is a foreground call (Playwright builds and starts both servers itself; allow up to 10 minutes):
Run: `cd /e/career-intel-platform/frontend && npx playwright test e2e/skill-planner.spec.ts`
Expected: `2 passed` (the auth setup plus this test).

If the `SQL` option is missing, check `GET /api/skill-gaps` for the E2E user before changing anything. The likely cause is that the resume still lists SQL, so the matcher already sees it. In that case fix the test setup, never the planner's exclusion rule.

- [ ] **Step 3: Run the whole E2E suite**

Run: `cd /e/career-intel-platform/frontend && npx playwright test`
Expected: every spec passes, 0 failed, and the count is one higher than on master.

- [ ] **Step 4: Commit**

```bash
cd /e/career-intel-platform && git add frontend/e2e/skill-planner.spec.ts && git -c user.name="Noorulhuda Shaik" -c user.email=noorulshaffi@gmail.com commit -q -F - <<'EOF'
test(e2e): Skill Planner journey

Log in, open Skill Planner from the sidebar, select SQL (the one skill
the fake JD asks for that the no-SQL resume lacks) and see its band moves.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UWCQJkzrqBGpoUS7H8MYvj
EOF
```

---

### Task 8: Docs, version and CI (parallel with 7)

**Files:**
- Modify: `README.md`: the "What it does" list (after the **Applications** bullet, line 13), the "Checks" section (after line 72) and the "Limits" list
- Modify: `DEMO_GUIDE.md`: insert a new step 18 before `### 18. Admin dashboard`, and renumber that step to 19
- Modify: `frontend/package.json` and `frontend/package-lock.json`, where the root `"version"` goes from 0.1.0 to 0.2.0 (package-lock lines 3 and 9 only)
- Modify: `.github/workflows/ci.yml`: the backend `pytest` step (line 27)

**Interfaces:**
- Consumes: the feature as built in Tasks 1–6. These facts are stated in the docs: the 70/85 bands, the 200-job cap, the three-skill path, no edits to the resume, and the `perf` marker.
- Produces: user-facing docs and version 0.2.0. Nothing in code depends on them.

- [ ] **Step 1: README**

In `README.md`, insert after the `- **Applications.** ...` bullet:

```markdown
- **Skill planner.** Across your saved, applied and pasted jobs, ranks the skills they ask for that your resume doesn't list by how many jobs each would lift into Strong Match (70+) or Apply First (85+), shows every job's score now and with the skill, and suggests a three-skill learning order. Every number is a what-if from the same deterministic matcher, with no AI call; the page never edits your resume, and a skill you already have goes through the resume's Skill evidence editor.
```

In the "Checks" section, after the closing ```` ``` ```` of the two `check.ps1` lines, add:

```markdown
`backend/tests/test_skill_gaps_perf.py` holds the planner to 2 s for 100 jobs × 15 skills plus a 3-step path on this machine. It is marked `perf`; CI runs `pytest -m "not perf"`.
```

In "Limits", add a bullet:

```markdown
- The skill planner scores at most the 200 most recently updated jobs per request and says so when it cuts.
```

- [ ] **Step 2: DEMO_GUIDE**

In `DEMO_GUIDE.md`, replace `### 18. Admin dashboard` with:

```markdown
### 18. Plan the next skill
Save two or three jobs from **Find Jobs** and open each one once (that analyses it), then open **Skill Planner** in the sidebar. Pick a skill in the list: the table shows each job's score now and what it would be if the resume listed that skill, and the strip above shows a three-skill order. Point out that the page never edits the resume. **I already have this** goes to the resume's Skill evidence editor, where the user confirms where they used it.

### 19. Admin dashboard
```

- [ ] **Step 3: Version 0.2.0**

In `frontend/package.json`, change `"version": "0.1.0",` to `"version": "0.2.0",`. In `frontend/package-lock.json`, change only the two root entries. The first is

```
  "name": "frontend",
  "version": "0.1.0",
  "lockfileVersion": 3,
```

which becomes `"version": "0.2.0",`. The second is

```
      "name": "frontend",
      "version": "0.1.0",
      "dependencies": {
```

which also becomes `"version": "0.2.0",`. Leave every other `0.1.0` in the lock file alone; those belong to dependencies.

- [ ] **Step 4: CI**

In `.github/workflows/ci.yml`, replace the backend line `      - run: python -m pytest -q` with:

```yaml
      # The skill planner's perf budget is for the dev machine (scripts/check.ps1
      # runs it); shared runners vary too much for a wall-clock assert.
      - run: python -m pytest -q -m "not perf"
```

- [ ] **Step 5: Verify**

Run: `cd /e/career-intel-platform/frontend && node -e "const l=require('./package-lock.json');const p=require('./package.json');if(l.version!=='0.2.0'||l.packages[''].version!=='0.2.0'||p.version!=='0.2.0')process.exit(1);console.log('0.2.0 ok')" && cd ../backend && ./venv/Scripts/python -m pytest -q -p no:cacheprovider -m "not perf" tests/test_skill_gaps.py`
Expected: `0.2.0 ok`, then `23 passed`. That file holds the 23 unit tests; the perf test lives in its own file. The run also proves that `-m "not perf"` is accepted with no warnings.

- [ ] **Step 6: Commit**

```bash
cd /e/career-intel-platform && git add README.md DEMO_GUIDE.md frontend/package.json frontend/package-lock.json .github/workflows/ci.yml && git -c user.name="Noorulhuda Shaik" -c user.email=noorulshaffi@gmail.com commit -q -F - <<'EOF'
docs: Skill Planner in README and demo guide; v0.2.0

CI deselects the dev-machine perf budget test.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UWCQJkzrqBGpoUS7H8MYvj
EOF
```

---

### Task 9: Video capture: real API response, proof counts and screenshot

Every number in the video must come from files this task writes. Nothing is typed in by hand.

**Files:**
- Modify: `.gitignore`: add `video/data/` next to the existing `video/assets/` rule
- Create: `video/skill-planner/capture.py`, which writes `video/data/skill_gaps.json`
- Create: `video/skill-planner/proof.py`, which writes `video/data/proof.json`
- Create: `video/skill-planner/screenshot.py`, which writes `video/assets/skill-planner.png`

**Interfaces:**
- Consumes (Tasks 4 and 6):
  - `GET /api/skill-gaps` and its **Shared contract**;
  - the `/skill-planner` page and its header line;
  - `app.core.security.create_access_token(user_id: str) -> str`;
  - `app.core.rate_limit.limiter`;
  - the demo providers (`JOB_PROVIDER=demo`, `AI_PROVIDER=demo`), which work on a fresh database with no `provider_settings` rows;
  - `GET /api/jobs/search?keywords=` → `data.jobs[].id`;
  - `PUT /api/jobs/{id}/state` with the `X-Requested-With: career-intel-frontend` header;
  - `GET /api/jobs/{id}/match`.
- Produces (Tasks 10–12 read these exact keys):
  - `video/data/skill_gaps.json` = `{"captured_at": str, "source": str, "demo_jobs": bool, "planner_ms": int, "response": <SkillGaps>}`
  - `video/data/proof.json` = `{"backend_tests_passed": int, "frontend_tests_passed": int, "e2e_tests": int, "perf_seconds": float, "commit": str, "commits": int, "date": str}`
  - `video/assets/skill-planner.png`, a 1920×1080 screenshot of the real page

- [ ] **Step 1: Ignore the captured data**

In `.gitignore`, after the line `video/assets/`, add:

```
# Real /api/skill-gaps captures (saved-job titles and companies), used by the video only
video/data/
```

- [ ] **Step 2: Write `video/skill-planner/capture.py`**

```python
"""Capture a real GET /api/skill-gaps response for the Transit Map video.

Runs the real FastAPI app in-process (TestClient) and saves the response's
`data`, plus where it came from, to video/data/skill_gaps.json.

  backend\\venv\\Scripts\\python video\\skill-planner\\capture.py --list
  backend\\venv\\Scripts\\python video\\skill-planner\\capture.py --email EMAIL
  backend\\venv\\Scripts\\python video\\skill-planner\\capture.py --email EMAIL --demo-jobs

Default: read-only against backend/career_intel.db -- it mints an access
token for the account (no login) and makes the one GET request.
--demo-jobs (for an account with too few analysed jobs, which the spec
allows): copies only that account's real resume and job preferences into a
throwaway database (video/data/capture-demo.db), saves and analyses the
app's own demo job listings there with the demo providers, then makes the
same GET. The real database is opened read-only in that mode.
"""
import argparse
import json
import os
import sqlite3
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
REAL_DB = BACKEND / "career_intel.db"
OUT_DIR = ROOT / "video" / "data"
DEMO_DB = OUT_DIR / "capture-demo.db"
DEMO_QUERIES = ["data", "machine learning", "engineer", "analyst"]
MIN_JOBS = 8
CSRF = {"X-Requested-With": "career-intel-frontend"}

LIST_SQL = """
SELECT u.email,
  (SELECT COUNT(*) FROM resumes r WHERE r.user_id = u.id
     AND r.structured_profile IS NOT NULL AND r.structured_profile != 'null'),
  (SELECT COUNT(*) FROM job_states s JOIN jobs j ON j.id = s.job_id WHERE s.user_id = u.id
     AND (s.state = 'saved' OR s.application_status IS NOT NULL)
     AND j.analysis IS NOT NULL AND j.analysis != 'null'),
  (SELECT COUNT(*) FROM job_descriptions d WHERE d.user_id = u.id
     AND d.analysis IS NOT NULL AND d.analysis != 'null')
FROM users u ORDER BY u.email
"""


def read_only(db: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)


def list_accounts() -> None:
    con = read_only(REAL_DB)
    for email, resume, tracked, jds in con.execute(LIST_SQL):
        print(f"{email:40} resume={resume} saved/applied analysed={tracked} job descriptions analysed={jds}")
    con.close()


def load_app(db: Path, demo: bool):
    os.environ["DATABASE_URL"] = f"sqlite:///{db.as_posix()}"
    if demo:
        os.environ["JOB_PROVIDER"] = "demo"
        os.environ["AI_PROVIDER"] = "demo"
    os.chdir(BACKEND)  # backend/.env (JWT_SECRET) is read from the working directory
    sys.path.insert(0, str(BACKEND))
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


def token_for(email: str) -> str:
    from sqlalchemy import select

    from app.core.security import create_access_token
    from app.database import SessionLocal
    from app.models.user import User

    with SessionLocal() as db:
        user = db.scalars(select(User).where(User.email == email)).first()
        if user is None:
            sys.exit(f"no account {email}")
        return create_access_token(user.id)


def seed_demo_account(email: str) -> None:
    """Throwaway DB only: the account's real resume and preferences."""
    con = read_only(REAL_DB)
    row = con.execute(
        "SELECT u.id, r.structured_profile FROM users u JOIN resumes r ON r.user_id = u.id WHERE u.email = ?",
        (email,),
    ).fetchone()
    if row is None or row[1] in (None, "null"):
        sys.exit(f"{email} has no structured resume")
    prefs = con.execute(
        "SELECT remote_preference, preferred_cities, preferred_countries, salary_min, salary_currency "
        "FROM user_profiles WHERE user_id = ?",
        (row[0],),
    ).fetchone()
    con.close()

    import app.models  # noqa: F401  (registers every table)
    from app.database import Base, SessionLocal, engine
    from app.models.profile import UserProfile
    from app.models.resume import Resume
    from app.models.user import User, UserRole

    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        user = User(id=str(uuid.uuid4()), email=email, password_hash="capture-only", full_name="Capture",
                    role=UserRole.USER)
        db.add(user)
        db.flush()
        db.add(Resume(user_id=user.id, original_filename="resume", storage_path="capture-only", file_type="pdf",
                      file_size_bytes=0, structured_profile=json.loads(row[1])))
        if prefs is not None:
            db.add(UserProfile(user_id=user.id, remote_preference=prefs[0],
                               preferred_cities=json.loads(prefs[1] or "[]"),
                               preferred_countries=json.loads(prefs[2] or "[]"),
                               salary_min=prefs[3], salary_currency=prefs[4]))
        db.commit()


def save_and_analyse_demo_jobs(client) -> int:
    from app.core.rate_limit import limiter

    limiter.enabled = False  # one match call per job in a row; throwaway database only
    ids: list[str] = []
    for query in DEMO_QUERIES:
        resp = client.get("/api/jobs/search", params={"keywords": query, "results_per_page": 50})
        resp.raise_for_status()
        for job in resp.json()["data"]["jobs"]:
            if job["id"] not in ids:
                ids.append(job["id"])
    for job_id in ids:
        client.put(f"/api/jobs/{job_id}/state", json={"state": "saved"}, headers=CSRF).raise_for_status()
        client.get(f"/api/jobs/{job_id}/match").raise_for_status()
    limiter.enabled = True
    return len(ids)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="accounts in the real DB with their analysed-job counts")
    ap.add_argument("--email")
    ap.add_argument("--demo-jobs", action="store_true")
    args = ap.parse_args()
    if args.list:
        list_accounts()
        return
    if not args.email:
        ap.error("--email is required")
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    if args.demo_jobs:
        DEMO_DB.unlink(missing_ok=True)
        client = load_app(DEMO_DB, demo=True)
        seed_demo_account(args.email)
        client.cookies.set("access_token", token_for(args.email))
        print(f"saved and analysed {save_and_analyse_demo_jobs(client)} demo jobs in {DEMO_DB}")
    else:
        client = load_app(REAL_DB, demo=False)
        client.cookies.set("access_token", token_for(args.email))

    start = time.perf_counter()
    resp = client.get("/api/skill-gaps")
    planner_ms = round((time.perf_counter() - start) * 1000)
    if resp.status_code != 200:
        sys.exit(f"GET /api/skill-gaps -> {resp.status_code}: {resp.text[:300]}")
    data = resp.json()["data"]
    if not args.demo_jobs and data["jobs_considered"] < MIN_JOBS:
        print(f"only {data['jobs_considered']} analysed jobs in scope (< {MIN_JOBS}); rerun with --demo-jobs")
        sys.exit(2)

    record = {
        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": ("demo job listings scored against the account's real resume" if args.demo_jobs
                   else "the account's own saved, applied and pasted jobs"),
        "demo_jobs": args.demo_jobs,
        "planner_ms": planner_ms,
        "response": data,
    }
    (OUT_DIR / "skill_gaps.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"jobs_considered={data['jobs_considered']} skills={len(data['skills'])} "
          f"path={[stop['skill'] for stop in data['path']]} planner_ms={planner_ms}")
    for skill in data["skills"][:3]:
        print(f"  {skill['skill']}: asking={skill['jobs_asking']} to_strong={skill['jobs_to_strong']} "
              f"avg_gain={skill['avg_gain']}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Write `video/skill-planner/proof.py`**

```python
"""Collect the proof numbers for scene 7 into video/data/proof.json.

Each part runs one of the project's own checks in the foreground and stores
the count its runner prints. Run the parts one at a time:

  C:\\Python314\\python.exe video\\skill-planner\\proof.py backend    # full pytest
  C:\\Python314\\python.exe video\\skill-planner\\proof.py frontend   # vitest
  C:\\Python314\\python.exe video\\skill-planner\\proof.py e2e        # playwright --list (Task 7 ran them all)
  C:\\Python314\\python.exe video\\skill-planner\\proof.py perf       # the 2 s budget test and its timing
  C:\\Python314\\python.exe video\\skill-planner\\proof.py git
"""
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "video" / "data" / "proof.json"
PY = str(ROOT / "backend" / "venv" / "Scripts" / "python.exe")
NPX = "npx.cmd" if sys.platform == "win32" else "npx"


def run(cmd: list[str], cwd: Path) -> str:
    env = {**os.environ, "NO_COLOR": "1", "FORCE_COLOR": "0"}
    proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = proc.stdout + proc.stderr
    if proc.returncode != 0:
        print(out[-3000:])
        sys.exit(f"{' '.join(cmd)} failed ({proc.returncode})")
    return out


def grab(pattern: str, text: str) -> str:
    match = re.search(pattern, text)
    if not match:
        print(text[-3000:])
        sys.exit(f"pattern {pattern!r} not found")
    return match.group(1)


def main() -> None:
    part = sys.argv[1]
    proof = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    if part == "backend":
        out = run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider"], ROOT / "backend")
        proof["backend_tests_passed"] = int(grab(r"(\d+) passed", out))
    elif part == "frontend":
        out = run([NPX, "vitest", "run"], ROOT / "frontend")
        proof["frontend_tests_passed"] = int(grab(r"Tests\s+(\d+) passed", out))
    elif part == "e2e":
        out = run([NPX, "playwright", "test", "--list"], ROOT / "frontend")
        proof["e2e_tests"] = int(grab(r"Total: (\d+) tests? in", out))
    elif part == "perf":
        out = run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-s", "tests/test_skill_gaps_perf.py"],
                  ROOT / "backend")
        proof["perf_seconds"] = float(grab(r"path\): ([\d.]+)s", out))
    elif part == "git":
        proof["commit"] = run(["git", "rev-parse", "--short", "HEAD"], ROOT).strip()
        proof["commits"] = int(run(["git", "rev-list", "--count", "HEAD"], ROOT).strip())
    else:
        sys.exit(f"unknown part {part!r}")
    proof["date"] = date.today().isoformat()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(proof, indent=2), encoding="utf-8")
    print(json.dumps(proof, indent=2))


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Write `video/skill-planner/screenshot.py`**

```python
"""Screenshot the running Skill Planner for scene 6 of the video.

Starts the real backend (uvicorn, backend venv) and the built frontend
(`next start`) as child processes on spare ports, opens /skill-planner as
the chosen account and saves video/assets/skill-planner.png at 1920x1080.
The access token comes from the backend's own create_access_token and is
only held in memory. Build the frontend first (`npx next build`).

  C:\\Python314\\python.exe video\\skill-planner\\screenshot.py --email EMAIL [--db PATH] [--skill NAME]

--db defaults to backend/career_intel.db; pass video/data/capture-demo.db
when the capture used --demo-jobs, so the page shows the captured data.
"""
import argparse
import os
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
BACKEND, FRONTEND = ROOT / "backend", ROOT / "frontend"
PY = str(BACKEND / "venv" / "Scripts" / "python.exe")
NPX = "npx.cmd" if sys.platform == "win32" else "npx"
OUT = ROOT / "video" / "assets" / "skill-planner.png"
API_PORT, WEB_PORT = 8124, 3124


def wait_for_port(port: int, seconds: int = 120) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        with socket.socket() as sock:
            sock.settimeout(1)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.5)
    sys.exit(f"nothing listening on {port} after {seconds}s")


def stop(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--db", default=str(BACKEND / "career_intel.db"))
    ap.add_argument("--skill", default=None, help="skill to select; default is the top-ranked one")
    args = ap.parse_args()
    db = Path(args.db).resolve()
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    row = con.execute("SELECT id FROM users WHERE email = ?", (args.email,)).fetchone()
    con.close()
    if row is None:
        sys.exit(f"no account {args.email} in {db}")

    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db.as_posix()}", "FRONTEND_ORIGIN": f"http://localhost:{WEB_PORT}"}
    token = subprocess.run(
        [PY, "-c", f"from app.core.security import create_access_token; print(create_access_token({row[0]!r}))"],
        cwd=BACKEND, env=env, capture_output=True, text=True, check=True,
    ).stdout.strip()

    api = subprocess.Popen([PY, "-m", "uvicorn", "app.main:app", "--port", str(API_PORT)], cwd=BACKEND, env=env)
    web = subprocess.Popen([NPX, "next", "start", "--port", str(WEB_PORT)], cwd=FRONTEND,
                           env={**os.environ, "BACKEND_URL": f"http://localhost:{API_PORT}"})
    try:
        wait_for_port(API_PORT)
        wait_for_port(WEB_PORT)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
            context.add_cookies([{"name": "access_token", "value": token, "url": f"http://localhost:{WEB_PORT}"}])
            page = context.new_page()
            page.goto(f"http://localhost:{WEB_PORT}/skill-planner")
            page.get_by_text("If you learned one more skill, which jobs would move?").wait_for(timeout=60000)
            if args.skill:
                page.get_by_role("option", name=args.skill).first.click()
            OUT.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(OUT))
            browser.close()
        print(OUT)
    finally:
        stop(web)
        stop(api)


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: Choose the account**

Run (foreground): `cd /e/career-intel-platform && backend/venv/Scripts/python video/skill-planner/capture.py --list`
Expected: one line per local account. Use the user's own account (`noorulshaffi@gmail.com`) if it is listed with `resume=1`. If it is not listed, stop and ask the user which account to use.

- [ ] **Step 6: Capture**

Run (foreground): `cd /e/career-intel-platform && backend/venv/Scripts/python video/skill-planner/capture.py --email noorulshaffi@gmail.com`
Expected: a `jobs_considered=... skills=... path=[...] planner_ms=...` line, the top three skills, and `video/data/skill_gaps.json` written.

If it exits with code 2 ("rerun with --demo-jobs"), rerun with `--demo-jobs` added. The spec allows demo jobs when the account has too few. Expect `saved and analysed N demo jobs`, then the same summary.

In both cases, check that the response has at least one skill with `jobs_to_strong >= 1` and a path of at least one stop. If not, report the summary to the user before going on, because scenes 3 and 4 need them.

- [ ] **Step 7: Proof numbers**

Run each of these as its own foreground call (the backend part takes a few minutes; use a timeout of 600000):
```
cd /e/career-intel-platform && /c/Python314/python.exe video/skill-planner/proof.py backend
cd /e/career-intel-platform && /c/Python314/python.exe video/skill-planner/proof.py frontend
cd /e/career-intel-platform && /c/Python314/python.exe video/skill-planner/proof.py e2e
cd /e/career-intel-platform && /c/Python314/python.exe video/skill-planner/proof.py perf
cd /e/career-intel-platform && /c/Python314/python.exe video/skill-planner/proof.py git
```
Expected: the final print shows all seven keys. `backend_tests_passed` should be 1060, `frontend_tests_passed` 153, `perf_seconds` below 2, and `e2e_tests` the Playwright total.

- [ ] **Step 8: Screenshot**

Run (foreground, timeout 600000): `cd /e/career-intel-platform/frontend && npx next build`. Then:
`cd /e/career-intel-platform && /c/Python314/python.exe video/skill-planner/screenshot.py --email noorulshaffi@gmail.com`
Add `--db video/data/capture-demo.db` if Step 6 used `--demo-jobs`.
Expected: the script prints `...\video\assets\skill-planner.png` and both servers are stopped.

Open the PNG with the Read tool. It must show the real Skill Planner: the header line, the band counts, the ranked list and the band-move table, with the same top skill and counts as `skill_gaps.json`. It must not show an error state, a login page, or any contact details.

- [ ] **Step 9: Commit (scripts only; the data and the PNG are git-ignored)**

```bash
cd /e/career-intel-platform && git status --short video/ && git add .gitignore video/skill-planner/capture.py video/skill-planner/proof.py video/skill-planner/screenshot.py && git -c user.name="Noorulhuda Shaik" -c user.email=noorulshaffi@gmail.com commit -q -F - <<'EOF'
chore(video): capture real skill-gap data, proof counts and a page screenshot

capture.py saves a real GET /api/skill-gaps response (read-only against
the local DB, or demo jobs scored against the real resume in a throwaway
DB); proof.py records the test runners' own counts; screenshot.py shoots
the running page. Captured data stays out of git.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UWCQJkzrqBGpoUS7H8MYvj
EOF
```
Expected: `git status --short video/` lists only the three new scripts, with nothing under `video/data/` or `video/assets/`.

---

### Task 10: Video narration: cue builder, script and narrate.py options

The script is written first and every scene is timed to it. A builder turns the captured JSON into the caption cues, the scene table, the narration script and one JS data file for the timeline page. A number in the voice-over can therefore only come from the capture.

**Files:**
- Create: `video/skill-planner/build_data.py`, which writes `video/data/cues.json`, `video/data/skill-planner-data.js` and `video/SKILL_PLANNER_SCRIPT.md`
- Create (generated, committed): `video/SKILL_PLANNER_SCRIPT.md`
- Modify: `video/narrate.py`: replace the module head (lines 1-20) and the cue parsing (lines 46-49) with argparse options; everything else stays the same
- Modify: `.gitignore`: add the Piper venv, voice model and WAV files

**Interfaces:**
- Consumes (Task 9): `video/data/skill_gaps.json` (`captured_at`, `source`, `demo_jobs`, `planner_ms`, `response`) and `video/data/proof.json` (`backend_tests_passed`, `frontend_tests_passed`, `e2e_tests`, `perf_seconds`, `commit`, `commits`, `date`).
- Produces (Tasks 11 and 12 rely on these):
  - `video/data/cues.json`: a list of `[start: float, end: float, text: str]`
  - `video/data/skill-planner-data.js`: defines `window.SKILL_GAPS` (the `response` object), `window.PROOF`, `window.SOURCE` (`{captured_at, source, demo_jobs, planner_ms}`), `window.SCENES` (`[{id, a, b, name}]`, ids `s1`–`s7`), `window.CUES` (same as cues.json) and `window.DURATION` (92)
  - `video/narrate.py [out] [--html PAGE] [--cues FILE] [--duration S] [--min-cues N]`. The defaults are unchanged (`career-intel-3min.html`, 180 s, at least 20 cues), so `python narrate.py narration.wav` still voices the 3-minute video exactly as before.
  - `video/data/skill-planner-narration.wav`, the 92 s mono voice track

- [ ] **Step 1: Write `video/skill-planner/build_data.py`**

```python
"""Build the Transit Map video's cues, data file and narration script from
the captured JSON, so every number on screen and in the voice-over comes
from a real /api/skill-gaps response (video/data/skill_gaps.json) and the
test runners' own counts (video/data/proof.json).

  C:\\Python314\\python.exe video\\skill-planner\\build_data.py

Writes video/data/cues.json (narrate.py --cues), video/data/
skill-planner-data.js (loaded by video/skill-planner.html) and
video/SKILL_PLANNER_SCRIPT.md. Edit this file, not the outputs.
"""
import json
from pathlib import Path

VIDEO = Path(__file__).resolve().parents[1]
DATA = VIDEO / "data"
DURATION = 92.0
SCENES = [
    {"id": "s1", "a": 0.0, "b": 9.4, "name": "Question"},
    {"id": "s2", "a": 9.0, "b": 22.4, "name": "Your jobs"},
    {"id": "s3", "a": 22.0, "b": 46.4, "name": "One skill"},
    {"id": "s4", "a": 46.0, "b": 60.4, "name": "The route"},
    {"id": "s5", "a": 60.0, "b": 72.4, "name": "Honesty"},
    {"id": "s6", "a": 72.0, "b": 80.4, "name": "In the app"},
    {"id": "s7", "a": 80.0, "b": 92.01, "name": "Proof"},
]
SMALL = ["no", "one", "two", "three"]


def count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def build_cues(resp: dict, proof: dict, source: dict) -> list[list]:
    n = resp["jobs_considered"]
    strong_now = resp["current_bands"]["Apply First"] + resp["current_bands"]["Strong Match"]
    assert resp["skills"] and resp["path"], "capture has no ranked skill or no path; see Task 9 Step 6"
    top, path = resp["skills"][0], resp["path"]
    route = ", then ".join(stop["skill"] for stop in path)
    steps = len(path)
    who = (
        f"Here are {n} job listings from the app's demo data, scored against a real CV."
        if source["demo_jobs"]
        else f"Here are {n} real jobs from one account: saved, applied to, or pasted in."
    )
    if top["jobs_to_strong"] >= 1:
        top_line = (f"Learning {top['skill']} would lift {top['jobs_to_strong']} of the "
                    f"{count(top['jobs_asking'], 'job')} that ask for it into Strong Match or higher.")
    else:
        top_line = (f"Learning {top['skill']} would raise the {count(top['jobs_asking'], 'job')} that ask for it "
                    f"by {top['avg_gain']} points on average.")
    return [
        [0.6, 4.4, "A CV can't say everything."],
        [4.6, 8.6, "So which one skill is worth learning next?"],
        [9.2, 14.8, who],
        [15.0, 21.6, f"Each one is a station, grouped by how well the CV fits today. "
                     f"{strong_now} are at Strong Match or better."],
        [22.4, 28.6, "The planner takes each skill the ads ask for that the CV doesn't list,"],
        [28.8, 34.4, "and re-scores every job with the same matcher, as if the CV listed it."],
        [34.6, 40.8, top_line],
        [41.0, 45.6, "No guesswork: every number is the real score, recomputed."],
        [46.4, 52.0, f"Then it plans a route: {SMALL[steps] if steps < 4 else steps} "
                     f"skill{'s' if steps != 1 else ''}, chosen one at a time."],
        [52.2, 59.4, f"{route}: {path[-1]['cumulative_strong']} jobs at Strong Match or better, up from {strong_now}."],
        [60.4, 65.2, "It never edits your CV. Only skills you confirm count."],
        [65.4, 71.6, "Already know one? Say where you used it, with the existing \u201cI have this\u201d flow."],
        [72.4, 79.4, "This is the Skill Planner in the running app, on the same data."],
        [80.4, 86.2, f"{proof['backend_tests_passed']} backend tests, {proof['frontend_tests_passed']} component tests, "
                     f"{proof['e2e_tests']} browser tests."],
        [86.4, 91.4, f"This request took {source['planner_ms']} milliseconds; the tested budget is two seconds "
                     f"for a hundred jobs."],
    ]


def script_md(cues: list[list], source: dict, proof: dict) -> str:
    rows = []
    for i, scene in enumerate(SCENES):
        # Scenes overlap by 0.4 s for the cross-fade; a cue belongs to the scene it starts in.
        end = SCENES[i + 1]["a"] if i + 1 < len(SCENES) else DURATION
        text = " ".join(t for a, _, t in cues if scene["a"] <= a < end)
        rows.append(f"| {int(scene['a']) // 60}:{int(scene['a']) % 60:02d} | {scene['name']} | {text} |")
    words = sum(len(t.split()) for _, _, t in cues)
    jobs_line = ("demo job listings from the app's own demo data, scored against the author's real CV"
                 if source["demo_jobs"] else "the author's own saved, applied and pasted jobs")
    return "\n".join([
        "# Skill Planner \"Transit Map\": 90-second video script",
        "",
        f"About {words} words. Generated by `video/skill-planner/build_data.py` from `video/data/skill_gaps.json`",
        f"(captured {source['captured_at']}) and `video/data/proof.json` ({proof['date']}, commit {proof['commit']}).",
        "Edit the builder, not this file. The captions in `SkillPlanner-Motion.mp4` use exactly this text and timing.",
        "",
        "**Regenerate** (Windows, from the repo root; see the 3-minute video's `NARRATION_SCRIPT.md` for the Piper setup):",
        "",
        "```",
        "backend\\venv\\Scripts\\python video\\skill-planner\\capture.py --email EMAIL   (add --demo-jobs if it says so)",
        "C:\\Python314\\python.exe video\\skill-planner\\proof.py backend   (then frontend, e2e, perf, git)",
        "C:\\Python314\\python.exe video\\skill-planner\\build_data.py",
        "cd video && tts\\Scripts\\python narrate.py data\\skill-planner-narration.wav --cues data\\cues.json --duration 92 --min-cues 12",
        "C:\\Python314\\python.exe render.py skill-planner.html data\\skill-planner-silent.mp4",
        "ffmpeg -i data\\skill-planner-silent.mp4 -i data\\skill-planner-narration.wav -map 0:v -map 1:a -c:v copy "
        "-af \"loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000\" -ac 2 -c:a aac -b:a 160k -shortest SkillPlanner-Motion.mp4",
        "```",
        "",
        "| Time | Scene | Narration |",
        "|---|---|---|",
        *rows,
        "",
        "## What's real on screen",
        "",
        f"- **Stations, counts, skill names, scores and the route:** one real `GET /api/skill-gaps` response, captured "
        f"{source['captured_at']}, over {jobs_line}.",
        "- **In the app:** a Playwright screenshot of the running Skill Planner on the same data.",
        f"- **Test counts:** the runners' own output on {proof['date']} (commit {proof['commit']}); the 2 s budget is "
        f"`backend/tests/test_skill_gaps_perf.py`, which measured {proof['perf_seconds']} s.",
        "- **\"I have this\" scene:** illustrative only. It shows the existing flow; no skill was confirmed for the video.",
        "- **Map geometry:** where lines and stations sit is illustrative layout. Only the numbers, labels and band colours are data.",
        "",
    ])


def main() -> None:
    record = json.loads((DATA / "skill_gaps.json").read_text(encoding="utf-8"))
    proof = json.loads((DATA / "proof.json").read_text(encoding="utf-8"))
    for key in ("backend_tests_passed", "frontend_tests_passed", "e2e_tests", "perf_seconds", "commit", "date"):
        assert key in proof, f"proof.json lacks {key}; run the matching proof.py part"
    resp = record["response"]
    source = {k: record[k] for k in ("captured_at", "source", "demo_jobs", "planner_ms")}
    cues = build_cues(resp, proof, source)
    for (a, b, _), nxt in zip(cues, cues[1:] + [[DURATION, DURATION, ""]]):
        assert a < b <= nxt[0], f"cue {a}-{b} overlaps the next one"
    (DATA / "cues.json").write_text(json.dumps(cues, indent=1, ensure_ascii=False), encoding="utf-8")
    js = "".join(
        f"window.{name} = {json.dumps(value, ensure_ascii=False)};\n"
        for name, value in (("SKILL_GAPS", resp), ("PROOF", proof), ("SOURCE", source), ("SCENES", SCENES),
                            ("CUES", cues), ("DURATION", DURATION))
    )
    (DATA / "skill-planner-data.js").write_text(js, encoding="utf-8")
    (VIDEO / "SKILL_PLANNER_SCRIPT.md").write_text(script_md(cues, source, proof), encoding="utf-8")
    for a, b, text in cues:
        print(f"{a:5.1f}-{b:5.1f}  {text}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Make `video/narrate.py` take options (backward compatible)**

Replace lines 1-20 (the docstring through `DURATION = 180.0`) with:

```python
"""Synthesise a video's caption cues with Piper and place each one at its
cue time, so the voice lines up with the captions and the animation.

Reads CUES from the video HTML's `const CUES = [` block (single source of
truth), or from a JSON list of [start, end, text] with --cues, and writes a
mono WAV of --duration seconds. A line that runs longer than its slot is
re-synthesised slightly faster (never below 0.9x length) before anything
else. With no options it voices career-intel-3min.html exactly as before:

  python narrate.py narration.wav
  python narrate.py data\\skill-planner-narration.wav --cues data\\cues.json --duration 92 --min-cues 12
"""
import argparse
import json
import re
import sys
import wave
from pathlib import Path

import numpy as np
from piper import PiperVoice, SynthesisConfig

HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("out", nargs="?", default=str(HERE / "narration.wav"))
ap.add_argument("--html", default=str(HERE / "career-intel-3min.html"), help="page whose `const CUES = [` block is read")
ap.add_argument("--cues", default=None, help="JSON list of [start, end, text]; used instead of --html")
ap.add_argument("--duration", type=float, default=180.0)
ap.add_argument("--min-cues", type=int, default=20)
args = ap.parse_args()
OUT = Path(args.out)
DURATION = args.duration
```

Replace the four cue-parsing lines (`src = HTML.read_text(...)` through `assert len(cues) >= 20, ...`) with:

```python
if args.cues:
    cues = [(float(a), float(b), str(t)) for a, b, t in json.loads(Path(args.cues).read_text(encoding="utf-8"))]
else:
    src = Path(args.html).read_text(encoding="utf-8")
    block = src[src.index("const CUES = [") : src.index("];", src.index("const CUES = ["))]
    cues = [(float(a), float(b), json.loads('"' + t + '"')) for a, b, t in re.findall(r'\[([\d.]+),\s*([\d.]+),\s*"((?:[^"\\]|\\.)*)"\]', block)]
assert len(cues) >= args.min_cues, f"parsed only {len(cues)} cues"
```

Leave `SAY`, `spoken`, `synth`, the placement loop and the report unchanged. `sys` stays imported, even though `sys.argv` is no longer read directly.

- [ ] **Step 3: Ignore the voice tooling**

In `.gitignore`, after the `video/data/` block from Task 9, add:

```
# Piper venv, voice model and voice tracks (reinstall per NARRATION_SCRIPT.md)
video/tts/
video/*.onnx
video/*.onnx.json
video/*.wav
```

- [ ] **Step 4: Build the cues and the script**

Run (foreground): `cd /e/career-intel-platform && /c/Python314/python.exe video/skill-planner/build_data.py`
Expected: 15 printed cue lines with real numbers from the capture, and the three output files written. Read `video/SKILL_PLANNER_SCRIPT.md`. Every number in it must appear in `video/data/skill_gaps.json` or `video/data/proof.json`, and the words "you match" must not appear.

- [ ] **Step 5: Reinstall Piper (Python 3.11 venv) and voice the track**

These run in the foreground because they need the network. They download about 110 MB.
```
"/c/Users/Sknoo/AppData/Local/Programs/Python/Python311/python.exe" -m venv /e/career-intel-platform/video/tts
/e/career-intel-platform/video/tts/Scripts/python -m pip install piper-tts numpy
cd /e/career-intel-platform/video && tts/Scripts/python -m piper.download_voices en_GB-cori-high
cd /e/career-intel-platform/video && tts/Scripts/python narrate.py data/skill-planner-narration.wav --cues data/cues.json --duration 92 --min-cues 12
```
Expected: the last command prints `15 lines, sample rate <rate>, wrote ...data\skill-planner-narration.wav`, one timing line per cue, then `overflowing lines: 0`.

If any line overflows, change that cue's times (or trim its fixed wording, never a number) in `build_data.py`, keeping every cue inside its scene and `DURATION` at or below 95. Then rerun Steps 4 and 5. Check that `git diff video/narrate.py` shows only the head and parsing changes.

- [ ] **Step 6: Commit**

```bash
cd /e/career-intel-platform && git status --short && git add .gitignore video/narrate.py video/skill-planner/build_data.py video/SKILL_PLANNER_SCRIPT.md && git -c user.name="Noorulhuda Shaik" -c user.email=noorulshaffi@gmail.com commit -q -F - <<'EOF'
feat(video): Transit Map narration built from the captured data

build_data.py turns the real /api/skill-gaps capture and the test
runners' counts into the captions, scene table, script and the page's
data file. narrate.py gains --cues/--html/--duration/--min-cues; its
defaults still voice the 3-minute video unchanged.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UWCQJkzrqBGpoUS7H8MYvj
EOF
```
Expected: `git status --short` shows nothing from `video/tts/`, `video/data/`, `*.onnx` or `*.wav`.

---

### Task 11: Video timeline HTML ("Transit Map")

A seekable 1920×1080 page in the established pipeline format: `window.DURATION`, `window.seek(t)` drawing the exact state at time t, and `window.READY`. It uses the `SCENES` + `CUES` + caption-band + chapter-rail scaffold from `video/career-intel-3min.html` (lines 240-266 and 372-379). Its look is its own, and it is unrelated to the 3-minute video:
- an off-white background with Beck-style lines at 45° and 90°, one bold colour per skill;
- stations as white dots with dark rings, set in Overpass;
- a station fills with its band colour when its job crosses into Strong Match.

**Files:**
- Create: `video/skill-planner.html`

**Interfaces:**
- Consumes (Task 10): `video/data/skill-planner-data.js`, which defines `window.SKILL_GAPS` (the Shared-contract `data` object), `window.PROOF`, `window.SOURCE`, `window.SCENES`, `window.CUES` and `window.DURATION`. Consumes (Task 9): `video/assets/skill-planner.png`.
- Produces (Task 12 uses these): `video/skill-planner.html` exposing `window.DURATION` (from the data file), `window.seek(t)`, `window.READY`, and `window.CROSSED`, which is the number of lit stations at the current time and is used by the self-check.
- Scene times are fixed by `SCENES` and `CUES` from the builder. The page never hard-codes a number shown on screen; every count comes from `window.SKILL_GAPS` or `window.PROOF`.

- [ ] **Step 0: Invoke the design skills**

Invoke `dataviz`, `frontend-design:frontend-design`, `ui-ux-pro-max:ui-ux-pro-max` and `web-design-guidelines` with the Skill tool. Then run the dataviz skill's colour validator on the palette below against the paper colour `#f4f1ea`, and adjust any colour it fails:
- band colours: Apply First `#dc241f`, Strong Match `#00782a`, Consider `#e8a200`, Stretch `#8a8f98`, Low Match `#b7bbc2`. Apply First, Strong Match and Consider follow the app's chip hues (red, emerald, amber).
- skill-line colours: `#0019a8`, `#7b2d8e`, `#0098d4`.

You may restyle and re-time the motion inside each scene's window. Do not change the data bindings, the illustrative labels, or the scene and cue times; those are Task 10's.

- [ ] **Step 1: Write `video/skill-planner.html`**

```html
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=1920, height=1080">
<title>Skill Planner Transit Map</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Overpass:wght@400;600;800&display=block" rel="stylesheet">
<style>
:root {
  --paper: #f4f1ea; --ink: #1d1f24; --muted: #686c75; --rule: #d6d0c2;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body { width: 1920px; height: 1080px; overflow: hidden; background: var(--paper); color: var(--ink);
  font-family: "Overpass", system-ui, sans-serif; font-variant-numeric: tabular-nums; font-variant-ligatures: none; }
.scene, .layer { position: absolute; inset: 0; opacity: 0; }
svg { position: absolute; inset: 0; }
svg text { font-family: "Overpass", system-ui, sans-serif; }
.big { position: absolute; left: 160px; font-size: 96px; font-weight: 800; letter-spacing: -1.5px; line-height: 1.05; }
.sub { position: absolute; left: 160px; font-size: 44px; color: var(--muted); }
.tag { position: absolute; font-size: 18px; font-weight: 600; letter-spacing: 2px; text-transform: uppercase; color: var(--muted); }
.pill { position: absolute; left: 160px; top: 70px; padding: 6px 20px; border-radius: 999px; color: #fff; font-size: 34px; font-weight: 800; }
.quote { position: absolute; left: 160px; top: 140px; max-width: 1250px; font-size: 28px; font-style: italic; color: var(--muted); }
.panel { position: absolute; left: 1490px; top: 230px; width: 340px; font-size: 22px; }
.panel h3 { font-size: 18px; letter-spacing: 2px; text-transform: uppercase; color: var(--muted); margin-bottom: 12px; }
.panel li { list-style: none; display: flex; justify-content: space-between; gap: 12px; padding: 8px 0; border-top: 2px solid var(--rule); }
.fact { position: absolute; top: 300px; width: 480px; }
.fact b { display: block; font-size: 120px; font-weight: 800; letter-spacing: -2px; }
.fact span { font-size: 30px; color: var(--muted); }
.frame { position: absolute; left: 260px; top: 110px; width: 1400px; height: 788px; border: 3px solid var(--ink); border-radius: 12px; overflow: hidden; background: #fff; }
.frame img { width: 100%; height: 100%; object-fit: cover; object-position: top left; transform-origin: 30% 20%; }
.chip { display: inline-block; padding: 10px 22px; border: 2px solid var(--ink); border-radius: 999px; font-size: 30px; background: #fff; }
#cap { position: absolute; left: 50%; bottom: 70px; transform: translateX(-50%); width: max-content; max-width: 1500px; opacity: 0;
  padding: 14px 30px; background: var(--ink); color: var(--paper); font-size: 34px; line-height: 1.3; text-align: center; border-radius: 6px; }
#rail { position: absolute; left: 160px; right: 160px; bottom: 34px; height: 4px; background: var(--rule); }
#railfill { height: 100%; width: 0; background: var(--ink); }
.ch { position: absolute; top: 10px; font-size: 15px; color: var(--muted); white-space: nowrap; }
</style>
</head>
<body>
<div class="scene" id="s1">
  <div class="big" id="q1" style="top:360px">A CV can’t say everything.</div>
  <div class="sub" id="q2" style="top:500px">So which one skill is worth learning next?</div>
</div>

<div class="layer" id="maplayer">
  <svg width="1920" height="1080"><g id="lines"></g><g id="stations"></g><g id="labels"></g></svg>
  <div class="tag" id="illus" style="left:160px;top:960px"></div>
</div>
<div class="scene" id="s2"><div class="tag" id="s2tag" style="left:160px;top:96px"></div></div>
<div class="scene" id="s3">
  <div class="pill" id="pill"></div>
  <div class="quote" id="quote"></div>
  <div class="tag" id="counter" style="left:1490px;top:180px;font-size:22px;color:var(--ink)"></div>
  <div class="panel" id="moves"><h3>If you learned it</h3><ul id="movelist"></ul></div>
</div>

<div class="scene" id="s4">
  <svg id="route" width="1920" height="1080"></svg>
  <div class="tag" id="s4tag" style="left:160px;top:96px"></div>
  <div class="big" id="cum" style="top:720px;font-size:64px"></div>
</div>

<div class="scene" id="s5">
  <div class="big" id="h1" style="top:250px">It never edits your CV.</div>
  <div class="sub" id="h2" style="top:380px">Only skills you confirm count.</div>
  <div style="position:absolute;left:160px;top:520px;display:flex;gap:24px;align-items:center">
    <span class="chip" id="f1">your skill · I have this</span>
    <span class="chip" id="f2">Where did you use it? Role or project ▾</span>
    <span class="chip" id="f3" style="background:var(--ink);color:var(--paper)">Confirm</span>
  </div>
  <div class="tag" style="left:160px;top:640px">Illustrative: the existing “I have this” flow. Nothing was confirmed for this video.</div>
</div>

<div class="scene" id="s6">
  <div class="frame"><img id="shot" src="assets/skill-planner.png" alt=""></div>
  <div class="tag" style="left:260px;top:924px">Real screenshot: the Skill Planner in the running app, same data</div>
</div>

<div class="scene" id="s7">
  <div class="fact" id="p0" style="left:160px"><b id="p0n"></b><span>backend tests</span></div>
  <div class="fact" id="p1" style="left:700px"><b id="p1n"></b><span>component tests</span></div>
  <div class="fact" id="p2" style="left:1240px"><b id="p2n"></b><span>browser tests</span></div>
  <div id="end" style="position:absolute;left:160px;top:620px">
    <div style="font-size:72px;font-weight:800">Career Intel Platform</div>
    <div style="font-size:32px;color:var(--muted);margin-top:10px">Skill Planner · FastAPI · SQLAlchemy · Next.js · Playwright</div>
    <div class="tag" id="srcline" style="position:static;margin-top:24px"></div>
  </div>
</div>

<div id="cap"></div>
<div id="rail"><div id="railfill"></div></div>

<script src="data/skill-planner-data.js"></script>
<script>
// Every number drawn here comes from window.SKILL_GAPS / window.PROOF
// (video/data/skill-planner-data.js, built from a real /api/skill-gaps
// capture). Positions are illustrative layout only.
const G = window.SKILL_GAPS, PROOF_DATA = window.PROOF, SRC = window.SOURCE;
const TOTAL = window.DURATION, SCENE_LIST = window.SCENES, CUE_LIST = window.CUES;
const $ = (id) => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const prog = (t, a, b) => clamp((t - a) / (b - a));
const eo = (x) => 1 - Math.pow(1 - x, 3);
const lerp = (a, b, x) => a + (b - a) * x;
const win = (t, a, b, f = 0.5) => Math.min(prog(t, a, a + f), 1 - prog(t, b - f, b));
function show(node, x, dy = 18) { node.style.opacity = x; node.style.transform = `translateY(${(1 - eo(x)) * dy}px)`; }
function svg(tag, attrs, parent) {
  const node = document.createElementNS(NS, tag);
  for (const k in attrs) node.setAttribute(k, attrs[k]);
  parent.appendChild(node);
  return node;
}
// Same thresholds as app/core/application_priority.priority_for_score.
const bandOf = (s) => (s >= 85 ? "Apply First" : s >= 70 ? "Strong Match" : s >= 55 ? "Consider" : s >= 40 ? "Stretch" : "Low Match");

const BANDS = ["Low Match", "Stretch", "Consider", "Strong Match", "Apply First"]; // left to right: moving right is moving up
const COLOUR = { "Apply First": "#dc241f", "Strong Match": "#00782a", "Consider": "#e8a200", "Stretch": "#8a8f98", "Low Match": "#b7bbc2" };
const LINES = ["#0019a8", "#7b2d8e", "#0098d4"];
const TOP = G.skills[0];
const STRONG_NOW = G.current_bands["Apply First"] + G.current_bands["Strong Match"];
// Motion windows inside the scenes, matched to the cues from build_data.py.
const T = { stations: [9.6, 15.0], draw: [22.6, 28.6], count: [34.6, 40.8], route: [46.8, 58.6] };

const STATIONS = [];
let LINE = null, LINE_LEN = 0, STOPS = [];

function layout() {
  SCENE_LIST.forEach((s, i) => {
    const d = document.createElement("div");
    d.className = "ch"; d.id = "ch" + i; d.textContent = s.name;
    d.style.left = (s.a / TOTAL) * 100 + "%";
    $("rail").appendChild(d);
  });

  // The map: one white station per analysed job, in its current band's column.
  const maxCount = Math.max(1, ...BANDS.map((b) => G.current_bands[b]));
  const gap = Math.max(14, Math.min(54, Math.floor(Math.sqrt((230 * 520) / maxCount))));
  const r = Math.max(4, Math.round(gap * 0.28));
  const perRow = Math.max(1, Math.floor(230 / gap) + 1);
  BANDS.forEach((b, bi) => {
    const cx = 300 + bi * 260, n = G.current_bands[b];
    const head = svg("text", { x: cx, y: 230, "text-anchor": "middle", "font-size": 26, "font-weight": 800, fill: COLOUR[b] }, $("labels"));
    head.textContent = b;
    const sub = svg("text", { x: cx, y: 262, "text-anchor": "middle", "font-size": 22, fill: "#686c75" }, $("labels"));
    sub.textContent = `${n} job${n === 1 ? "" : "s"}`;
    const mine = TOP.band_moves.filter((m) => m.from === b);
    const cols = Math.min(perRow, Math.max(1, n));
    for (let k = 0; k < n; k++) {
      const x = cx - ((cols - 1) * gap) / 2 + (k % cols) * gap;
      const y = 310 + Math.floor(k / cols) * gap;
      const move = mine[k] || null;
      const c = svg("circle", { cx: x, cy: y, r, fill: "#fff", stroke: "#1d1f24", "stroke-width": Math.max(2, r * 0.3) }, $("stations"));
      const label = move
        ? svg("text", { x, y: y - r - 6, "text-anchor": "middle", "font-size": Math.max(12, r + 4), "font-weight": 800, fill: "#1d1f24" }, $("labels"))
        : null;
      STATIONS.push({ c, x, y, label, move, at: lerp(T.stations[0], T.stations[1], STATIONS.length / Math.max(1, G.jobs_considered)) });
    }
  });

  // The top skill's line through every station that asks for it: 45 and 90 degree segments only.
  const pts = STATIONS.filter((s) => s.move).sort((a, b) => a.x - b.x || a.y - b.y);
  if (pts.length) {
    let d = `M${pts[0].x - 140} ${pts[0].y} L${pts[0].x} ${pts[0].y}`;
    for (let i = 1; i < pts.length; i++) {
      const p = pts[i - 1], q = pts[i], dx = q.x - p.x, dy = q.y - p.y, s = Math.min(Math.abs(dx), Math.abs(dy));
      d += ` L${p.x + Math.sign(dx) * s} ${p.y + Math.sign(dy) * s} L${q.x} ${q.y}`;
    }
    const last = pts[pts.length - 1];
    d += ` L${last.x + 140} ${last.y}`;
    LINE = svg("path", { d, fill: "none", stroke: LINES[0], "stroke-width": Math.max(8, Math.round(r * 0.9)), "stroke-linejoin": "round", "stroke-linecap": "round" }, $("lines"));
    LINE_LEN = LINE.getTotalLength();
    LINE.style.strokeDasharray = LINE_LEN;
  }
  $("pill").textContent = TOP.skill;
  $("pill").style.background = LINES[0];
  $("quote").textContent = TOP.ad_wording.length ? `How the ads put it: “${TOP.ad_wording[0]}”` : "";
  TOP.band_moves.slice(0, 6).forEach((m) => {
    const li = document.createElement("li");
    const name = document.createElement("span");
    name.textContent = m.title.length > 24 ? m.title.slice(0, 23) + "…" : m.title;
    const score = document.createElement("b");
    score.textContent = `${m.before} → ${m.after}`;
    li.append(name, score);
    $("movelist").appendChild(li);
  });
  const day = SRC.captured_at.slice(0, 10);
  $("s2tag").textContent = SRC.demo_jobs ? "Demo job listings, scored against a real CV, by today’s band" : "Saved, applied and pasted jobs, by today’s band";
  $("illus").textContent = `Layout illustrative · every number from a real /api/skill-gaps capture, ${day}`;

  // The route: one coloured segment per stop.
  const route = $("route"), n = G.path.length, x0 = 260, x1 = 1660, y = 520;
  const xs = G.path.map((_, i) => x0 + ((i + 1) * (x1 - x0)) / (n + 1));
  $("s4tag").textContent = `A ${n}-skill route, chosen one stop at a time · layout illustrative`;
  STOPS = G.path.map((stop, i) => {
    const from = i === 0 ? x0 : xs[i - 1];
    const seg = svg("path", { d: `M${from} ${y} L${xs[i]} ${y}`, stroke: LINES[i % LINES.length], "stroke-width": 18, "stroke-linecap": "round", fill: "none" }, route);
    const len = seg.getTotalLength();
    seg.style.strokeDasharray = len;
    const ring = svg("circle", { cx: xs[i], cy: y, r: 26, fill: "#fff", stroke: "#1d1f24", "stroke-width": 8 }, route);
    const name = svg("text", { x: xs[i], y: y - 56, "text-anchor": "middle", "font-size": 40, "font-weight": 800, fill: LINES[i % LINES.length] }, route);
    name.textContent = stop.skill;
    const gain = svg("text", { x: xs[i], y: y + 80, "text-anchor": "middle", "font-size": 28, fill: "#1d1f24" }, route);
    gain.textContent = `+${stop.new_strong} at Strong Match`;
    return { seg, len, ring, name, gain, stop };
  });

  $("p0n").textContent = PROOF_DATA.backend_tests_passed;
  $("p1n").textContent = PROOF_DATA.frontend_tests_passed;
  $("p2n").textContent = PROOF_DATA.e2e_tests;
  $("srcline").textContent = `${SRC.demo_jobs ? "Demo job listings scored against a real CV" : "Real saved jobs"} · captured ${day} · commit ${PROOF_DATA.commit}`;
}

function seek(t) {
  SCENE_LIST.forEach((s) => { $(s.id).style.opacity = win(t, s.a, s.b); });
  $("maplayer").style.opacity = win(t, SCENE_LIST[1].a, SCENE_LIST[2].b);
  $("railfill").style.width = (t / TOTAL) * 100 + "%";
  SCENE_LIST.forEach((s, i) => { $("ch" + i).style.color = t >= s.a && t < s.b - 0.4 ? "#1d1f24" : "#9a9ea6"; });
  const cue = CUE_LIST.find(([a, b]) => t >= a - 0.2 && t < b + 0.2);
  if (cue) {
    $("cap").textContent = cue[2];
    $("cap").style.opacity = Math.min(prog(t, cue[0] - 0.2, cue[0] + 0.1), 1 - prog(t, cue[1] - 0.1, cue[1] + 0.2));
  } else $("cap").style.opacity = 0;

  show($("q1"), prog(t, 0.6, 1.4), 24);
  show($("q2"), prog(t, 4.6, 5.4), 18);

  // Stations appear, the line draws, then the stations it serves re-score.
  const k = eo(prog(t, T.count[0], T.count[1]));
  let crossed = 0;
  STATIONS.forEach((s) => {
    s.c.style.opacity = prog(t, s.at, s.at + 0.4);
    if (!s.move) return;
    const value = Math.round(lerp(s.move.before, s.move.after, k));
    s.label.textContent = value;
    s.label.style.opacity = prog(t, T.draw[1] - 0.5, T.draw[1] + 0.3);
    const lit = s.move.before < 70 && value >= 70;
    if (lit) crossed++;
    s.c.setAttribute("fill", lit ? COLOUR[bandOf(value)] : "#fff");
  });
  window.CROSSED = crossed;
  if (LINE) LINE.style.strokeDashoffset = LINE_LEN * (1 - eo(prog(t, T.draw[0], T.draw[1])));
  show($("pill"), prog(t, T.draw[0], T.draw[0] + 0.6), 12);
  show($("quote"), prog(t, T.draw[0] + 1.2, T.draw[0] + 2.0), 12);
  show($("moves"), prog(t, T.count[0] - 0.6, T.count[0]), 12);
  $("counter").textContent = `+${crossed} into Strong Match or higher`;
  show($("counter"), prog(t, T.count[0], T.count[0] + 0.4), 8);

  // The route: each segment draws, then its stop and its gain appear.
  const span = T.route[1] - T.route[0];
  let cum = STRONG_NOW;
  STOPS.forEach((s, i) => {
    const a = T.route[0] + (i / STOPS.length) * span, b = T.route[0] + ((i + 1) / STOPS.length) * span;
    s.seg.style.strokeDashoffset = s.len * (1 - prog(t, a, b));
    const arrive = prog(t, b - 0.3, b + 0.3);
    s.ring.style.opacity = arrive;
    s.name.style.opacity = arrive;
    s.gain.style.opacity = prog(t, b, b + 0.5);
    if (t >= b) cum = s.stop.cumulative_strong;
  });
  $("cum").textContent = `${cum} jobs at Strong Match or better`;

  show($("h1"), prog(t, 60.6, 61.4), 20);
  show($("h2"), prog(t, 62.6, 63.4), 16);
  show($("f1"), prog(t, 65.6, 66.2), 10);
  show($("f2"), prog(t, 67.4, 68.0), 10);
  show($("f3"), prog(t, 69.2, 69.8), 10);
  $("shot").style.transform = `scale(${lerp(1, 1.06, prog(t, 72.4, 80.4))})`;
  ["p0", "p1", "p2"].forEach((id, i) => show($(id), prog(t, 80.6 + i * 1.6, 81.3 + i * 1.6), 14));
  show($("end"), prog(t, 86.6, 87.6), 20);
}

window.seek = seek;
Promise.all([document.fonts.ready, ...[...document.images].map((im) => (im.complete ? 1 : new Promise((r) => { im.onload = r; im.onerror = r; })))])
  .then(() => { layout(); seek(0); window.READY = true; });
</script>
</body>
</html>
```

- [ ] **Step 2: Self-check the data bindings**

Run (foreground):
```
cd /e/career-intel-platform/video && /c/Python314/python.exe -c "
from pathlib import Path; from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width':1920,'height':1080})
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(Path('skill-planner.html').resolve().as_uri()); pg.wait_for_function('window.READY === true', timeout=60000)
    pg.evaluate('window.seek(45)')
    print(pg.evaluate('[window.DURATION, window.CROSSED, window.SKILL_GAPS.skills[0].jobs_to_strong]'), errs); b.close()
"
```
Expected: `[92, X, X]`, where the second and third values are equal, followed by `[]` (no page errors).

If the counts differ, a band-move station was not placed. Check that every `TOP.band_moves[i].from` band has at least as many stations as it has moves; `current_bands` guarantees this for a consistent capture.

- [ ] **Step 3: Render eight stills and review them**

Run each of these as a foreground call:
```
mkdir -p /e/career-intel-platform/video/data/stills
cd /e/career-intel-platform/video && for t in 2.5 18 27 40 57 69 76 89; do /c/Python314/python.exe render.py skill-planner.html data/stills/sp.mp4 --still $t; done
```
Expected: eight PNG paths printed, `data/stills/sp.002.5s.png` through `sp.089.0s.png`.

Open each one with the Read tool and check:
- no text overlaps or is clipped, and captions sit clear of the map and the route;
- the counter at 40 s reads `+{jobs_to_strong}` of the top skill;
- the route at 57 s ends at `path[-1].cumulative_strong`;
- the proof at 89 s matches `proof.json`;
- the "Layout illustrative" and "Illustrative" tags are visible on scenes 2–5;
- the demo label is present if `SOURCE.demo_jobs`;
- the screenshot fills its frame.

Fix the layout and render again until all eight pass. If many stations make labels collide, show labels only for the six largest gains (the side panel already lists them).

- [ ] **Step 4: Commit**

```bash
cd /e/career-intel-platform && git add video/skill-planner.html && git -c user.name="Noorulhuda Shaik" -c user.email=noorulshaffi@gmail.com commit -q -F - <<'EOF'
feat(video): Transit Map timeline for the Skill Planner video

Seekable 92 s page: saved jobs as stations by band, the top skill's line
drawn at 45/90 degrees with stations re-scoring and lighting up at 70,
the three-stop route, the honesty scene, the real app screenshot and the
proof card. Every number is read from the captured data file.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UWCQJkzrqBGpoUS7H8MYvj
EOF
```

---

### Task 12: Video render, voice and mux

**Files:**
- Create (git-ignored, because `*.mp4` and `video/data/` are ignored): `video/data/skill-planner-silent.mp4` and `video/SkillPlanner-Motion.mp4`

**Interfaces:**
- Consumes (Task 11): `video/skill-planner.html`, which passed its eight-still review. Consumes (Task 10): `video/data/skill-planner-narration.wav` (92 s, 0 overflowing lines) and `video/data/cues.json`. Uses the unchanged `video/render.py` and `ffmpeg` on PATH.
- Produces: `video/SkillPlanner-Motion.mp4`, which is 1920×1080, about 92 s, H.264 video plus AAC stereo voice.

- [ ] **Step 1: Render the silent video**

Run (foreground, timeout 600000; 2,760 frames at about 18–20 fps take about 2.5 minutes):
`cd /e/career-intel-platform/video && /c/Python314/python.exe render.py skill-planner.html data/skill-planner-silent.mp4`
Expected: progress lines every 150 frames, then `wrote data/skill-planner-silent.mp4 (2760 frames) in ...s`.

- [ ] **Step 2: Mux the voice track**

Run (foreground):
`cd /e/career-intel-platform/video && ffmpeg -y -loglevel error -i data/skill-planner-silent.mp4 -i data/skill-planner-narration.wav -map 0:v -map 1:a -c:v copy -af "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000" -ac 2 -c:a aac -b:a 160k -shortest SkillPlanner-Motion.mp4`
Expected: no output, and `video/SkillPlanner-Motion.mp4` exists.

- [ ] **Step 3: Verify format and sync**

Run (foreground):
```
cd /e/career-intel-platform/video && ffprobe -v error -show_entries stream=codec_type,codec_name,width,height -show_entries format=duration -of compact SkillPlanner-Motion.mp4
cd /e/career-intel-platform/video && ffmpeg -i SkillPlanner-Motion.mp4 -af silencedetect=noise=-35dB:d=0.4 -f null - 2>&1 | grep -o "silence_end: [0-9.]*"
```
Expected:
- the first command prints a `codec_type=video|codec_name=h264|width=1920|height=1080` stream, a `codec_type=audio|codec_name=aac` stream, and a duration of about 92 s;
- each `silence_end` (speech starting) is within 0.3 s of a cue start in `video/data/cues.json`, and there are 15 of them, give or take merged pauses.

- [ ] **Step 4: Spot-check the final file**

Run (foreground): `cd /e/career-intel-platform/video && for t in 20 40 57 76 89; do ffmpeg -y -loglevel error -ss $t -i SkillPlanner-Motion.mp4 -frames:v 1 data/stills/final-$t.png; done`
Open the five PNGs with the Read tool. They must match the reviewed stills, with captions present and numbers matching `skill_gaps.json` and `proof.json`.

- [ ] **Step 5: Hand-off (no commit; the outputs are git-ignored)**

Run `cd /e/career-intel-platform && git status --short`. Expected: empty. Report the MP4 path, its duration, and the source line (`SOURCE.source` and `captured_at`) to the user, so they know whether it shows their own jobs or demo listings.

---

### Task 13: Final verification and `--no-ff` merge

**Files:**
- None created. This task merges `feat/skill-gap-planner` into `master`.

**Interfaces:**
- Consumes: every earlier task's commits on `feat/skill-gap-planner`.
- Produces: one `--no-ff` merge commit on `master`. Nothing is pushed.

- [ ] **Step 1: Confirm the branch is complete and clean**

Run: `cd /e/career-intel-platform && git status --short && git log --oneline master..feat/skill-gap-planner`
Expected: an empty status and the 11 feature commits from Tasks 1–11, plus one merge commit for each parallel worktree branch merged in. Task 12 commits nothing.

- [ ] **Step 2: Run the full gate, one step per foreground call (the same sequence as `scripts\check.ps1 -E2E`)**

```
cd /e/career-intel-platform/backend && ./venv/Scripts/python -m pytest -q -p no:cacheprovider
cd /e/career-intel-platform/frontend && npx tsc --noEmit
cd /e/career-intel-platform/frontend && npx eslint --max-warnings=0 src
cd /e/career-intel-platform/frontend && npx vitest run
cd /e/career-intel-platform/frontend && npx playwright test
```
Expected:
- pytest reports `1060 passed` with no warnings summary;
- tsc and eslint print nothing;
- vitest reports `153 passed`;
- Playwright passes every spec, including `skill-planner.spec.ts`, with 0 failed.

Each call gets a timeout of 600000. If any step fails, stop and fix it on the branch first, with a new commit and the same recipe.

- [ ] **Step 3: Merge with `--no-ff`**

```bash
cd /e/career-intel-platform && git checkout master && git merge --no-ff --no-commit feat/skill-gap-planner && git -c user.name="Noorulhuda Shaik" -c user.email=noorulshaffi@gmail.com commit -q -F - <<'EOF'
Merge feat/skill-gap-planner: skill-gap planner + Transit Map video

GET /api/skill-gaps ranks the skills a user's saved, applied and pasted
jobs ask for by how many jobs each would lift to Strong Match, with
per-job band moves and a greedy three-skill path, on the deterministic
matcher (resume index keeps 100 jobs x 15 skills + path under 2 s). New
Skill Planner page, E2E journey, v0.2.0, and the 92 s voiced Transit Map
video built only from a captured real response.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01UWCQJkzrqBGpoUS7H8MYvj
EOF
```
Expected: no conflicts, because master has not moved since the plan commit. If it has moved and there are conflicts, stop and ask.

- [ ] **Step 4: Verify, and do not push**

Run: `cd /e/career-intel-platform && git log --oneline --graph -5 && git status --short`
Expected: the merge commit on top with two parents, and an empty status. Do **not** run `git push`; the repo has no remote. Leave the `feat/skill-gap-planner` branch in place.
