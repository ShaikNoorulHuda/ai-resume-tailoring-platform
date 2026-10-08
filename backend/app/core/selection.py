"""Master-resume selection: which parts of the candidate's resume go into a
tailored version for one job.

Deterministic — no model call. Every item is scored by the job keywords it
contains (required skills count double); budgets then keep the best items.
Selection only ever removes source content, never adds or rewrites any, so
the evidence referee's guarantees are unaffected. Everything left out is
recorded (with its full text) so the review page can add it back.
"""

from __future__ import annotations

import copy
import math
import uuid
from dataclasses import dataclass, field
from typing import Callable

from app.core.keywords import _segment_stems, job_keywords, keyword_present
from app.core.resume_text import (
    entry_context,
    entry_evidence,
    experience_bullets,
    join_bullets,
    join_project,
    project_parts,
    split_bullets,
    split_project,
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

    tiers = [tier(skill) for _, skill in flat]
    ranked = sorted(range(len(flat)), key=lambda k: (tiers[k], k))[:MAX_SKILLS]
    keep = set(ranked)
    details = {
        0: f"asked for by this job, but only {MAX_SKILLS} skills fit",
        1: f"used in the kept experience, but only {MAX_SKILLS} skills fit",
        2: "not asked for by this job",
    }
    out: dict[str, list[str]] = {cat: [] for cat in source}
    for k, (cat, skill) in enumerate(flat):
        if k in keep:
            out[cat].append(skill)
        else:
            omitted.append(omitted_item(
                "skill", title=skill, content=skill, score=match_text(skill, weights)[0], reason="budget",
                detail=details[tiers[k]], category=cat,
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


def _fit_candidates(
    profile: dict, weights: dict[str, float], score: Callable[[str], float] | None = None
) -> list[tuple[int, float, str, int, int]]:
    """Every droppable item as (priority, score, kind, i, j); lower priority
    drops first, then lower score, then later position. `score` may be a
    memoised `match_text(text, weights)[0]`."""
    score = score or (lambda text: match_text(text, weights)[0])
    out: list[tuple[int, float, str, int, int]] = []
    projects = profile.get("projects") or []
    for i, project in enumerate(projects):
        title, bullets = split_project(project)
        for j in range(_PROJECT_KEEP_BULLETS, len(bullets)):
            out.append((1, score(bullets[j]), "project_bullet", i, j))
        if len(projects) > MIN_PROJECTS:
            out.append((2, score(project), "project", i, -1))
    for i, entry in enumerate(profile.get("experience") or []):
        bullets = split_bullets(entry.get("description"))
        entry_score = score(" ".join([_heading(entry), *bullets])) + _RECENCY_BONUS.get(i, 0.0)
        relevant = entry_score >= RELEVANT_JOB_MIN_SCORE
        keep = _RELEVANT_JOB_KEEP_BULLETS if relevant else _IRRELEVANT_JOB_KEEP_BULLETS
        for j in range(keep, len(bullets)):
            out.append((4 if relevant else 3, score(bullets[j]), "experience_bullet", i, j))
    for c, (category, values) in enumerate((profile.get("skills") or {}).items()):
        for j, skill in enumerate(values or []):
            if score(skill) == 0:
                out.append((5, 0.0, "skill", c, j))
    # Last resort for heavy masters: certifications and achievements beyond
    # the best-matching one of each (ties: the earliest stays).
    for key, kind in (("certifications", "certification"), ("achievements", "achievement")):
        items = profile.get(key) or []
        if len(items) > 1:
            scores = [score(item if isinstance(item, str) else "") for item in items]
            best = _top_indices(scores, 1)[0]
            out.extend((6, scores[j], kind, -1, j) for j in range(len(items)) if j != best)
    return out


def _next_drop(candidates: list[tuple[int, float, str, int, int]]) -> tuple[str, int, int]:
    _, _, kind, i, j = min(candidates, key=lambda c: (c[0], c[1], -c[3], -c[4]))
    return kind, i, j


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
    if kind in ("certification", "achievement"):
        text = profile[f"{kind}s"].pop(j)
        return omitted_item(kind, title=text, content=text, score=0.0, reason="fit", detail=detail)
    category = list(profile["skills"].keys())[i]
    skill = profile["skills"][category].pop(j)
    return omitted_item("skill", title=skill, content=skill, score=0.0, reason="fit", detail=detail, category=category)


def _drop_sequence(profile: dict, weights: dict[str, float]) -> tuple[list[dict], list[dict]]:
    """Every state that dropping one item at a time passes through, with
    nothing rendered (the drop order never depends on a render):
    states[k] is the profile after the first k drops and records[k - 1] the
    k-th drop's omitted record. The last state has nothing droppable left."""
    scores: dict[str, float] = {}

    def score(text: str) -> float:
        if text not in scores:
            scores[text] = match_text(text, weights)[0]
        return scores[text]

    current = copy.deepcopy(profile)
    states = [copy.deepcopy(current)]
    records: list[dict] = []
    while candidates := _fit_candidates(current, weights, score):
        records.append(_drop(current, *_next_drop(candidates)))
        states.append(copy.deepcopy(current))
    return states, records


# Rough page geometry at the 10.5pt floor. Only used to guess which state to
# probe next; every decision is made on a real layout of that state.
_LINES_PER_PAGE = 54.0
_CHARS_PER_LINE = 95.0


def _freed_lines(record: dict) -> float:
    content = record.get("content") or ""
    if record["kind"] == "skill":
        return (len(content) + 2) / _CHARS_PER_LINE
    if record["kind"] == "project":
        _, bullets = split_project(content)
        return 1.5 + sum(math.ceil(len(b) / _CHARS_PER_LINE) for b in bullets)
    return max(1.0, math.ceil(len(content) / _CHARS_PER_LINE))


def _first_reaching(freed: list[float], target: float, lo: int, hi: int) -> int:
    """Smallest k in (lo, hi] with freed[k] >= target (hi if none)."""
    return next((k for k in range(lo + 1, hi + 1) if freed[k] >= target), hi)


def _smallest_fitting(
    n: int, probe: Callable[[int], tuple[int, float]], filled_at_0: float, freed: list[float], budget: int
) -> int | None:
    """Smallest k whose state fits two pages (state 0 is known to overflow),
    in at most `budget` probes. Keeps a bracket lo (overflows) < hi (fits):
    until something fits, each guess reaches past the estimated overflow
    (twice as far after each undershoot); after that it interpolates
    between the bracket ends on "pages filled", with a plain bisection
    whenever a guess failed to halve the bracket, so the probe count stays
    logarithmic.

    Returns hi once hi - 1 was probed and overflows — the smallest fitting
    prefix when page count only falls as items are dropped. If it does not
    (a layout quirk), the result is still a state that fits whose
    one-fewer-drop state overflows. None if even state n overflows. If the
    budget runs out first, the best fitting state found so far (may keep
    one or two items fewer than necessary), or None if none fitted yet."""
    lo, f_lo = 0, filled_at_0
    hi: int | None = None
    f_hi = 0.0
    reach = 1.15  # aim slightly past the estimate so the first guess tends to fit
    bisect_next = False
    for _ in range(budget):
        if hi is not None and hi - lo <= 1:
            return hi
        if hi is None and lo >= n:
            return None
        if hi is None:
            guess = _first_reaching(freed, freed[lo] + (f_lo - 2.0) * _LINES_PER_PAGE * reach + 1.0, lo, n)
            reach *= 2
        elif bisect_next or f_lo <= f_hi:
            guess = (lo + hi) // 2
        else:
            share = (f_lo - 2.0) / (f_lo - f_hi)
            guess = _first_reaching(freed, freed[lo] + share * (freed[hi] - freed[lo]), lo, hi)
        guess = min(max(guess, lo + 1), n if hi is None else hi - 1)
        width = None if hi is None else hi - lo
        pages, filled = probe(guess)
        if pages <= 2:
            hi, f_hi = guess, filled
        else:
            lo, f_lo = guess, filled
        bisect_next = width is not None and not bisect_next and (hi - lo) * 2 > width
    return hi


def fit_to_two_pages(
    profile: dict,
    jd_analysis: dict,
    render: Callable[[dict], tuple[bytes, int]],
    *,
    measure: Callable[[dict], tuple[int, float]] | None = None,
) -> FitResult:
    """Drops the least valuable droppable items until the resume fits two
    pages. Never removes a job, education, the summary, a project below
    MIN_PROJECTS, or the last certification/achievement (those two are
    only trimmed once everything else droppable is gone).

    Same result as dropping one item, rendering and repeating — the
    smallest prefix of that drop order that fits (see `_smallest_fitting`
    for the non-monotonic caveat) — but found by probing a handful of
    states instead of rendering after every drop:

    - `measure(profile)` -> (pages, pages filled) laid out at the size
      floor only, no PDF bytes. Defaults to `render`'s page count.
    - `render(profile)` -> (pdf, pages): the full size ladder, called once
      on the final state, so the chosen size is exactly today's rule.

    Every measure and the final render count against MAX_FIT_RENDERS."""
    weights = weighted_keywords(jd_analysis)
    if measure is None:
        def measure(p: dict) -> tuple[int, float]:
            pages = render(p)[1]
            return pages, float(pages)

    start = copy.deepcopy(profile)
    pages, filled = measure(start)
    if pages <= 2:
        pdf, pages = render(start)
        return FitResult(profile=start, pdf=pdf, pages=pages, fit_failed=pages > 2)

    states, records = _drop_sequence(start, weights)
    freed = [0.0]
    for record in records:
        freed.append(freed[-1] + _freed_lines(record))
    # budget: minus the measure above and the final render below
    k = _smallest_fitting(len(records), lambda i: measure(states[i]), filled, freed, MAX_FIT_RENDERS - 2)
    if k is None:
        k = len(records)
    pdf, pages = render(states[k])
    return FitResult(profile=states[k], pdf=pdf, pages=pages, dropped=records[:k], fit_failed=pages > 2)
