# Master Resume Mode + Version Review & Edit — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tailoring picks the job-relevant content from a (possibly huge) master resume and fits it to two pages; the user can then preview the real PDF in the app and edit / delete / reorder / add-back content before downloading.

**Architecture:** A deterministic selector (`app/core/selection.py`) trims the source profile before any LLM call and a page-fit loop trims the tailored profile after it; both record what they left out in `tailoring_report.selection`. Version edits go through a new `PUT /api/resume-versions/{id}` that re-renders the PDF and rescores; `app/core/version_edits.py` computes the "left out" view and soft warnings. A new Next.js page `/resume-versions/[id]` shows a form editor next to an inline PDF iframe.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, fpdf2, pytest (backend `backend/venv`); Next.js 16.3 App Router, React, TypeScript, Tailwind, shadcn-style `components/ui`, vitest + jsdom, Playwright.

**Spec:** `docs/superpowers/specs/2026-09-30-master-resume-mode-design.md` — read it before starting any task.

## Global Constraints

- Selection never adds content; it only removes source content. The evidence referee in `tailoring.py` is not modified.
- Tailored PDFs: font ladder 11.5 → 11.0 → 10.5pt, never 10.0, never more than 2 pages unless nothing droppable remains (`fit_failed`).
- User edits: rendered as-is (ladder down to 10.0pt), never auto-trimmed.
- Warnings never block a save and are never persisted.
- The stored `tailoring_report.selection.omitted` list is never mutated after tailoring.
- Budgets (module constants in `selection.py`): `MAX_PROJECTS = 4`, `MIN_PROJECTS = 2`, `RELEVANT_JOB_MAX_BULLETS = 6`, `IRRELEVANT_JOB_MAX_BULLETS = 2`, `RELEVANT_JOB_MIN_SCORE = 1.0`, `MAX_SKILLS = 25`, `MAX_MATCHING_CERTS = 3`, `FALLBACK_CERTS = 2`, `MAX_ACHIEVEMENTS = 3`, `MAX_FIT_RENDERS = 40`.
- Next.js proxy routes follow the existing pattern (`params: Promise<{ id: string }>`, `proxyToBackend`, `csrf: true` on writes). The PDF proxy copies only `Content-Type` and `Content-Disposition` — never add `X-Frame-Options` forwarding (it would break the preview iframe).
- Before writing the Next.js page (Task 11), read `frontend/node_modules/next/dist/docs/` for App Router dynamic routes / `notFound` in this version (per `frontend/AGENTS.md`).
- Frontend UI tasks (9–11): invoke the `frontend-design`, `ui-ux-pro-max`, `web-design-guidelines` skills before writing components (standing user preference); match existing shadcn/Tailwind look.
- No browser `alert/confirm/prompt` dialogs anywhere — inline confirmation only (E2E and browser-automation safety).
- Commit messages end with:
  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01T9i47mdNVPoqCvUryQyVCA
  ```

## Commands

- Backend tests: from `backend/`: `venv/Scripts/python -m pytest -q` (single file: `venv/Scripts/python -m pytest tests/test_x.py -q`).
- Migrations: from `backend/`: `venv/Scripts/python -m alembic upgrade head`.
- Frontend: from `frontend/`: `npx vitest run`, `npx tsc --noEmit`, `npx eslint src`, `npx playwright test` (Playwright starts its own backend on :8123 and frontend on :3123; backend venv `Scripts` must be on PATH — prefix with `PATH="$(cd ../backend && pwd)/venv/Scripts:$PATH"` in Git Bash).

## File Map

| File | Status | Responsibility |
|---|---|---|
| `backend/app/core/selection.py` | Create | Keyword weights, scoring, `select()`, `fit_to_two_pages()` |
| `backend/app/pdf/original_style.py` | Modify | `render_with_pages()` with `min_body_size` |
| `backend/app/core/tailoring.py` | Modify | Run `select()` first; attach `report["selection"]` |
| `backend/app/api/job_descriptions.py` | Modify | Page-fit loop in `_tailor_for_job_description`; store `page_count` |
| `backend/migrations/versions/0016_resume_version_edits.py` | Create | `generated_profile`, `edited_at`, `page_count` |
| `backend/app/models/resume_version.py` | Modify | New columns |
| `backend/app/schemas/resume.py` | Modify | `TailoredProfile`, `TailoredProfileUpdate` |
| `backend/app/core/version_edits.py` | Create | `recompute_omitted()`, `unbacked_terms()` |
| `backend/app/core/version_serializers.py` | Modify | New fields; computed omitted view |
| `backend/app/core/content_disposition.py` | Modify | `content_disposition_inline()` |
| `backend/app/api/resume_versions.py` | Modify | `PUT`, `POST reset`, `?inline=1`, warnings on GET |
| `backend/tests/test_selection.py` | Create | Selection + fit tests |
| `backend/tests/test_version_edits.py` | Create | Omitted view + warnings tests |
| `backend/tests/test_resume_version_edit_routes.py` | Create | Route tests |
| `backend/tests/test_pdf_original_style.py` | Modify | `render_with_pages` tests |
| `backend/tests/test_tailoring.py` | Modify | Selection wiring tests |
| `frontend/src/lib/types.ts` | Modify | Selection / warning / version types |
| `frontend/src/app/api/resume-versions/[id]/route.ts` | Modify | `PUT` |
| `frontend/src/app/api/resume-versions/[id]/reset/route.ts` | Create | `POST` |
| `frontend/src/app/api/resume-versions/[id]/pdf/route.ts` | Modify | Forward `inline` |
| `frontend/src/lib/versionProfile.ts` | Create | Pure profile helpers |
| `frontend/src/components/resume-versions/*.tsx` | Create | Review page components |
| `frontend/src/app/(app)/resume-versions/[id]/page.tsx` | Create | Review page |
| `frontend/src/components/job-descriptions/TailoredVersionsPanel.tsx` | Modify | "Review & edit" links |
| `frontend/e2e/resume-review.spec.ts` | Create | End-to-end flow |

---

## Part 1 — Selection engine

### Task 1: Scoring and `select()`

**Files:**
- Create: `backend/app/core/selection.py`
- Test: `backend/tests/test_selection.py`

**Interfaces:**
- Consumes: `app.core.keywords.job_keywords`, `keyword_present`, `_segment_stems`; `app.core.resume_text.entry_context`, `entry_evidence`, `experience_bullets`, `project_parts`, `join_bullets`, `join_project`.
- Produces:
  - `weighted_keywords(jd_analysis: dict) -> dict[str, float]`
  - `match_text(text: str, weights: dict[str, float]) -> tuple[float, int]` — (score, number of keywords matched)
  - `select(profile: dict, jd_analysis: dict) -> tuple[dict, dict]` — (selected profile, selection dict `{"kept": [...], "omitted": [...], "fit_failed": False}`)
  - `omitted_item(kind: str, *, title: str, content: str, score: float, reason: str, detail: str, **extra) -> dict` — returns `{"id", "kind", "title", "content", "score", "reason", "detail", **extra}`
  - Constants listed in Global Constraints.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_selection.py`:

```python
from app.core.resume_text import experience_bullets, split_bullets, split_project
from app.core.selection import (
    MAX_PROJECTS,
    MAX_SKILLS,
    match_text,
    select,
    weighted_keywords,
)

JD = {
    "required_skills": ["Python", "PyTorch"],
    "preferred_skills": ["Docker"],
    "technologies": ["Python", "PyTorch", "Docker", "AWS"],
    "ats_keywords": ["NLP"],
    "keywords": [],
}


def _project(title: str, *bullets: str) -> str:
    return "\n".join([title, *bullets])


def _master() -> dict:
    return {
        "personal_information": {"name": "Jane"},
        "summary": "Engineer.",
        "education": [{"degree": "BSc", "institution": "Uni"}],
        "experience": [
            {"title": "ML Engineer", "company": "Acme", "description": "\n".join([
                "Trained PyTorch models for NLP.",
                "Deployed Python services with Docker.",
                "Wrote documentation.",
                "Ran standups.",
                "Built AWS pipelines in Python.",
                "Organised offsites.",
                "Mentored interns.",
                "Planned sprints.",
            ])},
            {"title": "Barista", "company": "Cafe", "description": "\n".join([
                "Served coffee.", "Handled cash.", "Cleaned machines.", "Trained staff.",
            ])},
        ],
        "projects": [
            _project("Churn model", "Built a churn model in Excel."),
            _project("NLP chatbot", "Built an NLP chatbot in PyTorch."),
            _project("Recipe site", "Made a recipe website."),
            _project("Docker lab", "Containerised apps with Docker."),
            _project("AWS pipeline", "Built AWS data pipeline in Python."),
            _project("Python CLI", "Wrote a Python CLI."),
        ],
        "skills": {
            "programming": ["Python", "Java", "Rust"],
            "ai_ml": ["PyTorch", "NLP"],
            "cloud": ["AWS", "Azure"],
            "data": [], "databases": ["MySQL"], "tools": ["Docker", "Excel"],
        },
        "certifications": ["AWS Certified Developer", "First Aid", "Food Hygiene", "PyTorch Cert", "Python Cert"],
        "languages": ["English", "Urdu"],
        "achievements": ["Won NLP hackathon", "Employee of the month", "Chess champion", "Python meetup speaker"],
        "soft_skills": [],
        "skill_evidence": {"p4": {"skills": ["Python"], "notes": []}},
    }


def test_required_skills_weigh_double():
    weights = weighted_keywords(JD)
    assert weights["Python"] == 2.0
    assert weights["Docker"] == 1.0


def test_match_text_counts_weighted_keywords():
    score, matched = match_text("Trained PyTorch models in Python", weighted_keywords(JD))
    assert score == 4.0
    assert matched == 2


def test_projects_top_four_by_score_zero_scores_dropped():
    selected, selection = select(_master(), JD)
    titles = [split_project(p)[0] for p in selected["projects"]]
    assert len(titles) == MAX_PROJECTS
    assert "Churn model" not in titles and "Recipe site" not in titles
    # kept projects stay in source order
    assert titles == ["NLP chatbot", "Docker lab", "AWS pipeline", "Python CLI"]
    omitted = {o["title"]: o for o in selection["omitted"] if o["kind"] == "project"}
    assert omitted["Churn model"]["reason"] == "low_match"
    assert omitted["Churn model"]["content"] == _project("Churn model", "Built a churn model in Excel.")
    assert omitted["Churn model"]["detail"].startswith("matches 0 of ")


def test_project_minimum_kept_even_with_zero_scores():
    profile = {**_master(), "projects": [_project("A", "Made art."), _project("B", "Made music."), _project("C", "Made films.")]}
    selected, _ = select(profile, JD)
    assert [split_project(p)[0] for p in selected["projects"]] == ["A", "B"]


def test_every_job_kept_irrelevant_job_shrinks_to_two_bullets():
    selected, selection = select(_master(), JD)
    assert [e["title"] for e in selected["experience"]] == ["ML Engineer", "Barista"]
    assert len(split_bullets(selected["experience"][1]["description"])) == 2
    ml_bullets = split_bullets(selected["experience"][0]["description"])
    assert len(ml_bullets) == 6
    # source order preserved among survivors, best bullets survive
    assert ml_bullets[0] == "Trained PyTorch models for NLP."
    assert "Built AWS pipelines in Python." in ml_bullets
    kinds = [o["kind"] for o in selection["omitted"]]
    assert kinds.count("experience_bullet") == 2 + 2
    barista = [o for o in selection["omitted"] if o["kind"] == "experience_bullet" and o["parent"]["title"] == "Barista – Cafe"]
    assert barista and all(o["reason"] == "budget" for o in barista)


def test_skills_prioritise_job_matches_and_cap():
    profile = _master()
    profile["skills"]["tools"] = [f"Tool{i}" for i in range(40)] + ["Docker"]
    selected, selection = select(profile, JD)
    flat = [s for values in selected["skills"].values() for s in values]
    assert len(flat) == MAX_SKILLS
    for must in ("Python", "PyTorch", "NLP", "AWS", "Docker"):
        assert must in flat
    assert any(o["kind"] == "skill" and o["category"] == "tools" for o in selection["omitted"])


def test_certifications_matching_capped_at_three():
    selected, _ = select(_master(), JD)
    assert selected["certifications"] == ["AWS Certified Developer", "PyTorch Cert", "Python Cert"]


def test_certifications_fallback_first_two_when_none_match():
    profile = {**_master(), "certifications": ["First Aid", "Food Hygiene", "Forklift"]}
    selected, _ = select(profile, JD)
    assert selected["certifications"] == ["First Aid", "Food Hygiene"]


def test_achievements_top_three_in_source_order():
    selected, _ = select(_master(), JD)
    assert selected["achievements"] == ["Won NLP hackathon", "Employee of the month", "Python meetup speaker"]


def test_languages_education_summary_untouched():
    source = _master()
    selected, _ = select(source, JD)
    assert selected["languages"] == source["languages"]
    assert selected["education"] == source["education"]
    assert selected["summary"] == source["summary"]


def test_skill_evidence_is_reindexed_to_selected_projects():
    selected, _ = select(_master(), JD)
    titles = [split_project(p)[0] for p in selected["projects"]]
    new_index = titles.index("AWS pipeline")
    assert selected["skill_evidence"] == {f"p{new_index}": {"skills": ["Python"], "notes": []}}


def test_evidence_notes_are_folded_into_bullets():
    profile = _master()
    profile["skill_evidence"] = {"e0": {"skills": ["Docker"], "notes": ["Tracked PyTorch experiments in MLflow."]}}
    selected, _ = select(profile, JD)
    assert "Tracked PyTorch experiments in MLflow." in experience_bullets(selected, 0)
    assert selected["skill_evidence"]["e0"] == {"skills": ["Docker"], "notes": []}


def test_small_resume_is_unchanged():
    small = {
        "personal_information": {"name": "Jo"}, "summary": "Dev.", "education": [],
        "experience": [{"title": "Dev", "company": "X", "description": "Wrote Python.\nUsed Docker."}],
        "projects": [_project("A", "Python app."), _project("B", "Docker app.")],
        "skills": {"programming": ["Python"], "tools": ["Docker"]},
        "certifications": ["AWS Certified Developer"], "languages": [], "achievements": ["Won award"],
    }
    selected, selection = select(small, JD)
    assert selected["experience"] == small["experience"]
    assert selected["projects"] == small["projects"]
    assert selected["certifications"] == small["certifications"]
    assert selected["achievements"] == small["achievements"]
    assert selection["omitted"] == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `venv/Scripts/python -m pytest tests/test_selection.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.selection'`

- [ ] **Step 3: Implement `selection.py` (select part)**

Create `backend/app/core/selection.py`:

```python
"""Master-resume selection: which parts of the candidate's resume go into a
tailored version for one job.

Deterministic — no model call. Every item is scored by the job keywords it
contains (required skills count double); budgets then keep the best items.
Selection only ever removes source content, never adds or rewrites any, so
the evidence referee's guarantees are unaffected. Everything left out is
recorded (with its full text) so the review page can add it back.
"""

from __future__ import annotations

import uuid

from app.core.keywords import _segment_stems, job_keywords, keyword_present
from app.core.resume_text import (
    entry_context,
    entry_evidence,
    experience_bullets,
    join_bullets,
    join_project,
    project_parts,
)

MAX_PROJECTS = 4
MIN_PROJECTS = 2
RELEVANT_JOB_MAX_BULLETS = 6
IRRELEVANT_JOB_MAX_BULLETS = 2
RELEVANT_JOB_MIN_SCORE = 1.0
MAX_SKILLS = 25
MAX_MATCHING_CERTS = 3
FALLBACK_CERTS = 2
MAX_ACHIEVEMENTS = 3
MAX_FIT_RENDERS = 40

_RECENCY_BONUS = {0: 1.0, 1: 0.5}


def weighted_keywords(jd_analysis: dict) -> dict[str, float]:
    """Job keyword -> weight. Required skills count double; a keyword in
    several lists keeps its highest weight."""
    weights: dict[str, float] = {}

    def add(terms: list[str], weight: float) -> None:
        for term in terms:
            weights[term] = max(weights.get(term, 0.0), weight)

    add(job_keywords(jd_analysis), 1.0)
    for key in ("preferred_skills", "technologies", "ats_keywords"):
        add(job_keywords({key: jd_analysis.get(key) or []}), 1.0)
    add(job_keywords({"required_skills": jd_analysis.get("required_skills") or []}), 2.0)
    return weights


def match_text(text: str, weights: dict[str, float]) -> tuple[float, int]:
    """(weighted score, number of keywords matched) for one piece of text."""
    stems = _segment_stems(text or "")
    if not stems:
        return 0.0, 0
    matched = [w for keyword, w in weights.items() if keyword_present(keyword, stems)]
    return float(sum(matched)), len(matched)


def omitted_item(kind: str, *, title: str, content: str, score: float, reason: str, detail: str, **extra) -> dict:
    return {
        "id": f"{kind}-{uuid.uuid4().hex[:8]}",
        "kind": kind,
        "title": title,
        "content": content,
        "score": score,
        "reason": reason,
        "detail": detail,
        **extra,
    }


def _top_indices(scores: list[float], cap: int) -> list[int]:
    """Indices of the `cap` best scores (ties: earlier first), returned in
    source order."""
    ranked = sorted(range(len(scores)), key=lambda i: (-scores[i], i))[:cap]
    return sorted(ranked)


def _heading(entry: dict) -> str:
    # Same "Title – Company" form the frontend builds, so an omitted
    # bullet's parent.title finds its job again on Add back.
    return " – ".join(x for x in (entry.get("title"), entry.get("company")) if x)


def _select_experience(profile: dict, weights: dict[str, float], kept: list, omitted: list, evidence: dict) -> list[dict]:
    experience: list[dict] = []
    for i, src in enumerate(profile.get("experience") or []):
        bullets = experience_bullets(profile, i)
        skills_used, _ = entry_evidence(profile, f"e{i}")
        heading = _heading(src)
        score, _ = match_text(entry_context(heading, bullets, skills_used), weights)
        score += _RECENCY_BONUS.get(i, 0.0)
        relevant = score >= RELEVANT_JOB_MIN_SCORE
        cap = RELEVANT_JOB_MAX_BULLETS if relevant else IRRELEVANT_JOB_MAX_BULLETS
        bullet_scores = [match_text(b, weights)[0] for b in bullets]
        keep = _top_indices(bullet_scores, cap)
        entry = dict(src)
        entry["description"] = join_bullets([bullets[j] for j in keep])
        experience.append(entry)
        if skills_used:
            evidence[f"e{len(experience) - 1}"] = {"skills": skills_used, "notes": []}
        kept.append({"kind": "experience", "source_index": i, "title": heading, "score": score})
        role = "relevant role" if relevant else "less relevant role"
        for j, bullet in enumerate(bullets):
            if j not in keep:
                omitted.append(omitted_item(
                    "experience_bullet", title=bullet[:80], content=bullet, score=bullet_scores[j],
                    reason="budget", detail=f"{role} keeps its top {cap} bullets",
                    parent={"kind": "experience", "title": heading}, source_index=i,
                ))
    return experience


def _select_projects(profile: dict, weights: dict[str, float], total: int, kept: list, omitted: list, evidence: dict) -> list[str]:
    scored = []
    for i in range(len(profile.get("projects") or [])):
        title, bullets = project_parts(profile, i)
        skills_used, _ = entry_evidence(profile, f"p{i}")
        score, matched = match_text(entry_context(title, bullets, skills_used), weights)
        scored.append({"i": i, "title": title, "bullets": bullets, "skills": skills_used, "score": score, "matched": matched})
    ranked = sorted(scored, key=lambda p: (-p["score"], p["i"]))
    chosen = [p for p in ranked if p["score"] > 0][:MAX_PROJECTS]
    for p in ranked:
        if len(chosen) >= MIN_PROJECTS:
            break
        if p not in chosen:
            chosen.append(p)
    chosen_ids = {p["i"] for p in chosen}

    projects: list[str] = []
    for p in scored:
        text = join_project(p["title"], p["bullets"])
        if p["i"] in chosen_ids:
            projects.append(text)
            if p["skills"]:
                evidence[f"p{len(projects) - 1}"] = {"skills": p["skills"], "notes": []}
            kept.append({"kind": "project", "source_index": p["i"], "title": p["title"], "score": p["score"]})
        else:
            omitted.append(omitted_item(
                "project", title=p["title"], content=text, score=p["score"],
                reason="low_match" if p["score"] == 0 else "budget",
                detail=f"matches {p['matched']} of {total} job keywords", source_index=p["i"],
            ))
    return projects


def _select_skills(profile: dict, selected_text: str, weights: dict[str, float], omitted: list) -> dict:
    source = profile.get("skills") or {}
    flat = [(cat, s) for cat, values in source.items() for s in values or [] if isinstance(s, str) and s.strip()]
    kept_stems = _segment_stems(selected_text)

    def tier(skill: str) -> int:
        if match_text(skill, weights)[0] > 0:
            return 0
        if keyword_present(skill, kept_stems):
            return 1
        return 2

    ranked = sorted(range(len(flat)), key=lambda k: (tier(flat[k][1]), k))[:MAX_SKILLS]
    keep = set(ranked)
    out: dict[str, list[str]] = {cat: [] for cat in source}
    for k, (cat, skill) in enumerate(flat):
        if k in keep:
            out[cat].append(skill)
        else:
            omitted.append(omitted_item(
                "skill", title=skill, content=skill, score=0.0, reason="budget",
                detail="not asked for by this job", category=cat,
            ))
    return out


def _select_list(items: list[str], weights: dict[str, float], kind: str, omitted: list) -> list[str]:
    scores = [match_text(item, weights)[0] for item in items]
    if kind == "certification":
        matching = [i for i, s in enumerate(scores) if s > 0][:MAX_MATCHING_CERTS]
        keep = matching or list(range(min(FALLBACK_CERTS, len(items))))
    else:
        keep = _top_indices(scores, MAX_ACHIEVEMENTS)
    for i, item in enumerate(items):
        if i not in keep:
            omitted.append(omitted_item(
                kind, title=item, content=item, score=scores[i],
                reason="low_match" if scores[i] == 0 else "budget", detail="less relevant to this job",
            ))
    return [items[i] for i in sorted(keep)]


def select(profile: dict, jd_analysis: dict) -> tuple[dict, dict]:
    """(selected profile, selection record). The selected profile has the
    same shape as the source; skill_evidence is re-keyed to the selected
    entries and its notes are already folded into the bullets."""
    weights = weighted_keywords(jd_analysis)
    kept: list[dict] = []
    omitted: list[dict] = []
    evidence: dict[str, dict] = {}

    experience = _select_experience(profile, weights, kept, omitted, evidence)
    projects = _select_projects(profile, weights, len(weights), kept, omitted, evidence)
    selected_text = "\n".join(
        [e.get("description") or "" for e in experience]
        + projects
        + [s for ev in evidence.values() for s in ev["skills"]]
    )
    skills = _select_skills(profile, selected_text, weights, omitted)
    certifications = _select_list([c for c in profile.get("certifications") or [] if isinstance(c, str)], weights, "certification", omitted)
    achievements = _select_list([a for a in profile.get("achievements") or [] if isinstance(a, str)], weights, "achievement", omitted)

    selected = {
        **profile,
        "experience": experience,
        "projects": projects,
        "skills": skills,
        "certifications": certifications,
        "achievements": achievements,
        "skill_evidence": evidence,
    }
    return selected, {"kept": kept, "omitted": omitted, "fit_failed": False}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `venv/Scripts/python -m pytest tests/test_selection.py -q`
Expected: all PASS. If `test_match_text_counts_weighted_keywords` or a budget test fails because `job_keywords` reduced a term differently than assumed, print `weighted_keywords(JD)` and fix the **test's JD fixture**, not the weights logic.

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/selection.py backend/tests/test_selection.py
git commit -m "feat: deterministic master-resume selection by job-keyword relevance"
```

---

### Task 2: `render_with_pages` and the page-fit loop

**Files:**
- Modify: `backend/app/pdf/original_style.py:115-126`
- Modify: `backend/app/core/selection.py` (append)
- Test: `backend/tests/test_pdf_original_style.py` (append), `backend/tests/test_selection.py` (append)

**Interfaces:**
- Consumes: Task 1's `weighted_keywords`, `match_text`, `omitted_item`, constants.
- Produces:
  - `OriginalStyleTemplate.render_with_pages(profile: dict, *, highlight_terms: list[str] | None = None, min_body_size: float = 10.0) -> tuple[bytes, int]`
  - `FitResult` dataclass: `profile: dict, pdf: bytes, pages: int, dropped: list[dict], fit_failed: bool`
  - `fit_to_two_pages(profile: dict, jd_analysis: dict, render: Callable[[dict], tuple[bytes, int]]) -> FitResult`

- [ ] **Step 1: Write the failing renderer test**

Append to `backend/tests/test_pdf_original_style.py`:

```python
def test_render_with_pages_reports_page_count_and_matches_render():
    template = OriginalStyleTemplate()
    pdf, pages = template.render_with_pages(PROFILE)
    assert pages == 1
    assert len(PdfReader(BytesIO(pdf)).pages) == 1
    assert _text(pdf) == _text(template.render(PROFILE))


def test_render_with_pages_min_body_size_stops_ladder_early():
    long_profile = {**PROFILE, "experience": PROFILE["experience"] * 14}
    template = OriginalStyleTemplate()
    _, pages_full_ladder = template.render_with_pages(long_profile, min_body_size=10.0)
    _, pages_short_ladder = template.render_with_pages(long_profile, min_body_size=10.5)
    assert pages_short_ladder >= pages_full_ladder >= 2
```

- [ ] **Step 2: Run to verify failure**

Run: `venv/Scripts/python -m pytest tests/test_pdf_original_style.py -q`
Expected: FAIL — `AttributeError: 'OriginalStyleTemplate' object has no attribute 'render_with_pages'`

- [ ] **Step 3: Implement `render_with_pages`**

In `backend/app/pdf/original_style.py` replace the `render` method (lines 115–126) with:

```python
    _LADDER = ((11.5, 0.52), (11.0, 0.5), (11.0, 0.47), (10.5, 0.47), (10.0, 0.47))

    def render(self, profile: dict, **options) -> bytes:
        return self.render_with_pages(profile, highlight_terms=options.get("highlight_terms"))[0]

    def render_with_pages(
        self, profile: dict, *, highlight_terms: list[str] | None = None, min_body_size: float = 10.0
    ) -> tuple[bytes, int]:
        """(pdf bytes, page count). Largest comfortable setting that still
        fits two pages: a short resume is set a little larger and airier
        instead of leaving most of page two blank; a long one steps down, but
        never below `min_body_size`. Nothing is ever cut here — trimming to
        fit is `app.core.selection.fit_to_two_pages`' job."""
        terms = list(highlight_terms or [])
        pdf: FPDF | None = None
        for body_size, leading in self._LADDER:
            if body_size < min_body_size:
                break
            pdf = self._build(profile, terms, body_size, leading)
            if pdf.page <= 2:
                break
        assert pdf is not None
        return bytes(pdf.output()), pdf.page
```

- [ ] **Step 4: Run renderer tests**

Run: `venv/Scripts/python -m pytest tests/test_pdf_original_style.py -q`
Expected: all PASS (existing tests included).

- [ ] **Step 5: Write failing fit tests**

Append to `backend/tests/test_selection.py`:

```python
from app.core.resume_text import split_project as _split_project
from app.core.selection import MIN_PROJECTS, fit_to_two_pages


def _fake_render(max_units: int):
    """Pretend renderer: pages grow with the number of bullets + projects +
    skills, so the loop's drop order can be asserted exactly."""
    def render(profile: dict) -> tuple[bytes, int]:
        units = sum(len(split_bullets(e.get("description"))) for e in profile["experience"])
        units += sum(1 + len(_split_project(p)[1]) for p in profile["projects"])
        units += sum(len(v) for v in profile["skills"].values())
        return b"%PDF", 1 if units <= max_units else 3
    return render


def _tailored() -> dict:
    return {
        "experience": [
            {"title": "ML Engineer", "company": "Acme", "description": "Trained PyTorch models.\nUsed Python.\nWrote docs.\nRan standups."},
            {"title": "Barista", "company": "Cafe", "description": "Served coffee.\nHandled cash."},
        ],
        "projects": [
            _project("NLP chatbot", "Built NLP chatbot in PyTorch.", "Added Python API.", "Wrote a blog post."),
            _project("Docker lab", "Containerised apps with Docker.", "Wrote notes."),
            _project("Recipe site", "Made a recipe website."),
        ],
        "skills": {"programming": ["Python", "Java"], "tools": ["Docker", "Excel"]},
        "key_skills": [],
    }


def test_fit_returns_untouched_profile_when_it_already_fits():
    result = fit_to_two_pages(_tailored(), JD, _fake_render(100))
    assert result.dropped == []
    assert result.fit_failed is False
    assert result.pages == 1
    assert result.profile == _tailored()


def test_fit_drops_extra_project_bullets_first():
    # 19 units initially (6 job bullets + 9 project units + 4 skills); allow 18 -> exactly one drop
    result = fit_to_two_pages(_tailored(), JD, _fake_render(18))
    assert [d["kind"] for d in result.dropped] == ["project_bullet"]
    assert result.dropped[0]["content"] == "Wrote a blog post."
    assert result.dropped[0]["reason"] == "fit"
    assert result.dropped[0]["parent"] == {"kind": "project", "title": "NLP chatbot"}


def test_fit_then_drops_lowest_scoring_project_but_keeps_minimum():
    # 18 after the bullet drop; Recipe site (score 0, 2 units) goes next -> 16
    result = fit_to_two_pages(_tailored(), JD, _fake_render(17))
    kinds = [d["kind"] for d in result.dropped]
    assert kinds == ["project_bullet", "project"]
    assert result.dropped[1]["title"] == "Recipe site"
    assert len(result.profile["projects"]) == MIN_PROJECTS


def test_fit_marks_failure_when_nothing_left_to_drop():
    result = fit_to_two_pages(_tailored(), JD, _fake_render(0))
    assert result.fit_failed is True
    assert result.pages == 3
    assert len(result.profile["projects"]) == MIN_PROJECTS
    # jobs are never removed and keep at least one bullet
    assert all(split_bullets(e["description"]) for e in result.profile["experience"])
```

- [ ] **Step 6: Run to verify failure**

Run: `venv/Scripts/python -m pytest tests/test_selection.py -q`
Expected: FAIL — `ImportError: cannot import name 'fit_to_two_pages'`

- [ ] **Step 7: Implement the fit loop**

Append to `backend/app/core/selection.py` (add `import copy`, `from dataclasses import dataclass, field`, `from typing import Callable` at the top, and `split_bullets, split_project` to the `resume_text` import):

```python
@dataclass
class FitResult:
    profile: dict
    pdf: bytes
    pages: int
    dropped: list[dict] = field(default_factory=list)
    fit_failed: bool = False


_PROJECT_KEEP_BULLETS = 2
_IRRELEVANT_JOB_KEEP_BULLETS = 1
_RELEVANT_JOB_KEEP_BULLETS = 3


def _fit_candidates(profile: dict, weights: dict[str, float]) -> list[tuple[int, float, str, int, int]]:
    """Every droppable item as (priority, score, kind, i, j); lower priority
    drops first, then lower score, then later position."""
    out: list[tuple[int, float, str, int, int]] = []
    projects = profile.get("projects") or []
    for i, project in enumerate(projects):
        title, bullets = split_project(project)
        for j in range(_PROJECT_KEEP_BULLETS, len(bullets)):
            out.append((1, match_text(bullets[j], weights)[0], "project_bullet", i, j))
        if len(projects) > MIN_PROJECTS:
            out.append((2, match_text(project, weights)[0], "project", i, -1))
    for i, entry in enumerate(profile.get("experience") or []):
        bullets = split_bullets(entry.get("description"))
        score = match_text(" ".join([_heading(entry), *bullets]), weights)[0] + _RECENCY_BONUS.get(i, 0.0)
        relevant = score >= RELEVANT_JOB_MIN_SCORE
        keep = _RELEVANT_JOB_KEEP_BULLETS if relevant else _IRRELEVANT_JOB_KEEP_BULLETS
        for j in range(keep, len(bullets)):
            out.append((4 if relevant else 3, match_text(bullets[j], weights)[0], "experience_bullet", i, j))
    for c, (category, values) in enumerate((profile.get("skills") or {}).items()):
        for j, skill in enumerate(values or []):
            if match_text(skill, weights)[0] == 0:
                out.append((5, 0.0, "skill", c, j))
    return out


def _drop(profile: dict, kind: str, i: int, j: int) -> dict:
    """Removes one item in place and returns its omitted record."""
    detail = "dropped to fit 2 pages"
    if kind == "project_bullet":
        title, bullets = split_project(profile["projects"][i])
        text = bullets.pop(j)
        profile["projects"][i] = join_project(title, bullets)
        return omitted_item(kind, title=text[:80], content=text, score=0.0, reason="fit", detail=detail,
                            parent={"kind": "project", "title": title})
    if kind == "project":
        text = profile["projects"].pop(i)
        return omitted_item(kind, title=split_project(text)[0], content=text, score=0.0, reason="fit", detail=detail)
    if kind == "experience_bullet":
        entry = profile["experience"][i]
        bullets = split_bullets(entry.get("description"))
        text = bullets.pop(j)
        entry["description"] = join_bullets(bullets)
        return omitted_item(kind, title=text[:80], content=text, score=0.0, reason="fit", detail=detail,
                            parent={"kind": "experience", "title": _heading(entry)})
    category = list(profile["skills"].keys())[i]
    skill = profile["skills"][category].pop(j)
    return omitted_item("skill", title=skill, content=skill, score=0.0, reason="fit", detail=detail, category=category)


def fit_to_two_pages(profile: dict, jd_analysis: dict, render: Callable[[dict], tuple[bytes, int]]) -> FitResult:
    """Renders; while over two pages, drops the least valuable droppable
    item and renders again. Never removes a job, education, the summary or
    a project below MIN_PROJECTS."""
    weights = weighted_keywords(jd_analysis)
    current = copy.deepcopy(profile)
    pdf, pages = render(current)
    dropped: list[dict] = []
    renders = 1
    while pages > 2 and renders < MAX_FIT_RENDERS:
        candidates = _fit_candidates(current, weights)
        if not candidates:
            break
        _, _, kind, i, j = min(candidates, key=lambda c: (c[0], c[1], -c[3], -c[4]))
        dropped.append(_drop(current, kind, i, j))
        pdf, pages = render(current)
        renders += 1
    return FitResult(profile=current, pdf=pdf, pages=pages, dropped=dropped, fit_failed=pages > 2)
```

- [ ] **Step 8: Run tests**

Run: `venv/Scripts/python -m pytest tests/test_selection.py tests/test_pdf_original_style.py -q`
Expected: all PASS.

- [ ] **Step 9: Commit**

```bash
git add backend/app/pdf/original_style.py backend/app/core/selection.py backend/tests/test_selection.py backend/tests/test_pdf_original_style.py
git commit -m "feat: page-count aware renderer and two-page fit loop"
```

---

### Task 3: Wire selection and fit into tailoring

**Files:**
- Modify: `backend/app/core/tailoring.py:697-774` (`generate_tailored_profile`)
- Modify: `backend/app/api/job_descriptions.py:317-323`
- Test: `backend/tests/test_tailoring.py` (append), `backend/tests/test_job_description_tailor_route.py` (append)

**Interfaces:**
- Consumes: `select`, `fit_to_two_pages`, `FitResult`, `render_with_pages`.
- Produces: `tailoring_report["selection"] = {"kept": [...], "omitted": [...], "fit_failed": bool}` on every version created from now on. `_tailor_for_job_description` keeps its signature; the stored PDF is `FitResult.pdf`.

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_tailoring.py` (reuse its existing fake-LLM helper — check the file for the class the other `generate_tailored_profile` tests use, e.g. a `_FakeLLM` that returns `json.dumps(_llm())`, and use the same one):

```python
@pytest.mark.asyncio
async def test_generate_attaches_selection_and_skips_low_match_projects():
    profile = {
        **SOURCE_PROFILE,
        "projects": SOURCE_PROFILE["projects"] + [
            "Painting | 2017\nPainted landscapes in oil.",
            "Python API | 2021\nBuilt REST APIs in Python.",
            "Knitting | 2016\nKnitted scarves.",
            "Python ETL | 2022\nWrote Python ETL jobs.",
            "Go service | 2020\nBuilt a Go service.",
        ],
    }
    tailored, report = await generate_tailored_profile(_FakeLLMEcho(), profile, JD)
    assert "selection" in report
    omitted_titles = {o["title"] for o in report["selection"]["omitted"] if o["kind"] == "project"}
    assert {"Painting | 2017", "Knitting | 2016"} <= omitted_titles
    assert len(tailored["projects"]) <= 4
    assert not any("Painted landscapes" in p for p in tailored["projects"])


@pytest.mark.asyncio
async def test_generate_keeps_attested_skills_for_a_reindexed_project():
    # "API" scores 2 (attested Python); the zero-score "Painting" fills the
    # two-project minimum; "Knitting" is left out. Selected order is source
    # order, so source p2 (API) becomes selected p1.
    profile = {
        **SOURCE_PROFILE,
        "projects": ["Painting | 2017\nPainted landscapes.", "Knitting | 2016\nKnitted scarves.", "API | 2021\nBuilt services."],
        "skill_evidence": {"p2": {"skills": ["Python"], "notes": []}},
    }
    tailored, report = await generate_tailored_profile(_FakeLLMEcho(), profile, JD)
    assert [p.split("\n")[0] for p in tailored["projects"]] == ["Painting | 2017", "API | 2021"]
    assert tailored["skill_evidence"] == {"p1": {"skills": ["Python"], "notes": []}}
    assert [o["title"] for o in report["selection"]["omitted"] if o["kind"] == "project"] == ["Knitting | 2016"]
```

Add this helper above the two tests (every call gets an empty-but-valid object, so `_merge` falls back to source text everywhere and project order stays source order — isolates selection from rewriting):

```python
class _FakeLLMEcho(LLMProvider):
    """Answers every call with an empty-but-valid object, so _merge falls
    back to source text everywhere — isolates selection from rewriting."""

    async def complete(self, *, system: str, user: str, max_tokens: int = 1024, json_mode: bool = False) -> str:
        return json.dumps({"bullets": [], "summary": None})
```

Append to `backend/tests/test_job_description_tailor_route.py` (uses that file's existing `app_client` fixture, `CSRF`, `Resume`, `ResumeVersion`, `create_access_token` imports):

```python
def test_tailor_fits_a_master_resume_into_two_pages(app_client):
    from io import BytesIO
    from pypdf import PdfReader

    client, user, other, jd, fake_llm, storage, db_session = app_client
    long_bullet = (
        "Designed and maintained Python backend APIs for internal analytics teams, covering request "
        "validation, error handling, automated tests and deployment documentation for each service."
    )
    master = {
        "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": None},
        "summary": "Backend engineer focused on Python APIs.",
        "education": [{"degree": "BSc Computer Science", "institution": "Uni", "start_date": "2014", "end_date": "2017"}],
        "experience": [
            {"title": f"Engineer {n}", "company": f"Company {n}", "start_date": str(2023 - n), "end_date": str(2024 - n),
             "description": "\n".join(f"{long_bullet} ({n}.{k})" for k in range(6))}
            for n in range(8)
        ],
        "projects": [f"Project {n}\nBuilt a Python API for project {n}.\nWrote its tests." for n in range(8)],
        "skills": {"programming": ["Python"], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
        "certifications": [], "languages": [], "achievements": [],
    }
    resume = db_session.query(Resume).filter_by(user_id=user.id).one()
    resume.structured_profile = master
    db_session.commit()

    client.cookies.set("access_token", create_access_token(user.id))
    resp = client.post(f"/api/job-descriptions/{jd.id}/tailor", headers=CSRF)
    assert resp.status_code == 200, resp.text
    body = resp.json()["data"]
    selection = body["tailoring_report"]["selection"]
    assert selection["fit_failed"] is False
    assert any(o["kind"] == "project" for o in selection["omitted"])
    version = db_session.get(ResumeVersion, body["id"])
    assert len(PdfReader(BytesIO(storage.read(version.pdf_storage_path))).pages) <= 2
```

- [ ] **Step 2: Run to verify failure**

Run: `venv/Scripts/python -m pytest tests/test_tailoring.py tests/test_job_description_tailor_route.py -q`
Expected: new tests FAIL (`KeyError: 'selection'` / page count > 2).

- [ ] **Step 3: Wire `select` into `generate_tailored_profile`**

In `backend/app/core/tailoring.py`:
1. Add `from app.core.selection import select` to the imports.
2. Rename the existing `async def generate_tailored_profile(...)` to `async def _generate_from_selected(llm: LLMProvider, resume_profile: dict, jd_analysis: dict) -> tuple[dict, dict]:` (body unchanged).
3. Add above it:

```python
async def generate_tailored_profile(llm: LLMProvider, resume_profile: dict, jd_analysis: dict) -> tuple[dict, dict]:
    """Returns (tailored_profile, tailoring_report).

    First `select` keeps only the job-relevant part of the resume (a master
    resume can hold far more than two pages); everything downstream — LLM
    calls, referee, fabrication check — then treats that selection as the
    source. The report's `selection` records what was left out."""
    selected, selection = select(resume_profile, jd_analysis)
    tailored, report = await _generate_from_selected(llm, selected, jd_analysis)
    report["selection"] = selection
    return tailored, report
```

4. Update the module docstring's sentence "It is never asked which entries to keep — every job, degree, project and skill in the source resume is always kept." to: "It is never asked which entries to keep — `app.core.selection` decides that deterministically before any call, and every entry it keeps is kept."

- [ ] **Step 4: Wire the fit loop into the route**

In `backend/app/api/job_descriptions.py` add imports:

```python
from app.core.selection import fit_to_two_pages
```

and replace lines 317–323 (the ATS/match/render block) with:

```python
    highlight_terms = tailoring_report.get("evidenced_terms") or []
    fit = fit_to_two_pages(
        tailored_profile,
        jd.analysis,
        lambda profile: TEMPLATES["original_style"].render_with_pages(
            profile, highlight_terms=highlight_terms, min_body_size=10.5
        ),
    )
    tailored_profile = fit.profile
    selection = tailoring_report.setdefault("selection", {"kept": [], "omitted": [], "fit_failed": False})
    selection["omitted"].extend(fit.dropped)
    selection["fit_failed"] = fit.fit_failed

    ats_score = compute_ats_score(tailored_profile)
    match_result = compute_match(tailored_profile, jd.analysis)

    pdf_storage_path = storage.save(fit.pdf, "pdf")
```

- [ ] **Step 5: Run the whole backend suite**

Run: `venv/Scripts/python -m pytest -q`
Expected: all PASS. If a pre-existing test fails because selection legitimately trimmed its fixture (e.g. a fixture with > 4 projects or an irrelevant job with > 2 bullets), change that test's **expectation** to the trimmed result and note it in the commit message; do not loosen budgets.

- [ ] **Step 6: Commit**

```bash
git add backend/app/core/tailoring.py backend/app/api/job_descriptions.py backend/tests/test_tailoring.py backend/tests/test_job_description_tailor_route.py
git commit -m "feat: tailoring selects job-relevant content and fits two pages"
```

---

## Part 2 — Edit & preview backend

### Task 4: Migration, model, schema, serializer fields

**Files:**
- Create: `backend/migrations/versions/0016_resume_version_edits.py`
- Modify: `backend/app/models/resume_version.py`
- Modify: `backend/app/schemas/resume.py`
- Modify: `backend/app/core/version_serializers.py`
- Modify: `backend/app/api/job_descriptions.py` (set `page_count`)
- Test: `backend/tests/test_resume_version_model.py` (append)

**Interfaces:**
- Produces: `ResumeVersion.generated_profile: dict | None`, `edited_at: datetime | None`, `page_count: int | None`; `TailoredProfile(ResumeProfile)` with `key_skills: list[str] = []`; `TailoredProfileUpdate(BaseModel)` with `structured_profile: TailoredProfile`; serialized version gains `page_count`, `edited_at` (ISO or null), `is_edited` (bool).

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/test_resume_version_model.py`:

```python
def _make_user_and_jd(db_session):
    user = User(id=str(uuid.uuid4()), email=f"{uuid.uuid4().hex[:8]}@example.com", password_hash="x",
                full_name="Owner", role=UserRole.USER)
    db_session.add(user)
    db_session.commit()
    jd = JobDescription(user_id=user.id, title="Role", source="pasted", raw_text="Build APIs.")
    db_session.add(jd)
    db_session.commit()
    return user, jd


def test_resume_version_edit_columns_default_to_none(db_session):
    user, jd = _make_user_and_jd(db_session)
    version = ResumeVersion(
        user_id=user.id, job_description_id=jd.id, version_number=1,
        structured_profile={}, ats_score={}, match_result={}, pdf_storage_path="x.pdf",
    )
    db_session.add(version)
    db_session.commit()
    assert version.generated_profile is None
    assert version.edited_at is None
    assert version.page_count is None


def test_serializer_exposes_edit_fields(db_session):
    from app.core.version_serializers import _serialize_version
    user, jd = _make_user_and_jd(db_session)
    version = ResumeVersion(
        user_id=user.id, job_description_id=jd.id, version_number=1, structured_profile={"summary": "x"},
        ats_score={"score": 1}, match_result={"overall_score": 2}, pdf_storage_path="x.pdf", page_count=2,
    )
    db_session.add(version)
    db_session.commit()
    body = _serialize_version(version, "Role")
    assert body["page_count"] == 2
    assert body["is_edited"] is False
    assert body["edited_at"] is None
```

- [ ] **Step 2: Run to verify failure**

Run: `venv/Scripts/python -m pytest tests/test_resume_version_model.py -q`
Expected: FAIL — `TypeError: 'page_count' is an invalid keyword argument`.

- [ ] **Step 3: Migration**

Create `backend/migrations/versions/0016_resume_version_edits.py`:

```python
"""add edit tracking to resume_versions

Revision ID: f7c2e8a9d104
Revises: e6b1d45a8c32
Create Date: 2026-09-30 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.core.db_types import UTCDateTime


revision: str = 'f7c2e8a9d104'
down_revision: Union[str, None] = 'e6b1d45a8c32'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('resume_versions', sa.Column('generated_profile', sa.JSON(), nullable=True))
    op.add_column('resume_versions', sa.Column('edited_at', UTCDateTime(), nullable=True))
    op.add_column('resume_versions', sa.Column('page_count', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('resume_versions', 'page_count')
    op.drop_column('resume_versions', 'edited_at')
    op.drop_column('resume_versions', 'generated_profile')
```

Check how earlier migrations that add a `UTCDateTime` column import it (grep `UTCDateTime` in `backend/migrations/versions/`) and match that import style exactly.

- [ ] **Step 4: Model**

In `backend/app/models/resume_version.py`, after `tailoring_report`:

```python
    # The LLM-generated profile, copied here on the first user edit so
    # "reset to generated" can restore it. Null = never edited.
    generated_profile: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    edited_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # Pages in the stored PDF; null for versions created before this existed.
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
```

- [ ] **Step 5: Schema**

Append to `backend/app/schemas/resume.py`:

```python
class TailoredProfile(ResumeProfile):
    """A tailored version's profile: the resume shape plus the job keywords
    it lists as Key Skills. Every field a tailored profile carries must be
    declared here or an edit save silently drops it."""

    key_skills: list[str] = []


class TailoredProfileUpdate(BaseModel):
    structured_profile: TailoredProfile
```

- [ ] **Step 6: Serializer**

In `backend/app/core/version_serializers.py`, `_serialize_version` returns:

```python
    return {
        **_summarize_version(version, job_title),
        "structured_profile": version.structured_profile,
        "match_result": version.match_result,
        "ats_result": version.ats_score,
        "tailoring_report": version.tailoring_report,
        "page_count": version.page_count,
        "edited_at": version.edited_at.isoformat() if version.edited_at else None,
        "is_edited": version.generated_profile is not None,
    }
```

- [ ] **Step 7: Store `page_count` on tailor**

In `backend/app/api/job_descriptions.py`, in the `ResumeVersion(...)` constructor add `page_count=fit.pages,`.

- [ ] **Step 8: Run migration and tests**

Run: `venv/Scripts/python -m alembic upgrade head` then `venv/Scripts/python -m pytest -q`
Expected: migration applies; all tests PASS.

- [ ] **Step 9: Commit**

```bash
git add backend/migrations/versions/0016_resume_version_edits.py backend/app/models/resume_version.py backend/app/schemas/resume.py backend/app/core/version_serializers.py backend/app/api/job_descriptions.py backend/tests/test_resume_version_model.py
git commit -m "feat: resume version edit tracking columns and tailored profile schema"
```

---

### Task 5: `version_edits.py` — omitted view and soft warnings

**Files:**
- Create: `backend/app/core/version_edits.py`
- Modify: `backend/app/core/version_serializers.py`
- Test: `backend/tests/test_version_edits.py`

**Interfaces:**
- Consumes: `omitted_item` (Task 1); `keywords.cv_segments`, `job_keywords`, `keyword_present`; `evidence.raw_tokens`, `_TECH_LIKE_RE`, `_TECH_LIKE_ALLOWLIST`, `numbers_in`, `tech_like_tokens`; `resume_text.profile_full_text`, `split_bullets`, `split_project`.
- Produces:
  - `recompute_omitted(original: list[dict], generated: dict, edited: dict) -> list[dict]`
  - `unbacked_terms(edited: dict, base: dict | None, jd_analysis: dict | None) -> list[dict]` — each `{"where": str, "term": str, "kind": "term" | "number"}`
  - Field path format for `where`: `summary`, `key_skills[i]`, `experience[i].title`, `experience[i].bullets[j]`, `projects[i].title`, `projects[i].bullets[j]`, `skills.<category>[k]`, `certifications[i]`, `achievements[i]`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_version_edits.py`:

```python
from app.core.version_edits import recompute_omitted, unbacked_terms

BASE = {
    "summary": "ML engineer using Python and PyTorch. Improved accuracy by 12%.",
    "experience": [{"title": "ML Engineer", "company": "Acme", "description": "Trained PyTorch models.\nBuilt Python APIs."}],
    "projects": ["Chatbot\nBuilt an NLP chatbot."],
    "skills": {"programming": ["Python"], "ai_ml": ["PyTorch", "NLP"]},
    "certifications": [], "achievements": [],
    "skill_evidence": {"e0": {"skills": ["Docker"], "notes": []}},
}
JD = {"required_skills": ["Kubernetes", "Python"], "technologies": ["Kubernetes"]}

GENERATED = {
    "summary": "ML engineer.",
    "key_skills": ["Python", "PyTorch"],
    "experience": [{"title": "ML Engineer", "company": "Acme", "description": "Trained PyTorch models.\nBuilt Python APIs."}],
    "projects": ["Chatbot\nBuilt an NLP chatbot.\nAdded a Python API."],
    "skills": {"programming": ["Python"], "ai_ml": ["PyTorch", "NLP"]},
    "certifications": ["AWS Cert"], "achievements": [],
}

ORIGINAL_OMITTED = [
    {"id": "project-1", "kind": "project", "title": "Recipe site", "content": "Recipe site\nMade a website.",
     "score": 0, "reason": "low_match", "detail": "matches 0 of 5 job keywords"},
    {"id": "skill-1", "kind": "skill", "title": "Excel", "content": "Excel", "score": 0,
     "reason": "budget", "detail": "not asked for by this job", "category": "tools"},
]


def test_unedited_profile_shows_original_omitted_list():
    assert recompute_omitted(ORIGINAL_OMITTED, GENERATED, GENERATED) == ORIGINAL_OMITTED


def test_added_back_item_leaves_the_list():
    edited = {**GENERATED, "projects": GENERATED["projects"] + ["Recipe site\nMade a website."]}
    ids = [o["id"] for o in recompute_omitted(ORIGINAL_OMITTED, GENERATED, edited)]
    assert ids == ["skill-1"]


def test_added_back_skill_matches_case_insensitively():
    edited = {**GENERATED, "skills": {**GENERATED["skills"], "tools": ["excel"]}}
    assert [o["id"] for o in recompute_omitted(ORIGINAL_OMITTED, GENERATED, edited)] == ["project-1"]


def test_deleted_items_appear_as_removed_by_you():
    edited = {
        **GENERATED,
        "projects": ["Chatbot\nBuilt an NLP chatbot."],
        "certifications": [],
        "key_skills": ["Python"],
    }
    removed = [o for o in recompute_omitted(ORIGINAL_OMITTED, GENERATED, edited) if o["reason"] == "removed_by_you"]
    by_kind = {o["kind"]: o for o in removed}
    assert by_kind["project_bullet"]["content"] == "Added a Python API."
    assert by_kind["project_bullet"]["parent"] == {"kind": "project", "title": "Chatbot"}
    assert by_kind["certification"]["content"] == "AWS Cert"
    assert by_kind["key_skill"]["content"] == "PyTorch"


def test_deleted_project_and_job_are_whole_items():
    edited = {**GENERATED, "projects": [], "experience": []}
    removed = {o["kind"]: o for o in recompute_omitted([], GENERATED, edited)}
    assert removed["project"]["content"] == GENERATED["projects"][0]
    assert removed["experience"]["entry"] == GENERATED["experience"][0]
    assert removed["experience"]["title"] == "ML Engineer – Acme"


def test_warns_on_jd_keyword_not_in_base_resume():
    edited = {**GENERATED, "experience": [{**GENERATED["experience"][0], "description": "Trained PyTorch models on Kubernetes."}]}
    warnings = unbacked_terms(edited, BASE, JD)
    assert {"where": "experience[0].bullets[0]", "term": "Kubernetes", "kind": "term"} in warnings


def test_warns_on_tech_like_token_not_in_base_resume():
    edited = {**GENERATED, "summary": "ML engineer using TensorFlow."}
    assert {"where": "summary", "term": "TensorFlow", "kind": "term"} in unbacked_terms(edited, BASE, None)


def test_attested_skill_is_not_flagged():
    edited = {**GENERATED, "summary": "ML engineer using Docker and PyTorch."}
    assert unbacked_terms(edited, BASE, JD) == []


def test_warns_on_invented_number_but_not_on_existing_one():
    edited = {**GENERATED, "summary": "Improved accuracy by 12% and cut costs by 40%."}
    warnings = unbacked_terms(edited, BASE, JD)
    assert {"where": "summary", "term": "40", "kind": "number"} in warnings
    assert not any(w["term"] == "12" for w in warnings)


def test_no_base_resume_means_no_warnings():
    assert unbacked_terms({**GENERATED, "summary": "Kubernetes TensorFlow 99%"}, None, JD) == []
```

- [ ] **Step 2: Run to verify failure**

Run: `venv/Scripts/python -m pytest tests/test_version_edits.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.version_edits'`

- [ ] **Step 3: Implement**

Create `backend/app/core/version_edits.py`:

```python
"""What a user's edit to a tailored version changes: which left-out items
to offer back, and which edited words the base resume does not back up.

Both are pure and recomputed on demand; nothing here is persisted. The
stored `tailoring_report.selection.omitted` list is never mutated, so
"reset to generated" needs no bookkeeping.
"""

from __future__ import annotations

import re

from app.core.evidence import _TECH_LIKE_ALLOWLIST, _TECH_LIKE_RE, numbers_in, raw_tokens, tech_like_tokens
from app.core.keywords import cv_segments, job_keywords, keyword_present
from app.core.resume_text import profile_full_text, split_bullets, split_project
from app.core.selection import omitted_item


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def _heading(entry: dict) -> str:
    return " – ".join(x for x in (entry.get("title"), entry.get("company")) if x)


def _all_bullets(profile: dict) -> set[str]:
    out = {_norm(b) for e in profile.get("experience") or [] for b in split_bullets(e.get("description"))}
    out |= {_norm(b) for p in profile.get("projects") or [] for b in split_project(p)[1]}
    return out


def _project_titles(profile: dict) -> set[str]:
    return {_norm(split_project(p)[0]) for p in profile.get("projects") or []}


def _skills(profile: dict) -> set[str]:
    return {_norm(s) for values in (profile.get("skills") or {}).values() for s in values or []}


def _present(item: dict, edited: dict) -> bool:
    kind, content = item["kind"], item.get("content") or ""
    if kind == "project":
        return _norm(split_project(content)[0]) in _project_titles(edited)
    if kind in ("experience_bullet", "project_bullet"):
        return _norm(content) in _all_bullets(edited)
    if kind == "skill":
        return _norm(content) in _skills(edited)
    if kind == "experience":
        entry = item.get("entry") or {}
        return any(
            e.get("title") == entry.get("title") and e.get("company") == entry.get("company")
            for e in edited.get("experience") or []
        )
    field = {"certification": "certifications", "achievement": "achievements", "key_skill": "key_skills"}.get(kind)
    if field:
        return _norm(content) in {_norm(x) for x in edited.get(field) or []}
    return False


def _removed_by_you(generated: dict, edited: dict) -> list[dict]:
    out: list[dict] = []
    detail = "removed by you"

    def add(kind: str, title: str, content: str, **extra) -> None:
        item = omitted_item(kind, title=title, content=content, score=0.0, reason="removed_by_you", detail=detail, **extra)
        if not _present(item, edited):
            out.append(item)

    edited_projects = _project_titles(edited)
    for entry in generated.get("experience") or []:
        exists = any(e.get("title") == entry.get("title") and e.get("company") == entry.get("company") for e in edited.get("experience") or [])
        if not exists:
            add("experience", _heading(entry), _heading(entry), entry=entry)
            continue
        for bullet in split_bullets(entry.get("description")):
            add("experience_bullet", bullet[:80], bullet, parent={"kind": "experience", "title": _heading(entry)})
    for project in generated.get("projects") or []:
        title, bullets = split_project(project)
        if _norm(title) not in edited_projects:
            add("project", title, project)
            continue
        for bullet in bullets:
            add("project_bullet", bullet[:80], bullet, parent={"kind": "project", "title": title})
    for category, values in (generated.get("skills") or {}).items():
        for skill in values or []:
            add("skill", skill, skill, category=category)
    for kind, field in (("certification", "certifications"), ("achievement", "achievements"), ("key_skill", "key_skills")):
        for value in generated.get(field) or []:
            add(kind, value, value)
    return out


def recompute_omitted(original: list[dict], generated: dict, edited: dict) -> list[dict]:
    """The "left out of this version" list for an edited profile: the
    original selection/fit list minus anything added back, plus anything
    the user deleted from the generated profile."""
    remaining = [o for o in original if not _present(o, edited)]
    seen = {(o["kind"], _norm(o.get("content") or "")) for o in remaining}
    extra = [o for o in _removed_by_you(generated, edited) if (o["kind"], _norm(o["content"])) not in seen]
    return remaining + extra


def _edited_fields(profile: dict) -> list[tuple[str, str, bool]]:
    """(where, text, check_numbers) for every user-editable text field."""
    out: list[tuple[str, str, bool]] = []
    if profile.get("summary"):
        out.append(("summary", profile["summary"], True))
    for i, k in enumerate(profile.get("key_skills") or []):
        out.append((f"key_skills[{i}]", k, False))
    for i, e in enumerate(profile.get("experience") or []):
        out.append((f"experience[{i}].title", e.get("title") or "", False))
        for j, b in enumerate(split_bullets(e.get("description"))):
            out.append((f"experience[{i}].bullets[{j}]", b, True))
    for i, p in enumerate(profile.get("projects") or []):
        title, bullets = split_project(p)
        out.append((f"projects[{i}].title", title, False))
        for j, b in enumerate(bullets):
            out.append((f"projects[{i}].bullets[{j}]", b, True))
    for category, values in (profile.get("skills") or {}).items():
        for k, s in enumerate(values or []):
            out.append((f"skills.{category}[{k}]", s, False))
    for field in ("certifications", "achievements"):
        for i, v in enumerate(profile.get(field) or []):
            out.append((f"{field}[{i}]", v, True))
    return out


def unbacked_terms(edited: dict, base: dict | None, jd_analysis: dict | None) -> list[dict]:
    """Soft warnings: technologies, job keywords and numbers in the edited
    version that the user's base resume (incl. confirmed skill evidence)
    never mentions. Never blocks a save."""
    if not base:
        return []
    base_text = profile_full_text(base)
    base_tech = tech_like_tokens(base_text)
    base_numbers = numbers_in(base_text)
    base_segments = cv_segments({**base, "key_skills": []})
    missing_keywords = [k for k in job_keywords(jd_analysis or {}) if not keyword_present(k, base_segments)] if jd_analysis else []

    warnings: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def warn(where: str, term: str, kind: str) -> None:
        if (where, term.lower()) not in seen:
            seen.add((where, term.lower()))
            warnings.append({"where": where, "term": term, "kind": kind})

    for where, text, check_numbers in _edited_fields(edited):
        for tok in raw_tokens(text):
            cleaned = tok.strip(".")
            if cleaned in _TECH_LIKE_ALLOWLIST or not _TECH_LIKE_RE.match(cleaned):
                continue
            if cleaned.lower() not in base_tech:
                warn(where, cleaned, "term")
        for keyword in missing_keywords:
            if keyword_present(keyword, text):
                warn(where, keyword, "term")
        if check_numbers:
            for number in sorted(numbers_in(text) - base_numbers):
                warn(where, number, "number")
    return warnings
```

- [ ] **Step 4: Run tests**

Run: `venv/Scripts/python -m pytest tests/test_version_edits.py -q`
Expected: all PASS.

- [ ] **Step 5: Use the view in the serializer**

In `backend/app/core/version_serializers.py` add at top `import copy` and `from app.core.version_edits import recompute_omitted`, and add:

```python
def _report_view(version: ResumeVersion) -> dict | None:
    """The stored report, with `selection.omitted` recomputed against the
    user's edits (the stored list itself is never mutated)."""
    report = version.tailoring_report
    if not report or version.generated_profile is None or "selection" not in report:
        return report
    view = copy.deepcopy(report)
    view["selection"]["omitted"] = recompute_omitted(
        report["selection"].get("omitted") or [], version.generated_profile, version.structured_profile
    )
    return view
```

and in `_serialize_version` use `"tailoring_report": _report_view(version),`.

Add to `backend/tests/test_version_edits.py`:

```python
def test_serializer_recomputes_omitted_for_edited_versions():
    from types import SimpleNamespace
    from datetime import datetime, timezone
    from app.core.version_serializers import _serialize_version

    edited = {**GENERATED, "projects": GENERATED["projects"] + ["Recipe site\nMade a website."]}
    version = SimpleNamespace(
        id="v", job_description_id="j", version_number=1, match_result={}, ats_score={},
        created_at=datetime.now(timezone.utc), structured_profile=edited, generated_profile=GENERATED,
        tailoring_report={"selection": {"kept": [], "omitted": ORIGINAL_OMITTED, "fit_failed": False}},
        page_count=2, edited_at=datetime.now(timezone.utc),
    )
    body = _serialize_version(version, "Role")
    assert [o["id"] for o in body["tailoring_report"]["selection"]["omitted"]] == ["skill-1"]
    assert [o["id"] for o in version.tailoring_report["selection"]["omitted"]] == ["project-1", "skill-1"]
```

- [ ] **Step 6: Run the suite**

Run: `venv/Scripts/python -m pytest -q`
Expected: all PASS.

- [ ] **Step 7: Commit**

```bash
git add backend/app/core/version_edits.py backend/app/core/version_serializers.py backend/tests/test_version_edits.py
git commit -m "feat: left-out view and soft warnings for edited tailored versions"
```

---

### Task 6: Edit, reset and inline-preview endpoints

**Files:**
- Modify: `backend/app/core/content_disposition.py`
- Modify: `backend/app/api/resume_versions.py`
- Test: `backend/tests/test_resume_version_edit_routes.py`

**Interfaces:**
- Consumes: `TailoredProfileUpdate`, `unbacked_terms`, `_serialize_version`, `render_with_pages`, `compute_ats_score`, `compute_match`, `utcnow`, `limiter`.
- Produces (HTTP, all under `/api/resume-versions`):
  - `PUT /{id}` body `{"structured_profile": {...}}` → `200 {"data": {...version, "warnings": [...]}, "error": null}`
  - `POST /{id}/reset` → `200 {"data": {...version, "warnings": []}}`; `409` if never edited
  - `GET /{id}` → version + `warnings`
  - `GET /{id}/pdf?inline=1` → `Content-Disposition: inline; ...`

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_resume_version_edit_routes.py`:

```python
import uuid
from io import BytesIO

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.api.resume_versions import router as versions_router
from app.core.rate_limit import limiter
from app.core.security import create_access_token
from app.core.storage import LocalStorage, get_storage
from app.database import get_db
from app.models.job_description import JobDescription
from app.models.resume import Resume
from app.models.resume_version import ResumeVersion
from app.models.user import User, UserRole

CSRF = {"X-Requested-With": "career-intel-frontend"}

PROFILE = {
    "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": None},
    "summary": "ML engineer using Python and PyTorch.",
    "key_skills": ["Python", "PyTorch"],
    "education": [],
    "experience": [{"title": "ML Engineer", "company": "Acme", "start_date": "2022", "end_date": "Present",
                    "description": "Trained PyTorch models.\nBuilt Python APIs."}],
    "projects": ["Chatbot\nBuilt an NLP chatbot."],
    "skills": {"programming": ["Python"], "data": [], "cloud": [], "ai_ml": ["PyTorch"], "databases": [], "tools": []},
    "certifications": [], "languages": [], "achievements": [], "soft_skills": [], "skill_evidence": {},
}
ANALYSIS = {"required_skills": ["Python", "Kubernetes"], "technologies": ["Kubernetes"], "preferred_skills": []}


@pytest.fixture()
def setup(db_session, tmp_path):
    user = User(id=str(uuid.uuid4()), email="ed@example.com", password_hash="x", full_name="Ed", role=UserRole.USER)
    other = User(id=str(uuid.uuid4()), email="edo@example.com", password_hash="x", full_name="Edo", role=UserRole.USER)
    db_session.add_all([user, other])
    db_session.commit()
    db_session.add(Resume(user_id=user.id, original_filename="cv.pdf", file_type="pdf", file_size_bytes=1,
                          storage_path="cv.pdf", structured_profile=PROFILE, field_provenance=None))
    jd = JobDescription(user_id=user.id, title="ML Role", source="pasted", raw_text="a", analysis=ANALYSIS)
    db_session.add(jd)
    db_session.commit()
    storage = LocalStorage(str(tmp_path))
    old_path = storage.save(b"old-pdf", "pdf")
    version = ResumeVersion(
        user_id=user.id, job_description_id=jd.id, version_number=1, structured_profile=PROFILE,
        ats_score={"score": 50, "issues": []}, match_result={"overall_score": 40},
        tailoring_report={"evidenced_terms": ["Python"], "selection": {"kept": [], "omitted": [], "fit_failed": False}},
        pdf_storage_path=old_path, page_count=1,
    )
    db_session.add(version)
    db_session.commit()

    app = FastAPI()
    app.state.limiter = limiter
    app.include_router(versions_router, prefix="/api/resume-versions")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: storage
    from app.main import http_exception_handler

    app.add_exception_handler(HTTPException, http_exception_handler)
    client = TestClient(app)
    client.cookies.set("access_token", create_access_token(user.id))
    return client, user, other, version, storage, old_path, db_session


def _edited(**changes) -> dict:
    return {**PROFILE, **changes}


def test_put_saves_profile_rerenders_and_rescores(setup):
    client, user, other, version, storage, old_path, db = setup
    edited = _edited(summary="ML engineer shipping Python and PyTorch models to production.")
    resp = client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": edited}, headers=CSRF)
    assert resp.status_code == 200, resp.text
    body = resp.json()["data"]
    assert body["structured_profile"]["summary"] == edited["summary"]
    assert body["is_edited"] is True
    assert body["page_count"] == 1
    assert body["edited_at"] is not None
    assert "keyword_match" in body["match_result"]
    db.refresh(version)
    assert version.generated_profile == PROFILE
    new_pdf = storage.read(version.pdf_storage_path)
    assert "production" in PdfReader(BytesIO(new_pdf)).pages[0].extract_text()
    with pytest.raises(FileNotFoundError):
        storage.read(old_path)


def test_second_edit_keeps_the_first_generated_profile(setup):
    client, user, other, version, storage, old_path, db = setup
    client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": _edited(summary="First edit.")}, headers=CSRF)
    client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": _edited(summary="Second edit.")}, headers=CSRF)
    db.refresh(version)
    assert version.generated_profile["summary"] == PROFILE["summary"]


def test_put_returns_warnings_for_unbacked_terms(setup):
    client, user, other, version, *_ = setup
    edited = _edited(experience=[{**PROFILE["experience"][0], "description": "Trained PyTorch models on Kubernetes."}])
    resp = client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": edited}, headers=CSRF)
    assert {"where": "experience[0].bullets[0]", "term": "Kubernetes", "kind": "term"} in resp.json()["data"]["warnings"]


def test_put_rejects_bad_schema(setup):
    client, user, other, version, *_ = setup
    resp = client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": {"experience": [{"company": "x"}]}}, headers=CSRF)
    assert resp.status_code == 422


def test_put_requires_csrf_header(setup):
    client, user, other, version, *_ = setup
    resp = client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": PROFILE})
    assert resp.status_code == 403


def test_put_404s_for_non_owner(setup):
    client, user, other, version, *_ = setup
    client.cookies.set("access_token", create_access_token(other.id))
    resp = client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": PROFILE}, headers=CSRF)
    assert resp.status_code == 404


def test_reset_restores_generated_profile(setup):
    client, user, other, version, storage, old_path, db = setup
    client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": _edited(summary="Changed.")}, headers=CSRF)
    resp = client.post(f"/api/resume-versions/{version.id}/reset", headers=CSRF)
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["structured_profile"]["summary"] == PROFILE["summary"]
    assert body["is_edited"] is False
    db.refresh(version)
    assert version.generated_profile is None and version.edited_at is None


def test_reset_409s_when_never_edited(setup):
    client, user, other, version, *_ = setup
    resp = client.post(f"/api/resume-versions/{version.id}/reset", headers=CSRF)
    assert resp.status_code == 409


def test_get_includes_warnings_only_when_edited(setup):
    client, user, other, version, *_ = setup
    assert client.get(f"/api/resume-versions/{version.id}").json()["data"]["warnings"] == []
    edited = _edited(summary="Kubernetes expert.")
    client.put(f"/api/resume-versions/{version.id}", json={"structured_profile": edited}, headers=CSRF)
    warnings = client.get(f"/api/resume-versions/{version.id}").json()["data"]["warnings"]
    assert any(w["term"] == "Kubernetes" for w in warnings)


def test_pdf_inline_flag_sets_inline_disposition(setup):
    client, user, other, version, *_ = setup
    inline = client.get(f"/api/resume-versions/{version.id}/pdf?inline=1")
    download = client.get(f"/api/resume-versions/{version.id}/pdf")
    assert inline.headers["content-disposition"].startswith("inline;")
    assert download.headers["content-disposition"].startswith("attachment;")
```

(`require_csrf_header` raises 403 "Missing CSRF header"; the `Resume` fields above match `tests/test_job_description_tailor_route.py`.)

- [ ] **Step 2: Run to verify failure**

Run: `venv/Scripts/python -m pytest tests/test_resume_version_edit_routes.py -q`
Expected: FAIL — 405 Method Not Allowed on PUT, missing `warnings`, etc.

- [ ] **Step 3: Inline disposition helper**

In `backend/app/core/content_disposition.py` refactor into:

```python
def _content_disposition(kind: str, filename: str) -> str:
    ascii_only = filename.encode("ascii", "ignore").decode("ascii")
    safe_ascii = ascii_only.replace("\\", "\\\\").replace('"', '\\"') or "download"
    header = f'{kind}; filename="{safe_ascii}"'
    if ascii_only != filename:
        header += f"; filename*=UTF-8''{quote(filename, safe='')}"
    return header


def content_disposition_attachment(filename: str) -> str:
    """<keep the existing docstring verbatim>"""
    return _content_disposition("attachment", filename)


def content_disposition_inline(filename: str) -> str:
    """Same encoding rules as the attachment variant, but tells the browser
    to display the file (the in-app PDF preview iframe) instead of saving it."""
    return _content_disposition("inline", filename)
```

- [ ] **Step 4: Endpoints**

In `backend/app/api/resume_versions.py`:

Imports to add:

```python
from fastapi import Request

from app.core.ats_score import compute_ats_score
from app.core.content_disposition import content_disposition_attachment, content_disposition_inline
from app.core.matching import compute_match
from app.core.rate_limit import limiter
from app.core.timeutil import utcnow
from app.core.version_edits import unbacked_terms
from app.pdf.original_style import TEMPLATES
from app.schemas.resume import TailoredProfileUpdate
```

Helpers:

```python
def _warnings(version: ResumeVersion, user: User) -> list[dict]:
    if version.generated_profile is None:
        return []
    base = user.resume.structured_profile if user.resume else None
    return unbacked_terms(version.structured_profile, base, version.job_description.analysis)


def _apply_profile(version: ResumeVersion, profile: dict, storage: StorageProvider, db: Session) -> None:
    """Render first, then update the row, commit, and only then delete the
    old PDF — a failed render leaves the version exactly as it was."""
    highlight = (version.tailoring_report or {}).get("evidenced_terms") or []
    pdf, pages = TEMPLATES["original_style"].render_with_pages(profile, highlight_terms=highlight)
    new_path = storage.save(pdf, "pdf")
    old_path = version.pdf_storage_path
    version.structured_profile = profile
    version.ats_score = compute_ats_score(profile)
    analysis = version.job_description.analysis
    if analysis:
        version.match_result = compute_match(profile, analysis)
    version.page_count = pages
    version.pdf_storage_path = new_path
    db.commit()
    db.refresh(version)
    storage.delete(old_path)
```

Change `get_resume_version` to return `{**_serialize_version(...), "warnings": _warnings(version, current_user)}`.

New routes — declare them **after** `GET /compare` and next to the other `/{version_id}` routes (the `/compare` ordering note at the top of the file still applies):

```python
@router.put("/{version_id}", dependencies=[Depends(require_csrf_header)])
@limiter.limit("30/minute")
def update_resume_version(
    request: Request,
    version_id: str,
    payload: TailoredProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
    version = _get_owned_version(db, version_id, current_user)
    if version.generated_profile is None:
        version.generated_profile = version.structured_profile
    version.edited_at = utcnow()
    _apply_profile(version, payload.structured_profile.model_dump(), storage, db)
    return {
        "data": {**_serialize_version(version, version.job_description.title), "warnings": _warnings(version, current_user)},
        "error": None,
    }


@router.post("/{version_id}/reset", dependencies=[Depends(require_csrf_header)])
@limiter.limit("30/minute")
def reset_resume_version(
    request: Request,
    version_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage),
):
    version = _get_owned_version(db, version_id, current_user)
    if version.generated_profile is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This version has no edits to reset")
    generated = version.generated_profile
    version.generated_profile = None
    version.edited_at = None
    _apply_profile(version, generated, storage, db)
    return {"data": {**_serialize_version(version, version.job_description.title), "warnings": []}, "error": None}
```

In `download_resume_version_pdf` add a parameter `inline: bool = False` and set the header with `(content_disposition_inline if inline else content_disposition_attachment)(raw_filename)`.

Note: `generated_profile` must be copied **before** `_apply_profile` overwrites `structured_profile` — the code above does that. `version.generated_profile = version.structured_profile` shares the same dict object; that is safe because `_apply_profile` assigns a new dict rather than mutating.

- [ ] **Step 5: Run tests**

Run: `venv/Scripts/python -m pytest tests/test_resume_version_edit_routes.py tests/test_resume_versions_routes.py tests/test_resume_version_pdf_route.py -q`
Expected: all PASS. If the limiter decorator errors in the test app ("No limiter found"), the fixture's `app.state.limiter = limiter` line is what fixes it — keep it.

- [ ] **Step 6: Full backend suite**

Run: `venv/Scripts/python -m pytest -q`
Expected: all PASS.

- [ ] **Step 7: Commit**

```bash
git add backend/app/core/content_disposition.py backend/app/api/resume_versions.py backend/tests/test_resume_version_edit_routes.py
git commit -m "feat: edit, reset and inline preview endpoints for tailored versions"
```

---

## Part 3 — Review page (frontend)

### Task 7: Types and proxy routes

**Files:**
- Modify: `frontend/src/lib/types.ts`
- Modify: `frontend/src/app/api/resume-versions/[id]/route.ts`
- Create: `frontend/src/app/api/resume-versions/[id]/reset/route.ts`
- Modify: `frontend/src/app/api/resume-versions/[id]/pdf/route.ts`
- Test: `frontend/src/app/api/resume-versions/[id]/route.test.ts`, `frontend/src/app/api/resume-versions/[id]/pdf/route.test.ts`

**Interfaces:**
- Produces (TypeScript):

```ts
export type OmittedKind =
  | "project" | "experience" | "experience_bullet" | "project_bullet"
  | "skill" | "certification" | "achievement" | "key_skill";

export type OmittedItem = {
  id: string;
  kind: OmittedKind;
  title: string;
  content: string;
  score: number;
  reason: "low_match" | "budget" | "fit" | "removed_by_you";
  detail: string;
  parent?: { kind: "experience" | "project"; title: string };
  category?: string;
  entry?: ExperienceEntry;
  source_index?: number;
};

export type SelectionReport = { kept: { kind: string; title: string; score: number }[]; omitted: OmittedItem[]; fit_failed: boolean };

export type EditWarning = { where: string; term: string; kind: "term" | "number" };

// TailoringReport gains:  selection?: SelectionReport;
// ResumeVersionDetail gains: page_count: number | null; edited_at: string | null; is_edited: boolean; warnings?: EditWarning[];
```

- [ ] **Step 1: Write the failing route tests**

Create `frontend/src/app/api/resume-versions/[id]/route.test.ts`:

```ts
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/proxy", () => ({ proxyToBackend: vi.fn(async () => new Response("{}")) }));

import { proxyToBackend } from "@/lib/proxy";
import { PUT } from "./route";
import { POST } from "./reset/route";

const params = { params: Promise.resolve({ id: "v1" }) };

describe("resume-version proxy routes", () => {
  it("PUT proxies to the backend with CSRF", async () => {
    const request = new Request("http://localhost/api/resume-versions/v1", { method: "PUT" });
    await PUT(request as never, params);
    expect(proxyToBackend).toHaveBeenCalledWith("/api/resume-versions/v1", request, { csrf: true });
  });

  it("reset POST proxies with CSRF", async () => {
    const request = new Request("http://localhost/api/resume-versions/v1/reset", { method: "POST" });
    await POST(request as never, params);
    expect(proxyToBackend).toHaveBeenCalledWith("/api/resume-versions/v1/reset", request, { csrf: true });
  });
});
```

Create `frontend/src/app/api/resume-versions/[id]/pdf/route.test.ts`:

```ts
import { describe, expect, it, vi } from "vitest";

// vi.mock is hoisted above plain consts, so the mock must be created in vi.hoisted.
const { backendFetch } = vi.hoisted(() => ({
  backendFetch: vi.fn(async (..._args: unknown[]) =>
    new Response("%PDF", {
      status: 200,
      headers: { "content-type": "application/pdf", "content-disposition": "inline; x", "x-frame-options": "DENY" },
    })
  ),
}));
vi.mock("@/lib/api", () => ({ backendFetch }));

import { NextRequest } from "next/server";
import { GET } from "./route";

describe("pdf proxy", () => {
  it("forwards inline=1 and never forwards X-Frame-Options", async () => {
    const res = await GET(new NextRequest("http://localhost/api/resume-versions/v1/pdf?inline=1&t=5"), {
      params: Promise.resolve({ id: "v1" }),
    });
    expect(backendFetch).toHaveBeenCalledWith("/api/resume-versions/v1/pdf?inline=1", { method: "GET" });
    expect(res.headers.get("content-disposition")).toBe("inline; x");
    expect(res.headers.get("x-frame-options")).toBeNull();
  });

  it("omits the query when not inline", async () => {
    await GET(new NextRequest("http://localhost/api/resume-versions/v1/pdf"), { params: Promise.resolve({ id: "v1" }) });
    expect(backendFetch).toHaveBeenLastCalledWith("/api/resume-versions/v1/pdf", { method: "GET" });
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run (from `frontend/`): `npx vitest run src/app/api/resume-versions`
Expected: FAIL — `PUT` is not exported / reset route missing / backendFetch called without query.

- [ ] **Step 3: Implement routes**

Append to `frontend/src/app/api/resume-versions/[id]/route.ts`:

```ts
export async function PUT(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/resume-versions/${id}`, request, { csrf: true });
}
```

Create `frontend/src/app/api/resume-versions/[id]/reset/route.ts`:

```ts
import { NextRequest } from "next/server";

import { proxyToBackend } from "@/lib/proxy";

export async function POST(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend(`/api/resume-versions/${id}/reset`, request, { csrf: true });
}
```

In `frontend/src/app/api/resume-versions/[id]/pdf/route.ts` change the fetch line to:

```ts
  const inline = request.nextUrl.searchParams.get("inline") === "1";
  const backendRes = await backendFetch(`/api/resume-versions/${id}/pdf${inline ? "?inline=1" : ""}`, { method: "GET" });
```

Add a comment above the header copying: `// Only these two headers are copied on purpose: the backend's X-Frame-Options: DENY must not reach the browser, or the in-app preview iframe is blocked.`

- [ ] **Step 4: Types**

In `frontend/src/lib/types.ts` add the types from the Interfaces block above, add `selection?: SelectionReport;` to `TailoringReport`, and extend `ResumeVersionDetail`:

```ts
export type ResumeVersionDetail = ResumeVersionSummary & {
  structured_profile: ResumeProfile;
  match_result: MatchResult;
  ats_result: AtsScoreResult;
  tailoring_report?: TailoringReport | null;
  page_count: number | null;
  edited_at: string | null;
  is_edited: boolean;
  warnings?: EditWarning[];
};
```

- [ ] **Step 5: Run tests and typecheck**

Run: `npx vitest run && npx tsc --noEmit`
Expected: PASS, no type errors (fix any existing fixture objects typed as `ResumeVersionDetail` by adding `page_count: null, edited_at: null, is_edited: false`).

- [ ] **Step 6: Commit**

```bash
git add frontend/src/lib/types.ts "frontend/src/app/api/resume-versions/[id]"
git commit -m "feat(frontend): version edit/reset/inline-preview proxy routes and types"
```

---

### Task 8: `versionProfile.ts` pure helpers

**Files:**
- Create: `frontend/src/lib/versionProfile.ts`
- Test: `frontend/src/lib/versionProfile.test.ts`

**Interfaces:**
- Consumes: `ResumeProfile`, `ExperienceEntry`, `OmittedItem` types.
- Produces:
  - `splitBullets(description: string | null): string[]`
  - `joinBullets(bullets: string[]): string | null`
  - `splitProject(project: string): { title: string; bullets: string[] }`
  - `joinProject(title: string, bullets: string[]): string`
  - `moveItem<T>(items: T[], index: number, delta: -1 | 1): T[]`
  - `removeItem<T>(items: T[], index: number): T[]`
  - `addBack(profile: ResumeProfile, item: OmittedItem): ResumeProfile`
  - `swapProject(profile: ResumeProfile, keptIndex: number, item: OmittedItem): ResumeProfile`
  - `fieldDomId(where: string): string` — `"field-" + where.replace(/[^a-zA-Z0-9]+/g, "-")`

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/lib/versionProfile.test.ts`:

```ts
import { describe, expect, it } from "vitest";

import type { OmittedItem, ResumeProfile } from "@/lib/types";
import {
  addBack, fieldDomId, joinBullets, joinProject, moveItem, removeItem, splitBullets, splitProject, swapProject,
} from "@/lib/versionProfile";

const profile = (): ResumeProfile => ({
  personal_information: { name: "Jane", email: null, phone: null },
  summary: "S",
  education: [],
  experience: [{ title: "Eng", company: "Acme", start_date: null, end_date: null, description: "One.\nTwo." }],
  projects: ["Chatbot\nBuilt bot.", "CLI\nWrote CLI."],
  skills: { programming: ["Python"], tools: [] },
  certifications: [],
  languages: [],
  achievements: [],
  key_skills: ["Python"],
});

const item = (over: Partial<OmittedItem>): OmittedItem => ({
  id: "x", kind: "project", title: "T", content: "T", score: 0, reason: "low_match", detail: "", ...over,
});

describe("bullets and projects", () => {
  it("round-trips the backend's newline format", () => {
    expect(splitBullets("One.\n\n• Two.")).toEqual(["One.", "Two."]);
    expect(joinBullets(splitBullets("One.\nTwo."))).toBe("One.\nTwo.");
    expect(joinBullets(["", "  "])).toBeNull();
    expect(splitProject("Title\nA.\nB.")).toEqual({ title: "Title", bullets: ["A.", "B."] });
    expect(joinProject("Title", [])).toBe("Title");
    expect(joinProject("Title", ["A."])).toBe("Title\nA.");
  });
});

describe("list ops", () => {
  it("moves and removes without mutating", () => {
    const list = ["a", "b", "c"];
    expect(moveItem(list, 0, 1)).toEqual(["b", "a", "c"]);
    expect(moveItem(list, 0, -1)).toEqual(["a", "b", "c"]);
    expect(removeItem(list, 1)).toEqual(["a", "c"]);
    expect(list).toEqual(["a", "b", "c"]);
  });
});

describe("addBack", () => {
  it("adds a project at the end", () => {
    const next = addBack(profile(), item({ kind: "project", content: "Recipe\nMade site." }));
    expect(next.projects.at(-1)).toBe("Recipe\nMade site.");
  });

  it("adds a bullet to its parent job", () => {
    const next = addBack(profile(), item({ kind: "experience_bullet", content: "Three.", parent: { kind: "experience", title: "Eng – Acme" } }));
    expect(next.experience[0].description).toBe("One.\nTwo.\nThree.");
  });

  it("adds a bullet to its parent project", () => {
    const next = addBack(profile(), item({ kind: "project_bullet", content: "Added API.", parent: { kind: "project", title: "Chatbot" } }));
    expect(next.projects[0]).toBe("Chatbot\nBuilt bot.\nAdded API.");
  });

  it("adds a skill to its category and a whole job", () => {
    const withSkill = addBack(profile(), item({ kind: "skill", content: "Docker", category: "tools" }));
    expect(withSkill.skills.tools).toEqual(["Docker"]);
    const entry = { title: "Barista", company: "Cafe", start_date: null, end_date: null, description: "Coffee." };
    expect(addBack(profile(), item({ kind: "experience", entry })).experience.at(-1)).toEqual(entry);
  });

  it("adds certifications, achievements, key skills", () => {
    const p = addBack(addBack(addBack(profile(),
      item({ kind: "certification", content: "AWS" })), item({ kind: "achievement", content: "Won" })), item({ kind: "key_skill", content: "NLP" }));
    expect(p.certifications).toEqual(["AWS"]);
    expect(p.achievements).toEqual(["Won"]);
    expect(p.key_skills).toEqual(["Python", "NLP"]);
  });

  it("falls back to the first job when the parent is gone", () => {
    const next = addBack(profile(), item({ kind: "experience_bullet", content: "X.", parent: { kind: "experience", title: "Gone" } }));
    expect(next.experience[0].description).toBe("One.\nTwo.\nX.");
  });
});

describe("swapProject", () => {
  it("replaces the chosen project in place", () => {
    const next = swapProject(profile(), 1, item({ kind: "project", content: "Recipe\nMade site." }));
    expect(next.projects).toEqual(["Chatbot\nBuilt bot.", "Recipe\nMade site."]);
  });
});

it("builds stable DOM ids from warning paths", () => {
  expect(fieldDomId("experience[0].bullets[2]")).toBe("field-experience-0-bullets-2-");
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npx vitest run src/lib/versionProfile.test.ts`
Expected: FAIL — module not found.

- [ ] **Step 3: Implement**

Create `frontend/src/lib/versionProfile.ts`:

```ts
import type { OmittedItem, ResumeProfile } from "@/lib/types";

// Mirrors backend/app/core/resume_text.py: descriptions and projects are
// newline-separated; a project's first line is its title.
const LEADING_BULLET = /^[•◦▪‣●○■\-*–—]+\s*/;

