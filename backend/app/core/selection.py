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
