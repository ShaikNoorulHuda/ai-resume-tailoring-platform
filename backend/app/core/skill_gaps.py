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


def _confirmed_skills(resume_profile: dict) -> set[str]:
    """`skill_key` and `_normalize` forms of every skill the user attested
    to in skill_evidence (the "I have this" flow)."""
    confirmed: set[str] = set()
    for evidence in (resume_profile.get("skill_evidence") or {}).values():
        if not isinstance(evidence, dict):
            continue
        for skill in evidence.get("skills") or []:
            if isinstance(skill, str) and skill.strip():
                confirmed |= {skill_key(skill), _normalize(skill)}
    return confirmed


def candidate_skills(matches: list[dict], resume_profile: dict, limit: int = CANDIDATE_LIMIT) -> list[dict]:
    """Missing skills/technology requirements of at most MAX_SKILL_WORDS
    words, merged by `skill_key`, minus anything the matcher already sees
    in the profile, ranked by how many jobs ask for them (then key). Each:
    {"key", "skill", "variants", "jobs_asking", "job_ids", "ad_wording"};
    `skill` is the wording the most jobs use, `variants` every wording.

    A skill the user confirmed through "I have this" (stored in
    skill_evidence[entry].skills) is owned too. The matcher is untouched,
    so no score changes (its skills requirement still reads the Skills
    list), but the planner never suggests learning something the user said
    they already have."""
    owned = _flatten_skills(resume_profile) | _confirmed_skills(resume_profile)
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