export function splitBullets(description: string | null | undefined): string[] {
  if (!description) return [];
  return description
    .split("\n")
    .map((line) => line.trim().replace(LEADING_BULLET, "").trim())
    .filter(Boolean);
}

export function joinBullets(bullets: string[]): string | null {
  const cleaned = bullets.map((b) => b.trim()).filter(Boolean);
  return cleaned.length ? cleaned.join("\n") : null;
}

export function splitProject(project: string): { title: string; bullets: string[] } {
  const newline = project.indexOf("\n");
  const title = (newline === -1 ? project : project.slice(0, newline)).trim().replace(LEADING_BULLET, "").trim();
  return { title, bullets: newline === -1 ? [] : splitBullets(project.slice(newline + 1)) };
}

export function joinProject(title: string, bullets: string[]): string {
  const body = joinBullets(bullets);
  return body ? `${title}\n${body}` : title;
}

export function moveItem<T>(items: T[], index: number, delta: -1 | 1): T[] {
  const target = index + delta;
  if (target < 0 || target >= items.length) return items.slice();
  const next = items.slice();
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

export function removeItem<T>(items: T[], index: number): T[] {
  return items.filter((_, i) => i !== index);
}

const heading = (title: string, company: string | null) => [title, company].filter(Boolean).join(" – ");

export function addBack(profile: ResumeProfile, item: OmittedItem): ResumeProfile {
  switch (item.kind) {
    case "project":
      return { ...profile, projects: [...profile.projects, item.content] };
    case "experience":
      return item.entry ? { ...profile, experience: [...profile.experience, item.entry] } : profile;
    case "experience_bullet": {
      if (!profile.experience.length) return profile;
      const found = profile.experience.findIndex((e) => heading(e.title, e.company) === item.parent?.title);
      const index = found === -1 ? 0 : found;
      const experience = profile.experience.map((e, i) =>
        i === index ? { ...e, description: joinBullets([...splitBullets(e.description), item.content]) } : e
      );
      return { ...profile, experience };
    }
    case "project_bullet": {
      const found = profile.projects.findIndex((p) => splitProject(p).title === item.parent?.title);
      if (found === -1) return { ...profile, projects: [...profile.projects, joinProject(item.parent?.title ?? "Project", [item.content])] };
      const projects = profile.projects.map((p, i) => {
        if (i !== found) return p;
        const { title, bullets } = splitProject(p);
        return joinProject(title, [...bullets, item.content]);
      });
      return { ...profile, projects };
    }
    case "skill": {
      const category = item.category ?? "tools";
      return { ...profile, skills: { ...profile.skills, [category]: [...(profile.skills[category] ?? []), item.content] } };
    }
    case "certification":
      return { ...profile, certifications: [...profile.certifications, item.content] };
    case "achievement":
      return { ...profile, achievements: [...profile.achievements, item.content] };
    case "key_skill":
      return { ...profile, key_skills: [...(profile.key_skills ?? []), item.content] };
  }
}

export function swapProject(profile: ResumeProfile, keptIndex: number, item: OmittedItem): ResumeProfile {
  return { ...profile, projects: profile.projects.map((p, i) => (i === keptIndex ? item.content : p)) };
}

export function fieldDomId(where: string): string {
  return "field-" + where.replace(/[^a-zA-Z0-9]+/g, "-");
}
```

- [ ] **Step 4: Run tests**

Run: `npx vitest run src/lib/versionProfile.test.ts && npx tsc --noEmit`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/versionProfile.ts frontend/src/lib/versionProfile.test.ts
git commit -m "feat(frontend): pure helpers for editing tailored version profiles"
```

---

### Task 9: Leaf components — bullets, chips, warnings, PDF pane

**Files:**
- Create: `frontend/src/components/resume-versions/BulletListEditor.tsx`
- Create: `frontend/src/components/resume-versions/ChipListEditor.tsx`
- Create: `frontend/src/components/resume-versions/WarningsList.tsx`
- Create: `frontend/src/components/resume-versions/PdfPreviewPane.tsx`
- Test: `frontend/src/components/resume-versions/BulletListEditor.test.tsx`, `ChipListEditor.test.tsx`

**Interfaces:**
- Consumes: `moveItem`, `removeItem`, `fieldDomId` (Task 8); `EditWarning` (Task 7); `Button`, `Input` from `@/components/ui`.
- Produces:
  - `BulletListEditor({ bullets, onChange, idPrefix, label }: { bullets: string[]; onChange: (next: string[]) => void; idPrefix: string; label: string })` — each textarea gets `id={fieldDomId(`${idPrefix}.bullets[${i}]`)}`; buttons labelled `Move bullet ${i+1} up/down`, `Delete bullet ${i+1}`; an "Add bullet" button.
  - `ChipListEditor({ items, onChange, idPrefix, label, placeholder }: { items: string[]; onChange: (next: string[]) => void; idPrefix: string; label: string; placeholder?: string })` — chip `id={fieldDomId(`${idPrefix}[${i}]`)}`, remove button `Remove ${item}`, text input + Enter/"Add" button adds a trimmed, case-insensitively de-duplicated value.
  - `WarningsList({ warnings }: { warnings: EditWarning[] })` — renders nothing when empty; each item is a button that scrolls `document.getElementById(fieldDomId(w.where))` into view and focuses it. Text: number warnings → `"${term}" in ${label(where)} isn't in your base resume — make sure you can back it up.`; term warnings same wording. `label(where)` turns `experience[1].bullets[2]` into `Work experience 2, bullet 3`, `projects[0].title` into `Project 1 title`, `summary` into `Summary`, `skills.tools[3]` into `Skills (tools)`, `key_skills[2]` into `Key skills`, `certifications[0]` into `Certification 1`, `achievements[1]` into `Achievement 2`.
  - `PdfPreviewPane({ versionId, stamp, updating }: { versionId: string; stamp: string; updating: boolean })` — `<iframe title="Resume PDF preview" src={`/api/resume-versions/${versionId}/pdf?inline=1&t=${encodeURIComponent(stamp)}`}>` filling the pane (A4 aspect, `min-h-[70vh]`), overlay "Updating preview…" when `updating`, and a visible fallback link `Download the PDF instead` under it.

- [ ] **Step 1: Load design skills**

Invoke `frontend-design`, `ui-ux-pro-max`, `web-design-guidelines` via the Skill tool. Follow their guidance within the existing app look (Tailwind tokens already used in `ResumeEditor.tsx`: `rounded-lg border border-border/60 p-4`, `text-muted-foreground`, `text-destructive`, amber for warnings).

- [ ] **Step 2: Write the failing component tests**

`frontend/src/components/resume-versions/BulletListEditor.test.tsx`:

```tsx
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { BulletListEditor } from "./BulletListEditor";

describe("BulletListEditor", () => {
  it("edits, reorders, deletes and adds bullets", () => {
    const onChange = vi.fn();
    render(<BulletListEditor bullets={["One.", "Two."]} onChange={onChange} idPrefix="experience[0]" label="Acme" />);
    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "Uno." } });
    expect(onChange).toHaveBeenLastCalledWith(["Uno.", "Two."]);
    fireEvent.click(screen.getByRole("button", { name: "Move bullet 2 up" }));
    expect(onChange).toHaveBeenLastCalledWith(["Two.", "One."]);
    fireEvent.click(screen.getByRole("button", { name: "Delete bullet 1" }));
    expect(onChange).toHaveBeenLastCalledWith(["Two."]);
    fireEvent.click(screen.getByRole("button", { name: /add bullet/i }));
    expect(onChange).toHaveBeenLastCalledWith(["One.", "Two.", ""]);
  });

  it("gives each bullet the warning-scroll id", () => {
    render(<BulletListEditor bullets={["One."]} onChange={() => {}} idPrefix="experience[0]" label="Acme" />);
    expect(document.getElementById("field-experience-0-bullets-0-")).not.toBeNull();
  });
});
```

`frontend/src/components/resume-versions/ChipListEditor.test.tsx`:

```tsx
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ChipListEditor } from "./ChipListEditor";

describe("ChipListEditor", () => {
  it("removes and adds de-duplicated chips", () => {
    const onChange = vi.fn();
    render(<ChipListEditor items={["Python", "Docker"]} onChange={onChange} idPrefix="key_skills" label="Key skills" />);
    fireEvent.click(screen.getByRole("button", { name: "Remove Python" }));
    expect(onChange).toHaveBeenLastCalledWith(["Docker"]);
    const input = screen.getByRole("textbox");
    fireEvent.change(input, { target: { value: " docker " } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onChange).toHaveBeenCalledTimes(1);
    fireEvent.change(input, { target: { value: "NLP" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onChange).toHaveBeenLastCalledWith(["Python", "Docker", "NLP"]);
  });
});
```

`@testing-library/react` is **not** installed yet (existing component tests only test pure functions). Install it first, using the package manager whose lockfile is in `frontend/` (npm: `npm install -D @testing-library/react @testing-library/dom`). Vitest already runs with `environment: "jsdom"`.

- [ ] **Step 3: Run to verify failure**

Run: `npx vitest run src/components/resume-versions`
Expected: FAIL — modules not found.

- [ ] **Step 4: Implement the four components**

`BulletListEditor.tsx`:

```tsx
"use client";

import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { fieldDomId, moveItem, removeItem } from "@/lib/versionProfile";

export function BulletListEditor({
  bullets, onChange, idPrefix, label,
}: { bullets: string[]; onChange: (next: string[]) => void; idPrefix: string; label: string }) {
  return (
    <div className="flex flex-col gap-2" role="group" aria-label={`${label} bullets`}>
      {bullets.map((bullet, i) => (
        <div key={i} className="flex items-start gap-1.5">
          <textarea
            id={fieldDomId(`${idPrefix}.bullets[${i}]`)}
            aria-label={`${label} bullet ${i + 1}`}
            className="min-h-14 flex-1 rounded-md border border-input bg-background px-3 py-2 text-sm"
            value={bullet}
            onChange={(e) => onChange(bullets.map((b, j) => (j === i ? e.target.value : b)))}
          />
          <div className="flex flex-col">
            <Button variant="ghost" size="icon" aria-label={`Move bullet ${i + 1} up`} disabled={i === 0}
              onClick={() => onChange(moveItem(bullets, i, -1))}>
              <ArrowUp className="h-4 w-4" />
            </Button>
            <Button variant="ghost" size="icon" aria-label={`Move bullet ${i + 1} down`} disabled={i === bullets.length - 1}
              onClick={() => onChange(moveItem(bullets, i, 1))}>
              <ArrowDown className="h-4 w-4" />
            </Button>
          </div>
          <Button variant="ghost" size="icon" className="text-destructive" aria-label={`Delete bullet ${i + 1}`}
            onClick={() => onChange(removeItem(bullets, i))}>
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      ))}
      <Button variant="outline" size="sm" className="w-fit" onClick={() => onChange([...bullets, ""])}>
        <Plus className="h-4 w-4" /> Add bullet
      </Button>
    </div>
  );
}
```

`ChipListEditor.tsx`:

```tsx
"use client";

import { Plus, X } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { fieldDomId, removeItem } from "@/lib/versionProfile";

export function ChipListEditor({
  items, onChange, idPrefix, label, placeholder,
}: { items: string[]; onChange: (next: string[]) => void; idPrefix: string; label: string; placeholder?: string }) {
  const [draft, setDraft] = useState("");

  function add() {
    const value = draft.trim();
    if (!value || items.some((i) => i.toLowerCase() === value.toLowerCase())) {
      setDraft("");
      return;
    }
    onChange([...items, value]);
    setDraft("");
  }

  return (
    <div className="flex flex-col gap-2">
      <ul className="flex flex-wrap gap-1.5" aria-label={label}>
        {items.map((item, i) => (
          <li key={`${item}-${i}`} id={fieldDomId(`${idPrefix}[${i}]`)} tabIndex={-1}
            className="inline-flex items-center gap-1 rounded-full border border-border/60 py-0.5 pl-2.5 pr-1 text-xs">
            {item}
            <button type="button" aria-label={`Remove ${item}`} onClick={() => onChange(removeItem(items, i))}
              className="rounded-full p-0.5 text-muted-foreground hover:text-destructive focus-visible:outline-2 focus-visible:outline-primary">
              <X className="h-3 w-3" />
            </button>
          </li>
        ))}
      </ul>
      <div className="flex gap-2">
        <Input
          aria-label={`Add to ${label}`}
          placeholder={placeholder ?? "Add and press Enter"}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              add();
            }
          }}
          className="h-8 max-w-xs text-sm"
        />
        <Button variant="outline" size="sm" onClick={add}>
          <Plus className="h-4 w-4" /> Add
        </Button>
      </div>
    </div>
  );
}
```

`WarningsList.tsx`:

```tsx
"use client";

import { AlertTriangle } from "lucide-react";

import type { EditWarning } from "@/lib/types";
import { fieldDomId } from "@/lib/versionProfile";

export function warningLabel(where: string): string {
  const n = (s: string) => Number(s) + 1;
  let m = where.match(/^experience\[(\d+)\]\.bullets\[(\d+)\]$/);
  if (m) return `Work experience ${n(m[1])}, bullet ${n(m[2])}`;
  m = where.match(/^experience\[(\d+)\]\.title$/);
  if (m) return `Work experience ${n(m[1])} title`;
  m = where.match(/^projects\[(\d+)\]\.bullets\[(\d+)\]$/);
  if (m) return `Project ${n(m[1])}, bullet ${n(m[2])}`;
  m = where.match(/^projects\[(\d+)\]\.title$/);
  if (m) return `Project ${n(m[1])} title`;
  m = where.match(/^skills\.(\w+)\[\d+\]$/);
  if (m) return `Skills (${m[1].replace("_", " ")})`;
  if (where.startsWith("key_skills")) return "Key skills";
  m = where.match(/^certifications\[(\d+)\]$/);
  if (m) return `Certification ${n(m[1])}`;
  m = where.match(/^achievements\[(\d+)\]$/);
  if (m) return `Achievement ${n(m[1])}`;
  return "Summary";
}

export function WarningsList({ warnings }: { warnings: EditWarning[] }) {
  if (!warnings.length) return null;
  return (
    <section aria-label="Check before you send" className="rounded-lg border border-amber-500/40 bg-amber-500/5 p-4">
      <p className="mb-2 flex items-center gap-2 text-sm font-medium text-amber-700 dark:text-amber-300">
        <AlertTriangle className="h-4 w-4" /> Not in your base resume — make sure you can back these up in an interview
      </p>
      <ul className="flex flex-col gap-1">
        {warnings.map((w) => (
          <li key={`${w.where}-${w.term}`}>
            <button
              type="button"
              className="text-left text-sm text-amber-800 underline-offset-2 hover:underline dark:text-amber-200"
              onClick={() => {
                const el = document.getElementById(fieldDomId(w.where));
                el?.scrollIntoView({ behavior: "smooth", block: "center" });
                el?.focus();
              }}
            >
              &ldquo;{w.term}&rdquo; in {warningLabel(w.where)}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
```

`PdfPreviewPane.tsx`:

```tsx
export function PdfPreviewPane({ versionId, stamp, updating }: { versionId: string; stamp: string; updating: boolean }) {
  const src = `/api/resume-versions/${versionId}/pdf?inline=1&t=${encodeURIComponent(stamp)}`;
  return (
    <div className="flex flex-col gap-2">
      <div className="relative overflow-hidden rounded-lg border border-border/60 bg-muted/30">
        <iframe key={src} title="Resume PDF preview" src={src} className="aspect-[1/1.414] min-h-[70vh] w-full" />
        {updating && (
          <div className="absolute inset-0 flex items-center justify-center bg-background/70 text-sm" role="status">
            Updating preview…
          </div>
        )}
      </div>
      <a href={`/api/resume-versions/${versionId}/pdf`} className="text-xs text-muted-foreground underline">
        Preview not showing? Download the PDF instead
      </a>
    </div>
  );
}
```

Add a unit test for `warningLabel` in `ChipListEditor.test.tsx`'s sibling file `WarningsList.test.tsx`:

```tsx
import { describe, expect, it } from "vitest";

import { warningLabel } from "./WarningsList";

describe("warningLabel", () => {
  it("names fields the way the page labels them", () => {
    expect(warningLabel("experience[1].bullets[2]")).toBe("Work experience 2, bullet 3");
    expect(warningLabel("projects[0].title")).toBe("Project 1 title");
    expect(warningLabel("skills.ai_ml[3]")).toBe("Skills (ai ml)");
    expect(warningLabel("summary")).toBe("Summary");
  });
});
```

- [ ] **Step 5: Run tests, types, lint**

Run: `npx vitest run src/components/resume-versions && npx tsc --noEmit && npx eslint src/components/resume-versions`
Expected: PASS / clean. (If `Button` has no `size="icon"` variant, check `components/ui/button.tsx` and use the nearest existing small size.)

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/resume-versions frontend/package.json frontend/package-lock.json
git commit -m "feat(frontend): bullet, chip, warning and PDF preview components for version review"
```

---

### Task 10: `OmittedItemsPanel`

**Files:**
- Create: `frontend/src/components/resume-versions/OmittedItemsPanel.tsx`
- Test: `frontend/src/components/resume-versions/OmittedItemsPanel.test.tsx`

**Interfaces:**
- Consumes: `OmittedItem`, `splitProject`.
- Produces: `OmittedItemsPanel({ items, projectTitles, onAddBack, onSwap }: { items: OmittedItem[]; projectTitles: string[]; onAddBack: (item: OmittedItem) => void; onSwap: (keptIndex: number, item: OmittedItem) => void })`.
  - Groups: Projects, Work experience, Bullets, Skills & keywords, Certifications & achievements (only non-empty groups).
  - Reason text: `low_match` → `Low match — ${detail}`; `budget` → capitalised `detail`; `fit` → `Dropped to fit 2 pages`; `removed_by_you` → `Removed by you`.
  - Each item: title (bullets show `content`; bullet items also show `in ${parent.title}`), reason text, **Add back** button (`aria-label={`Add back ${title}`}`); project items also a `<select aria-label={`Swap ${title} with`}>` of `projectTitles` — choosing one calls `onSwap(index, item)`.
  - Empty list → `Nothing was left out of this version.`

- [ ] **Step 1: Write the failing test**

```tsx
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { OmittedItem } from "@/lib/types";
import { OmittedItemsPanel } from "./OmittedItemsPanel";

const project: OmittedItem = {
  id: "p1", kind: "project", title: "Recipe site", content: "Recipe site\nMade site.", score: 0,
  reason: "low_match", detail: "matches 0 of 14 job keywords",
};
const bullet: OmittedItem = {
  id: "b1", kind: "experience_bullet", title: "Ran standups.", content: "Ran standups.", score: 0,
  reason: "fit", detail: "dropped to fit 2 pages", parent: { kind: "experience", title: "Eng – Acme" },
};

describe("OmittedItemsPanel", () => {
  it("shows reasons and adds items back", () => {
    const onAddBack = vi.fn();
    render(<OmittedItemsPanel items={[project, bullet]} projectTitles={["Chatbot"]} onAddBack={onAddBack} onSwap={() => {}} />);
    expect(screen.getByText("Low match — matches 0 of 14 job keywords")).toBeTruthy();
    expect(screen.getByText("Dropped to fit 2 pages")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Add back Recipe site" }));
    expect(onAddBack).toHaveBeenCalledWith(project);
  });

  it("swaps a project with a chosen kept project", () => {
    const onSwap = vi.fn();
    render(<OmittedItemsPanel items={[project]} projectTitles={["Chatbot", "CLI"]} onAddBack={() => {}} onSwap={onSwap} />);
    fireEvent.change(screen.getByRole("combobox", { name: "Swap Recipe site with" }), { target: { value: "1" } });
    expect(onSwap).toHaveBeenCalledWith(1, project);
  });

  it("says when nothing was left out", () => {
    render(<OmittedItemsPanel items={[]} projectTitles={[]} onAddBack={() => {}} onSwap={() => {}} />);
    expect(screen.getByText("Nothing was left out of this version.")).toBeTruthy();
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `npx vitest run src/components/resume-versions/OmittedItemsPanel.test.tsx`
Expected: FAIL — module not found.

- [ ] **Step 3: Implement**

```tsx
"use client";

import { Plus } from "lucide-react";

import { Button } from "@/components/ui/button";
import type { OmittedItem } from "@/lib/types";

const GROUPS: { label: string; kinds: OmittedItem["kind"][] }[] = [
  { label: "Projects", kinds: ["project"] },
  { label: "Work experience", kinds: ["experience"] },
  { label: "Bullets", kinds: ["experience_bullet", "project_bullet"] },
  { label: "Skills & keywords", kinds: ["skill", "key_skill"] },
  { label: "Certifications & achievements", kinds: ["certification", "achievement"] },
];

export function reasonText(item: OmittedItem): string {
  switch (item.reason) {
    case "low_match":
      return `Low match — ${item.detail}`;
    case "fit":
      return "Dropped to fit 2 pages";
    case "removed_by_you":
      return "Removed by you";
    default:
      return item.detail.charAt(0).toUpperCase() + item.detail.slice(1);
  }
}

export function OmittedItemsPanel({
  items, projectTitles, onAddBack, onSwap,
}: {
  items: OmittedItem[];
  projectTitles: string[];
  onAddBack: (item: OmittedItem) => void;
  onSwap: (keptIndex: number, item: OmittedItem) => void;
}) {
  if (!items.length) return <p className="text-sm text-muted-foreground">Nothing was left out of this version.</p>;
  return (
    <div className="flex flex-col gap-5">
      {GROUPS.map(({ label, kinds }) => {
        const group = items.filter((i) => kinds.includes(i.kind));
        if (!group.length) return null;
        return (
          <div key={label} className="flex flex-col gap-2">
            <h3 className="text-sm font-medium">{label}</h3>
            <ul className="flex flex-col gap-2">
              {group.map((item) => (
                <li key={item.id} className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-dashed border-border/70 p-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm">{item.kind.endsWith("_bullet") ? item.content : item.title}</p>
                    {item.parent && <p className="text-xs text-muted-foreground">in {item.parent.title}</p>}
                    <p className="text-xs text-muted-foreground">{reasonText(item)}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    {item.kind === "project" && projectTitles.length > 0 && (
                      <select
                        aria-label={`Swap ${item.title} with`}
                        defaultValue=""
                        onChange={(e) => e.target.value !== "" && onSwap(Number(e.target.value), item)}
                        className="h-8 rounded-md border border-border bg-background px-2 text-xs"
                      >
                        <option value="" disabled>Swap with…</option>
                        {projectTitles.map((t, i) => (
                          <option key={`${t}-${i}`} value={i}>{t}</option>
                        ))}
                      </select>
                    )}
                    <Button variant="outline" size="sm" aria-label={`Add back ${item.title}`} onClick={() => onAddBack(item)}>
                      <Plus className="h-4 w-4" /> Add back
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </div>
  );
}
```

- [ ] **Step 4: Run tests, types, lint**

Run: `npx vitest run src/components/resume-versions && npx tsc --noEmit && npx eslint src/components/resume-versions`
Expected: PASS / clean.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/resume-versions/OmittedItemsPanel.tsx frontend/src/components/resume-versions/OmittedItemsPanel.test.tsx
git commit -m "feat(frontend): left-out items panel with add back and swap"
```

---

### Task 11: `VersionReview`, the page, and entry links

**Files:**
- Create: `frontend/src/components/resume-versions/VersionReview.tsx`
- Create: `frontend/src/app/(app)/resume-versions/[id]/page.tsx`
- Modify: `frontend/src/components/job-descriptions/TailoredVersionsPanel.tsx`

**Interfaces:**
- Consumes: everything from Tasks 7–10; `ResumeVersionDetail`; `SKILL_CATEGORIES` labels (reuse the list in `components/resume/ResumeEditor.tsx` — export it from there as `SKILL_CATEGORIES` and import it, rather than duplicating).
- Produces: `VersionReview({ initial }: { initial: ResumeVersionDetail })`; route `/resume-versions/[id]`.

- [ ] **Step 1: Read the Next.js docs for this version**

Read `frontend/node_modules/next/dist/docs/` sections on dynamic route segments, `notFound()`, and client/server component boundaries. Confirm the `params: Promise<{ id: string }>` pattern used in `app/(app)/jobs/[id]/page.tsx` is still current.

- [ ] **Step 2: Load design skills**

Invoke `frontend-design`, `ui-ux-pro-max`, `web-design-guidelines`, and `dataviz` (for the score stat tiles in the header) via the Skill tool.

- [ ] **Step 3: Page (server component)**

Create `frontend/src/app/(app)/resume-versions/[id]/page.tsx`:

```tsx
import { notFound } from "next/navigation";

import { VersionReview } from "@/components/resume-versions/VersionReview";
import { serverGet } from "@/lib/api";
import type { ResumeVersionDetail } from "@/lib/types";

export default async function ResumeVersionReviewPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { status, body } = await serverGet<ResumeVersionDetail>(`/api/resume-versions/${id}`);
  if (status === 404 || !body.data) notFound();
  return <VersionReview initial={body.data} />;
}
```

- [ ] **Step 4: `VersionReview` (client component)**

Create `frontend/src/components/resume-versions/VersionReview.tsx`. Required behaviour (all of it — the E2E in Task 12 checks it):

```tsx
"use client";

import { ArrowDown, ArrowLeft, ArrowUp, Download, RotateCcw, Save, Trash2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { BulletListEditor } from "@/components/resume-versions/BulletListEditor";
import { ChipListEditor } from "@/components/resume-versions/ChipListEditor";
import { OmittedItemsPanel } from "@/components/resume-versions/OmittedItemsPanel";
import { PdfPreviewPane } from "@/components/resume-versions/PdfPreviewPane";
import { WarningsList } from "@/components/resume-versions/WarningsList";
import { SKILL_CATEGORIES } from "@/components/resume/ResumeEditor";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { EditWarning, OmittedItem, ResumeProfile, ResumeVersionDetail } from "@/lib/types";
import {
  addBack, fieldDomId, joinBullets, joinProject, moveItem, removeItem, splitBullets, splitProject, swapProject,
} from "@/lib/versionProfile";

type Status = "idle" | "saving" | "resetting" | "error";

export function VersionReview({ initial }: { initial: ResumeVersionDetail }) {
  const [version, setVersion] = useState(initial);
  const [profile, setProfile] = useState<ResumeProfile>(initial.structured_profile);
  const [warnings, setWarnings] = useState<EditWarning[]>(initial.warnings ?? []);
  const [status, setStatus] = useState<Status>("idle");
  const [error, setError] = useState<string | null>(null);
  const [confirmReset, setConfirmReset] = useState(false);
  const [confirmLeave, setConfirmLeave] = useState<string | null>(null);
  const [tab, setTab] = useState<"edit" | "preview">("edit");

  const dirty = useMemo(() => JSON.stringify(profile) !== JSON.stringify(version.structured_profile), [profile, version]);
  const omitted: OmittedItem[] = version.tailoring_report?.selection?.omitted ?? [];
  const stamp = version.edited_at ?? version.created_at;
  const busy = status === "saving" || status === "resetting";

  useEffect(() => {
    if (!dirty) return;
    const handler = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty]);

  function accept(next: ResumeVersionDetail & { warnings?: EditWarning[] }) {
    setVersion(next);
    setProfile(next.structured_profile);
    setWarnings(next.warnings ?? []);
    setStatus("idle");
  }

  async function save() {
    setStatus("saving");
    setError(null);
    try {
      const res = await fetch(`/api/resume-versions/${version.id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ structured_profile: profile }),
      });
      const body = await res.json().catch(() => null);
      if (!res.ok || !body?.data) {
        setError(body?.error?.message ?? "Couldn't save — your edits are still here, try again");
        setStatus("error");
        return;
      }
      accept(body.data);
    } catch {
      setError("Couldn't reach the server — your edits are still here, try again");
      setStatus("error");
    }
  }

  async function reset() {
    setStatus("resetting");
    setError(null);
    setConfirmReset(false);
    const res = await fetch(`/api/resume-versions/${version.id}/reset`, { method: "POST" });
    const body = await res.json().catch(() => null);
    if (!res.ok || !body?.data) {
      setError(body?.error?.message ?? "Couldn't reset — try again");
      setStatus("error");
      return;
    }
    accept(body.data);
  }

  // ...editor sections below
}
```

Complete the component with these sections, in order, inside a layout of `grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]` (editor left, `lg:sticky lg:top-20 lg:self-start` preview right; below `lg` show `Edit | Preview` tab buttons and render only the active pane):

1. **Header** (`sticky top-0 z-10 bg-background/95 backdrop-blur border-b`): back link `← Back to job` → `/job-descriptions/${version.job_description_id}` (if `dirty`, clicking sets `confirmLeave` to the href and shows an inline "You have unsaved changes — Leave without saving / Stay" bar instead of navigating); title `${version.job_title} — v${version.version_number}`; stat tiles `Match ${version.match_result.overall_score}%`, `ATS ${version.ats_result.score}/100`, pages (`page_count`; `> 2` renders amber text `3 pages — over the 2-page target, remove something`; `null` renders nothing); buttons: **Reset to generated** (only if `version.is_edited`; click → inline confirm "Undo all your edits? Yes, reset / Cancel"), **Save changes** (`disabled={!dirty || busy}`; shows a dot `aria-label="Unsaved changes"` when dirty; text "Saving…" while saving), **Download PDF** (`<a href=/api/resume-versions/${id}/pdf>`; if `dirty`, render as a button that shows inline "Save first so the download includes your edits" instead). On mobile the Save/Download buttons live in a `fixed inset-x-0 bottom-0` bar with `px-4`.
2. `error` → `<p role="alert" className="text-sm text-destructive">`.
3. `<WarningsList warnings={warnings} />`.
4. **Summary** — textarea `id={fieldDomId("summary")}`.
5. **Key skills** — `ChipListEditor idPrefix="key_skills"` over `profile.key_skills ?? []`.
6. **Work experience** — per entry card: inputs Title (`id={fieldDomId(`experience[${i}].title`)}`), Company, Start, End; `BulletListEditor idPrefix={`experience[${i}]`}` over `splitBullets(entry.description)` writing back with `joinBullets`; "Remove job" button (`aria-label={`Remove ${title}`}`); ↑/↓ reorder buttons (`moveItem`).
7. **Projects** — per project card: title input (`id={fieldDomId(`projects[${i}].title`)}`), `BulletListEditor idPrefix={`projects[${i}]`}`, ↑/↓, "Remove project" (`aria-label={`Remove project ${title}`}`); writes back with `joinProject`.
8. **Skills** — one `ChipListEditor` per `SKILL_CATEGORIES` entry, `idPrefix={`skills.${key}`}`.
9. **Education** — degree / institution / dates inputs per entry (no add/remove — education is always kept).
10. **Certifications**, **Achievements**, **Languages** — `ChipListEditor` each (`idPrefix` `certifications`, `achievements`, `languages`).
11. **Left out of this version** — `<OmittedItemsPanel items={omitted} projectTitles={profile.projects.map((p) => splitProject(p).title)} onAddBack={(item) => setProfile((p) => addBack(p, item))} onSwap={(i, item) => setProfile((p) => swapProject(p, i, item))} />` with a note: "Adding things back may push the resume past 2 pages — check the page count after saving."
12. Right pane: `<PdfPreviewPane versionId={version.id} stamp={stamp} updating={busy} />`.

Every icon-only button has an `aria-label`. After deleting an item, focus moves to the section heading (`tabIndex={-1}` on each `<h2>`, `ref`-focus after the state update).

In `frontend/src/components/resume/ResumeEditor.tsx` change `const SKILL_CATEGORIES` to `export const SKILL_CATEGORIES` (no other change).

- [ ] **Step 5: Entry links**

In `frontend/src/components/job-descriptions/TailoredVersionsPanel.tsx`:
- In each version row's action group, before "Download PDF", add:
  ```tsx
  <Button variant="ghost" size="sm" asChild>
    <a href={`/resume-versions/${version.id}`}>Review &amp; edit</a>
  </Button>
  ```
- Under the Tailor button area, when `latest` is set, render a primary call-to-action:
  ```tsx
  {latest && (
    <Button size="sm" asChild className="w-fit">
      <a href={`/resume-versions/${latest.id}`}>Review &amp; edit v{latest.version_number} before downloading</a>
    </Button>
  )}
  ```

- [ ] **Step 6: Types, lint, unit tests, build**

Run (from `frontend/`): `npx tsc --noEmit && npx eslint src && npx vitest run && npx next build`
Expected: all clean; build succeeds (the E2E suite uses `next build`, so a build failure blocks Task 12).

- [ ] **Step 7: Manual check in the browser**

Start the app the way the E2E config does (or reuse `npx playwright test --ui` against the fake providers), open a tailored version's Review page, and verify: editing then Save refreshes the iframe; Reset appears only after a save; 3-page warning shows after adding many items back; layout has no horizontal scroll at 375px width. Use the `run` skill if unsure how to launch.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/components/resume-versions/VersionReview.tsx "frontend/src/app/(app)/resume-versions/[id]/page.tsx" frontend/src/components/job-descriptions/TailoredVersionsPanel.tsx frontend/src/components/resume/ResumeEditor.tsx
git commit -m "feat(frontend): review and edit page for tailored resume versions"
```

---

### Task 12: End-to-end test and final verification

**Files:**
- Create: `frontend/e2e/resume-review.spec.ts`

**Interfaces:**
- Consumes: the running app via Playwright's `webServer` (fake providers: `backend/app/core/fake_providers.py` JD analysis = Python/SQL/FastAPI).

- [ ] **Step 1: Write the E2E test**

Create `frontend/e2e/resume-review.spec.ts` (fixture resume `resume-no-sql.txt` from the earlier fix — SQL missing, so "SQL" is a job keyword not in the base resume and triggers a warning):

```ts
import path from "node:path";

import { expect, test } from "@playwright/test";

const JD_TITLE = "E2E Review Python Engineer";

test("review a tailored version: edit, warn, save, reset, download", async ({ page }) => {
  // All specs share one E2E user (auth.setup.ts); an earlier spec may have
  // uploaded resume.txt (which HAS SQL). Replace it with the no-SQL resume.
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
  await page.locator("#jd-text").fill("Senior Python Engineer. Must have Python and SQL. FastAPI is a plus.");
  await page.getByRole("button", { name: "Save job description" }).click();
  await page.getByRole("link", { name: JD_TITLE }).click();
  await page.getByRole("button", { name: "Tailor Resume" }).click();
  await page.getByRole("link", { name: /Review & edit v1 before downloading/ }).click();
  await expect(page).toHaveURL(/\/resume-versions\/.+/);

  const frame = page.locator('iframe[title="Resume PDF preview"]');
  const srcBefore = await frame.getAttribute("src");

  // delete a bullet and add an unbacked keyword
  await page.getByRole("button", { name: "Delete bullet 1" }).first().click();
  const firstBullet = page.getByRole("textbox", { name: /bullet 1$/ }).first();
  await firstBullet.fill("Built REST APIs in Python backed by SQL databases.");
  await expect(page.getByLabel("Unsaved changes")).toBeVisible();
  await page.getByRole("button", { name: "Save changes" }).click();

  await expect(page.getByText(/“SQL” in Work experience 1, bullet 1/)).toBeVisible({ timeout: 15_000 });
  await expect.poll(async () => frame.getAttribute("src")).not.toBe(srcBefore);
  await expect(page.getByRole("button", { name: /Reset to generated/ })).toBeVisible();

  // the deleted bullet is offered back
  await expect(page.getByText("Removed by you").first()).toBeVisible();

  await page.getByRole("button", { name: /Reset to generated/ }).click();
  await page.getByRole("button", { name: "Yes, reset" }).click();
  await expect(page.getByRole("button", { name: /Reset to generated/ })).toBeHidden({ timeout: 15_000 });

  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: /Download PDF/ }).first().click();
  expect((await download).suggestedFilename()).toMatch(/\.pdf$/);
});
```

Adjust selectors only if the Task 11 labels differ — the labels in Task 11 are the contract, prefer fixing the component to match them.

- [ ] **Step 2: Run the E2E suite**

Run (from `frontend/`, Git Bash): `PATH="$(cd ../backend && pwd)/venv/Scripts:$PATH" npx playwright test`
Expected: all specs PASS, including the new one and the existing `resume-tailor.spec.ts` (which must still see "I have this" for SQL).

- [ ] **Step 3: Full verification**

Run:
- `cd backend && venv/Scripts/python -m pytest -q` → all pass
- `cd frontend && npx tsc --noEmit && npx eslint src && npx vitest run` → clean
Record the counts in the final commit message.

- [ ] **Step 4: Commit**

```bash
git add frontend/e2e/resume-review.spec.ts
git commit -m "test(e2e): review, edit, reset and download a tailored version"
```

- [ ] **Step 5: Finish the branch**

Use superpowers:finishing-a-development-branch to merge into `master` (no remote exists; fast-forward merge locally, as previous features did).
