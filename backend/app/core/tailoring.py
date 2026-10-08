"""AI resume tailoring: LLM rephrases, deterministic code decides.

Contract with the model (see SYSTEM_PROMPT): it receives every rewritable
piece of the resume with a stable index and returns rewritten text for the
same indices. It is never asked which entries to keep — `app.core.selection`
decides that deterministically before any call, and every entry it keeps is kept. Locked facts
(employers, titles, dates, degrees, institutions, contact details,
certifications, languages, achievements, soft skills) are never sent as
editable and are copied verbatim from the source by `_merge`.

Every rewritten sentence then passes `app.core.evidence.check_grounded`.
A sentence that fails (JD term the resume never evidences, invented
number, unknown technology, or wired to the wrong employer) is replaced by
the original source sentence, and the substitution is recorded in the
tailoring report. A weak model therefore degrades to "mostly the original
resume" — it can never produce a factually wrong one.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import re

from app.core.evidence import EvidenceContext, check_grounded, content_tokens, overlap_ratio, technologies_outside_entry
from app.core.keywords import cv_segments, job_keywords, keyword_present
from app.core.llm_provider import LLMProvider
from app.core.selection import select
from app.core.resume_text import (
    entry_context,
    entry_evidence,
    experience_bullets,
    join_bullets,
    join_project,
    profile_full_text,
    project_parts,
    split_bullets,
    split_project,
    uses_british_spelling,
)

logger = logging.getLogger(__name__)

_LOCKED_EXPERIENCE_FIELDS = ("title", "company", "start_date", "end_date")
_LOCKED_EDUCATION_FIELDS = ("degree", "institution", "start_date", "end_date")
SKILL_CATEGORIES = ("programming", "data", "cloud", "ai_ml", "databases", "tools")

_BANNED_FILLER = re.compile(
    r"\b(passionate|results[- ]driven|dynamic|innovative|motivated|synergy|enthusiastic|hard[- ]working|go[- ]getter|team player)\b",
    re.IGNORECASE,
)


_MAX_KEY_SKILLS = 16


def key_skills_for(resume_profile: dict, jd_analysis: dict) -> list[str]:
    """The job's keywords this resume already evidences (including skills
    the user attested per job/project), in the job's exact wording and
    order. Listing them costs nothing in honesty — every one is traceable
    to the candidate's own text — and it is what an ATS keyword scan reads."""
    segments = cv_segments({**resume_profile, "key_skills": []})
    return [k for k in job_keywords(jd_analysis) if keyword_present(k, segments)][:_MAX_KEY_SKILLS]


def build_context(resume_profile: dict, jd_analysis: dict) -> EvidenceContext:
    ctx = EvidenceContext.build(profile_full_text(resume_profile), jd_analysis)
    ctx.key_skills = key_skills_for(resume_profile, jd_analysis)
    single_word_skills = [
        s for values in (resume_profile.get("skills") or {}).values() for s in values or []
        if isinstance(s, str) and len(s.split()) == 1
    ]
    for evidence in (resume_profile.get("skill_evidence") or {}).values():
        if isinstance(evidence, dict):
            single_word_skills += [s for s in evidence.get("skills") or [] if isinstance(s, str) and len(s.split()) == 1]
    ctx.skill_words = {s.lower().strip(".") for s in single_word_skills if len(s) > 1}
    return ctx


class TailoringError(Exception):
    """Raised when no usable LLM response could be obtained at all (request
    failure or unparseable JSON on every attempt). Quality problems in a
    parseable response never raise — they fall back to source text."""


# --------------------------------------------------------------------------
# Prompt
# --------------------------------------------------------------------------

_PROMPT_HEADER = """You are a resume tailoring assistant for a senior recruiter. You rewrite an existing resume so it reads as the strongest honest match for one specific job description, optimised for applicant tracking systems (ATS). You only rephrase what the candidate already wrote — you never add experience, tools, numbers or claims.

Shared input fields:
- job: the job description's structured analysis.
- terms_you_may_use: job-description terminology the resume already evidences. Use this exact wording wherever it truthfully fits.
- terms_you_must_not_claim: job-description skills/technologies the resume does NOT evidence. Never write these words anywhere. Do not imply the candidate has them.
- words_you_must_not_use: single words from the job description that the resume never uses. An automatic checker rejects any sentence containing one of them (or another form of it, e.g. "benchmark" also bans "benchmarking"), and a rejected sentence is thrown away. Never write them.
- spelling: "british" or "american" — keep it.
- previous_attempt_problems (optional): what was wrong with your last answer. Fix exactly those problems.
"""

SYSTEM_PROMPT_BULLETS = _PROMPT_HEADER + """
Task: rewrite the bullets of ONE resume entry.
- entry: the job or project these bullets belong to (id, type, heading, skills_used_here, technologies_not_used_here). The heading is fixed context, never rewrite it. technologies_not_used_here appear elsewhere in the resume but NOT in this job or project: never name them in these bullets, even if the job description asks for them. skills_used_here are technologies the candidate confirmed they used in this entry: work each one into at least one bullet whose activity it truthfully fits (a modelling bullet names the ML framework, a pipeline bullet names the data platform), so the entry itself evidences them.
- bullets: each has an id and its current text.

Rules (hard requirements):
1. Return one object per input id with the same id and the rewritten text. Never drop, merge, split or add ids.
2. Each rewrite must describe the same activity as its source bullet — same scope, same seniority. Only rephrase.
3. Start each bullet with a strong action verb (Developed, Analysed, Built, Automated, Delivered, Evaluated, Designed, Led, Collaborated...). Pattern: action + what + technology/method + purpose/outcome. 20–35 words: give the full context the source bullet implies (the method, the tools named in this entry, who it served and why it mattered) in clear, professional British/American English matching `spelling` — never by adding new facts.
4. Use the job's exact terminology from terms_you_may_use only where this entry's own bullets or heading already describe that thing (e.g. write "Natural Language Processing (NLP)" in a bullet that already says NLP). Never attach a keyword to a bullet about something else just to include it — the resume lists keywords separately, and a bolted-on keyword reads as nonsense to a recruiter. Name a technology only if the source bullet, another bullet of the same entry, the heading, or skills_used_here already mentions it.
5. Never introduce a number, percentage, team size, or timeframe that is not in the source text.
6. Never write filler: passionate, results-driven, dynamic, innovative, motivated, synergy, enthusiastic, hard-working.
7. Keep every word the source bullet shares with the job description (e.g. a source bullet saying "Jupyter notebooks" keeps "Jupyter notebooks"). An automatic checker throws away any rewrite that drops one.

Return ONLY a JSON object (no code fences, no commentary):
{"bullets": [{"id": string, "text": string}, ...]}"""

SYSTEM_PROMPT_SUMMARY = _PROMPT_HEADER + """
Task: write the professional summary and order the skills and projects.
- summary: the candidate's current summary (may be null).
- entries: the candidate's jobs and projects (id, type, heading) with their first bullet for context.
- skills: the candidate's skills grouped by category.

Rules (hard requirements):
1. summary: 4–5 sentences (80–120 words), third person without pronouns: role identity, years of experience only if the source states them, core strengths evidenced by the resume, and the target role named in the job. Work in as many terms_you_may_use as read naturally, spelled exactly as given; never terms_you_must_not_claim or words_you_must_not_use. Never invent a number. If the source summary is null, base it only on the entries and skills provided. Keep every word the current summary shares with the job description — an automatic checker throws away a summary that drops one.
2. Never write filler: passionate, results-driven, dynamic, innovative, motivated, synergy, enthusiastic, hard-working.
3. skills: return the same category keys. Reorder so job-relevant skills come first and move a skill to a better-fitting category if needed. Use only skill strings exactly as given — never add, rename, or drop a skill.
4. projects_order: every project index (the number in its id, e.g. "p2" -> 2) exactly once, most job-relevant first.

Return ONLY a JSON object (no code fences, no commentary):
{"summary": string, "skills": {category: [string, ...], ...}, "projects_order": [int, ...]}"""

# Kept for callers that only need "a" tailoring system prompt (fake providers
# dispatch on the shared "resume tailoring assistant" wording).
SYSTEM_PROMPT = SYSTEM_PROMPT_BULLETS


def _bullet_id(kind: str, entry_index: int, bullet_index: int) -> str:
    return f"{'e' if kind == 'experience' else 'p'}{entry_index}.{bullet_index}"


_BULLET_ID_RE = re.compile(r"^([ep])(\d+)\.(\d+)$")


_JD_PROMPT_KEYS = ("required_skills", "preferred_skills", "technologies", "keywords", "responsibilities")


def _job_for_prompt(jd_analysis: dict) -> dict:
    return {k: jd_analysis.get(k) or [] for k in _JD_PROMPT_KEYS}


def _shared_fields(jd_analysis: dict, ctx: EvidenceContext, feedback: str | None) -> dict:
    fields = {
        "job": _job_for_prompt(jd_analysis),
        "terms_you_may_use": list(dict.fromkeys([*ctx.evidenced_terms, *ctx.key_skills])),
        "terms_you_must_not_claim": ctx.unevidenced_terms,
        "words_you_must_not_use": ctx.forbidden_words,
        "spelling": "british" if uses_british_spelling(ctx.source_text) else "american",
    }
    if feedback:
        fields["previous_attempt_problems"] = feedback
    return fields


def _units(resume_profile: dict) -> list[dict]:
    """One unit per experience entry / project that has bullets: what the
    bullet-rewrite call for that entry receives."""
    units: list[dict] = []
    full_text = profile_full_text(resume_profile)
    for i, e in enumerate(resume_profile.get("experience") or []):
        bullets = experience_bullets(resume_profile, i)
        if not bullets:
            continue
        heading = " – ".join(x for x in (e.get("title"), e.get("company")) if x)
        skills_used, _ = entry_evidence(resume_profile, f"e{i}")
        # Same entry text `_merge` checks rewrites against, so the list the
        # model is warned about is exactly what the referee would reject.
        merge_text = entry_context(" ".join([e.get("title") or "", e.get("company") or ""]), bullets, skills_used)
        units.append({
            "entry": {
                "id": f"e{i}", "type": "experience", "heading": heading, "skills_used_here": skills_used,
                "technologies_not_used_here": technologies_outside_entry(full_text, merge_text),
            },
            "bullets": [{"id": _bullet_id("experience", i, j), "text": t} for j, t in enumerate(bullets)],
        })
    for i in range(len(resume_profile.get("projects") or [])):
        title, bullets = project_parts(resume_profile, i)
        if not bullets:
            continue
        skills_used, _ = entry_evidence(resume_profile, f"p{i}")
        units.append({
            "entry": {
                "id": f"p{i}", "type": "project", "heading": title, "skills_used_here": skills_used,
                "technologies_not_used_here": technologies_outside_entry(full_text, entry_context(title, bullets, skills_used)),
            },
            "bullets": [{"id": _bullet_id("project", i, j), "text": t} for j, t in enumerate(bullets)],
        })
    return units


def _build_bullets_prompt(unit: dict, jd_analysis: dict, ctx: EvidenceContext, feedback: str | None = None) -> str:
    payload = {**_shared_fields(jd_analysis, ctx, feedback), "entry": unit["entry"], "bullets": unit["bullets"]}
    return json.dumps(payload, ensure_ascii=False)


def _build_summary_prompt(resume_profile: dict, jd_analysis: dict, ctx: EvidenceContext, feedback: str | None = None) -> str:
    entries = []
    for i, e in enumerate(resume_profile.get("experience") or []):
        bullets = experience_bullets(resume_profile, i)
        heading = " – ".join(x for x in (e.get("title"), e.get("company")) if x)
        skills_used, _ = entry_evidence(resume_profile, f"e{i}")
        entries.append({"id": f"e{i}", "type": "experience", "heading": heading, "first_bullet": bullets[0] if bullets else None, "skills_used_here": skills_used})
    for i in range(len(resume_profile.get("projects") or [])):
        title, bullets = project_parts(resume_profile, i)
        skills_used, _ = entry_evidence(resume_profile, f"p{i}")
        entries.append({"id": f"p{i}", "type": "project", "heading": title, "first_bullet": bullets[0] if bullets else None, "skills_used_here": skills_used})
    payload = {
        **_shared_fields(jd_analysis, ctx, feedback),
        "summary": resume_profile.get("summary"),
        "entries": entries,
        "skills": resume_profile.get("skills") or {},
    }
    return json.dumps(payload, ensure_ascii=False)


def _build_user_prompt(resume_profile: dict, jd_analysis: dict, ctx: EvidenceContext, feedback: str | None = None) -> str:
    """The whole resume in one prompt (entries + flat id-keyed bullets +
    summary + skills). Not used by the production orchestration, which
    sends one small call per entry, but kept as the canonical single-call
    shape for providers/tests that want everything at once."""
    entries = []
    bullets = []
    for unit in _units(resume_profile):
        entries.append(unit["entry"])
        bullets.extend({**b, "entry": unit["entry"]["id"]} for b in unit["bullets"])
    for i, p in enumerate(resume_profile.get("projects") or []):
        if not any(e["id"] == f"p{i}" for e in entries):
            title, _ = split_project(p)
            entries.append({"id": f"p{i}", "type": "project", "heading": title})
    payload = {
        **_shared_fields(jd_analysis, ctx, feedback),
        "summary": resume_profile.get("summary"),
        "entries": entries,
        "bullets": bullets,
        "skills": resume_profile.get("skills") or {},
    }
    return json.dumps(payload, ensure_ascii=False)


# --------------------------------------------------------------------------
# Merge
# --------------------------------------------------------------------------


def _clean_sentence(text: object) -> str | None:
    if not isinstance(text, str):
        return None
    cleaned = re.sub(r"\s+", " ", text).strip().lstrip("•-*–— ").strip()
    return cleaned or None


def _job_words_dropped(source: str | None, candidate: str, ctx: EvidenceContext) -> list[str]:
    """Job-ad words (as stems) the source text has and the rewrite lost. A
    rewrite exists to make the resume a better match; one that paraphrases
    away a word the job ad uses ("Jupyter notebooks" -> "notebooks") makes it
    a worse one, so it is rejected and the source text stays."""
    return sorted((content_tokens(source) & ctx.jd_tokens) - content_tokens(candidate))


def _align_bullets(
    source_bullets: list[str],
    llm_bullets: list,
    ctx: EvidenceContext,
    entry_text: str,
    where: str,
    report: dict,
) -> list[str]:
    """Pairs each source bullet with the best-matching rewritten bullet and
    keeps the rewrite only if it passes the evidence guard; otherwise the
    source bullet stays. Alignment is by content overlap rather than by
    position, so a model that dropped or reordered a bullet still gets
    its good rewrites used and never has a rewrite applied to the wrong
    source sentence."""
    candidates = [c for c in (_clean_sentence(b) for b in llm_bullets) if c]
    positional = len(candidates) == len(source_bullets)
    used: set[int] = set()
    result: list[str] = []

    for i, source in enumerate(source_bullets):
        best_idx, best_score = -1, 0.0
        if positional and i not in used:
            best_idx, best_score = i, overlap_ratio(candidates[i], source)
        for j, cand in enumerate(candidates):
            if j in used:
                continue
            score = overlap_ratio(cand, source)
            if score > best_score:
                best_idx, best_score = j, score

        chosen = source
        rewritten = False
        label = f"{where}.bullet[{i}]"
        if best_idx >= 0 and best_score >= 0.2:
            cand = candidates[best_idx]
            used.add(best_idx)
            if _BANNED_FILLER.search(cand):
                report["rejections"].append({"where": label, "text": cand, "reasons": ["contains banned filler wording"]})
            else:
                verdict = check_grounded(ctx, cand, source_entry_text=entry_text)
                dropped = _job_words_dropped(source, cand, ctx)
                if verdict.ok and not dropped:
                    chosen = cand
                    rewritten = True
                else:
                    reasons = list(verdict.reasons) + ([f"drops job-ad words the original had: {dropped}"] if dropped else [])
                    report["rejections"].append({"where": label, "text": cand, "reasons": reasons})
        else:
            report["rejections"].append({"where": label, "text": None, "reasons": ["no rewrite returned for this bullet"]})
        if rewritten:
            report["bullets_rewritten"] += 1
        else:
            report["bullets_kept_source"] += 1
        result.append(chosen)
    report["bullets_total"] += len(source_bullets)
    return result


def _llm_entries_by_index(items: object) -> dict[int, list]:
    out: dict[int, list] = {}
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and isinstance(item.get("index"), int) and isinstance(item.get("bullets"), list):
            out[item["index"]] = item["bullets"]
    return out


def _llm_bullets(llm_output: dict, kind: str) -> dict[int, list]:
    """Rewritten bullets per entry index for `kind` ("experience" or
    "project"), read from the flat id-keyed `bullets` list the prompt asks
    for. Falls back to the nested `experience`/`projects` lists so an
    older-shaped response (or fake provider) still merges."""
    prefix = "e" if kind == "experience" else "p"
    flat = llm_output.get("bullets")
    if isinstance(flat, list) and flat:
        by_entry: dict[int, dict[int, str]] = {}
        for item in flat:
            if not isinstance(item, dict):
                continue
            match = _BULLET_ID_RE.match(str(item.get("id", "")).strip())
            if not match or match.group(1) != prefix or not isinstance(item.get("text"), str):
                continue
            by_entry.setdefault(int(match.group(2)), {})[int(match.group(3))] = item["text"]
        return {idx: [texts[k] for k in sorted(texts)] for idx, texts in by_entry.items()}
    return _llm_entries_by_index(llm_output.get("experience" if kind == "experience" else "projects"))


def _merge_skills(source_skills: dict, llm_skills: object, report: dict, jd_tokens: set[str] | None = None) -> dict:
    """Every source skill string is kept exactly once. The LLM only decides
    order and category; anything it invented is dropped and logged, anything
    it forgot is appended to its original category."""
    canonical: dict[str, tuple[str, str]] = {}
    for category in SKILL_CATEGORIES:
        for skill in source_skills.get(category) or []:
            if isinstance(skill, str) and skill.strip():
                canonical.setdefault(skill.strip().lower(), (skill.strip(), category))
    for category, values in (source_skills or {}).items():
        if category not in SKILL_CATEGORIES:
            for skill in values or []:
                if isinstance(skill, str) and skill.strip():
                    canonical.setdefault(skill.strip().lower(), (skill.strip(), "tools"))

    merged: dict[str, list[str]] = {c: [] for c in SKILL_CATEGORIES}
    placed: set[str] = set()
    if isinstance(llm_skills, dict):
        for category, values in llm_skills.items():
            target = category if category in SKILL_CATEGORIES else None
            for skill in values if isinstance(values, list) else []:
                key = skill.strip().lower() if isinstance(skill, str) else ""
                if not key or key in placed:
                    continue
                if key not in canonical:
                    report["skills_dropped_as_invented"].append(skill)
                    continue
                original, source_category = canonical[key]
                merged[target or source_category].append(original)
                placed.add(key)
    for key, (original, category) in canonical.items():
        if key not in placed:
            merged[category].append(original)
            report["skills_restored"].append(original)
    if jd_tokens:
        # Deterministic final say on order: skills the job asks for lead
        # their category even when the model forgot them (restored skills
        # are appended last above). Stable sort keeps the model's order
        # among equally relevant skills.
        for category in merged:
            merged[category].sort(key=lambda s: -len(content_tokens(s) & jd_tokens))
    return merged


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def _salvage_summary(candidate: str, ctx: EvidenceContext) -> str | None:
    """A rejected summary is usually one bad sentence (a copied JD claim)
    among good ones. Keep the sentences that pass the guard on their own;
    use them only if at least two survive and the result still passes as a
    whole. Nothing is rewritten here, so nothing new can be invented."""
    kept = [s for s in _SENTENCE_SPLIT_RE.split(candidate) if s.strip() and check_grounded(ctx, s).ok]
    if len(kept) < 2:
        return None
    joined = " ".join(s.strip() for s in kept)
    return joined if check_grounded(ctx, joined, source_entry_text=ctx.source_text, min_overlap=0.5).ok else None


def _new_report() -> dict:
    return {
        "summary": "kept_source",
        "bullets_total": 0,
        "bullets_rewritten": 0,
        "bullets_kept_source": 0,
        "rejections": [],
        "skills_dropped_as_invented": [],
        "skills_restored": [],
        "evidenced_terms": [],
        "unevidenced_terms": [],
        "attempts": 0,
    }


def _merge(source: dict, llm_output: dict, ctx: EvidenceContext | None = None, jd_analysis: dict | None = None) -> tuple[dict, dict]:
    """Reassembles a full structured_profile-shaped dict. Rewritable text
    (summary, bullets, skill order/category, project order) comes from
    llm_output after the evidence guard; every locked field is copied from
    source and llm_output is never even read for those keys."""
    if ctx is None:
        ctx = build_context(source, jd_analysis or {})
    report = _new_report()
    report["evidenced_terms"] = list(ctx.evidenced_terms)
    report["unevidenced_terms"] = list(ctx.unevidenced_terms)
    report["key_skills"] = list(ctx.key_skills)

    # Experience: source order, every entry, bullets rewritten per entry.
    llm_experience = _llm_bullets(llm_output, "experience")
    experience: list[dict] = []
    for i, src in enumerate(source.get("experience") or []):
        entry = dict(src)
        source_bullets = experience_bullets(source, i)
        skills_used, _ = entry_evidence(source, f"e{i}")
        entry_text = entry_context(" ".join([src.get("title") or "", src.get("company") or ""]), source_bullets, skills_used)
        if source_bullets:
            bullets = _align_bullets(source_bullets, llm_experience.get(i, []), ctx, entry_text, f"experience[{i}]", report)
            entry["description"] = join_bullets(bullets)
        experience.append(entry)

    # Education: verbatim, source order.
    education = [dict(e) for e in source.get("education") or []]

    # Projects: LLM order (validated permutation), fixed titles, bullets rewritten.
    source_projects = source.get("projects") or []
    llm_projects = _llm_bullets(llm_output, "project")
    order = llm_output.get("projects_order")
    if not (isinstance(order, list) and sorted(o for o in order if isinstance(o, int)) == list(range(len(source_projects)))):
        order = list(range(len(source_projects)))
    projects: list[str] = []
    for i in order:
        title, source_bullets = project_parts(source, i)
        skills_used, _ = entry_evidence(source, f"p{i}")
        if source_bullets:
            bullets = _align_bullets(
                source_bullets, llm_projects.get(i, []), ctx, entry_context(title, source_bullets, skills_used), f"projects[{i}]", report
            )
            projects.append(join_project(title, bullets))
        else:
            projects.append(source_projects[i])

    # Summary: rewritten only if grounded in the whole resume.
    summary = source.get("summary")
    candidate = _clean_sentence(llm_output.get("summary"))
    if candidate:
        if _BANNED_FILLER.search(candidate):
            report["rejections"].append({"where": "summary", "text": candidate, "reasons": ["contains banned filler wording"]})
        else:
            verdict = check_grounded(ctx, candidate, source_entry_text=ctx.source_text, min_overlap=0.5)
            dropped = _job_words_dropped(summary, candidate, ctx)
            if verdict.ok and not dropped:
                summary = candidate
                report["summary"] = "rewritten"
            else:
                reasons = list(verdict.reasons) + ([f"drops job-ad words the original had: {dropped}"] if dropped else [])
                report["rejections"].append({"where": "summary", "text": candidate, "reasons": reasons})
                salvaged = _salvage_summary(candidate, ctx)
                # never trade the candidate's summary for a noticeably shorter one
                if (
                    salvaged
                    and len(salvaged.split()) >= 0.8 * len((source.get("summary") or "").split())
                    and not _job_words_dropped(summary, salvaged, ctx)
                ):
                    summary = salvaged
                    report["summary"] = "rewritten_partial"
    if summary is None:
        report["summary"] = "omitted"

    skills = _merge_skills(source.get("skills") or {}, llm_output.get("skills"), report, ctx.jd_tokens)

    merged = {
        "personal_information": source.get("personal_information") or {},
        "summary": summary,
        "key_skills": list(ctx.key_skills),
        "education": education,
        "experience": experience,
        "projects": projects,
        "skills": skills,
        "certifications": source.get("certifications") or [],
        "languages": source.get("languages") or [],
        "achievements": source.get("achievements") or [],
        "soft_skills": source.get("soft_skills") or [],
        "skill_evidence": source.get("skill_evidence") or {},
    }
    return merged, report


# --------------------------------------------------------------------------
# Final safety net (structural — should be unreachable after _merge)
# --------------------------------------------------------------------------


def _flatten_skill_strings(skills: dict) -> set[str]:
    return {item for values in (skills or {}).values() for item in values or []}


def validate_no_fabrication(tailored: dict, source: dict) -> list[str]:
    """Pure structural check: every locked fact in `tailored` must exist in
    `source`. Returns a list of violation strings (empty = clean)."""
    violations: list[str] = []

    if tailored.get("personal_information") != (source.get("personal_information") or {}):
        violations.append("personal_information was changed")
    for field in ("certifications", "languages", "achievements", "soft_skills"):
        if (tailored.get(field) or []) != (source.get(field) or []):
            violations.append(f"{field} was changed")
    if (tailored.get("skill_evidence") or {}) != (source.get("skill_evidence") or {}):
        violations.append("skill_evidence was changed")

    source_experience = source.get("experience") or []
    for entry in tailored.get("experience") or []:
        if not any(all(entry.get(f) == src.get(f) for f in _LOCKED_EXPERIENCE_FIELDS) for src in source_experience):
            violations.append(f"experience entry not found in source: {entry.get('title')!r} at {entry.get('company')!r}")
    if len(tailored.get("experience") or []) > len(source_experience):
        violations.append("more experience entries than source had")

    source_education = source.get("education") or []
    for entry in tailored.get("education") or []:
        if not any(all(entry.get(f) == src.get(f) for f in _LOCKED_EDUCATION_FIELDS) for src in source_education):
            violations.append(f"education entry not found in source: {entry.get('degree')!r} at {entry.get('institution')!r}")
    if len(tailored.get("education") or []) > len(source_education):
        violations.append("more education entries than source had")

    if len(tailored.get("projects") or []) > len(source.get("projects") or []):
        violations.append("more project entries than source had")

    invented = _flatten_skill_strings(tailored.get("skills") or {}) - _flatten_skill_strings(source.get("skills") or {})
    if invented:
        violations.append(f"skills not present in source: {sorted(invented)}")

    source_segments = cv_segments({**source, "key_skills": []})
    unbacked = [k for k in tailored.get("key_skills") or [] if not keyword_present(k, source_segments)]
    if unbacked:
        violations.append(f"key skills the source resume does not evidence: {unbacked}")

    return violations


# --------------------------------------------------------------------------
# LLM orchestration
# --------------------------------------------------------------------------

_MAX_ATTEMPTS = 2  # first pass + one feedback retry per weak unit
_RETRY_UNIT_IF_REJECTION_RATIO_ABOVE = 0.4
_MAX_CONCURRENT_CALLS = 4

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)


def _parse_json_object(response: str) -> dict:
    cleaned = _THINK_RE.sub("", response or "").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()
    if not cleaned.startswith("{"):
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start >= 0 and end > start:
            cleaned = cleaned[start : end + 1]
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise TailoringError(f"LLM response was not valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise TailoringError("LLM response was not a JSON object")
    return parsed


def _supports_json_mode(llm: LLMProvider) -> bool:
    try:
        return "json_mode" in inspect.signature(llm.complete).parameters
    except (TypeError, ValueError):
        return False


async def _call_llm(llm: LLMProvider, system: str, user_prompt: str, max_tokens: int = 3000) -> dict:
    kwargs: dict = {"system": system, "user": user_prompt, "max_tokens": max_tokens}
    if _supports_json_mode(llm):
        kwargs["json_mode"] = True
    try:
        response = await llm.complete(**kwargs)
    except Exception as exc:  # noqa: BLE001
        raise TailoringError(f"LLM request failed: {exc}") from exc
    return _parse_json_object(response)


def _rejections_for(report: dict, prefix: str) -> list[dict]:
    return [r for r in report["rejections"] if r["where"].startswith(prefix)]


def _unit_prefix(unit: dict) -> str:
    entry_id = unit["entry"]["id"]
    kind = "experience" if entry_id.startswith("e") else "projects"
    return f"{kind}[{entry_id[1:]}]"


def _unit_feedback(rejections: list[dict]) -> str:
    lines = []
    for rejection in rejections[:8]:
        text = (rejection.get("text") or "")[:120]
        lines.append(f"{rejection['where']}: {'; '.join(rejection['reasons'])}" + (f' -- "{text}"' if text else ""))
    return "\n".join(lines)


def _summary_feedback(report: dict) -> str:
    lines = [f"summary: {'; '.join(r['reasons'])}" for r in _rejections_for(report, "summary")]
    if report["skills_dropped_as_invented"]:
        lines.append(f"invented skills removed: {report['skills_dropped_as_invented'][:8]}")
    if report["skills_restored"]:
        lines.append(f"skills you dropped were restored -- return every skill: {report['skills_restored'][:8]}")
    return "\n".join(lines)


class _Calls:
    """Runs the per-unit LLM calls with bounded concurrency and records
    failures instead of raising, so one bad call never sinks the rest."""

    def __init__(self, llm: LLMProvider):
        self._llm = llm
        self._sem = asyncio.Semaphore(_MAX_CONCURRENT_CALLS)
        self.errors: list[str] = []
        self.count = 0

    async def run(self, system: str, prompt: str, label: str) -> dict | None:
        async with self._sem:
            self.count += 1
            try:
                return await _call_llm(self._llm, system, prompt)
            except TailoringError as exc:
                self.errors.append(f"{label}: {exc}")
                logger.warning("tailoring call %s failed: %s", label, exc)
                return None


def _combine(summary_out: dict | None, unit_outs: dict[str, dict | None]) -> dict:
    """Stitches the per-call responses into the single llm_output shape
    `_merge` reads: summary/skills/projects_order from the summary call,
    every unit's bullets concatenated into the flat id-keyed list."""
    combined: dict = {}
    if summary_out:
        for key in ("summary", "skills", "projects_order"):
            if key in summary_out:
                combined[key] = summary_out[key]
    bullets: list = []
    nested_experience: dict[int, dict] = {}
    nested_projects: dict[int, dict] = {}
    for entry_id, out in unit_outs.items():
        if not out:
            continue
        if isinstance(out.get("bullets"), list):
            # Each unit call rewrites exactly one entry, so a bullet whose id
            # is missing or malformed (small models do this) still belongs to
            # this entry: give it this entry's id by position instead of
            # silently discarding a rewrite the model did produce.
            for k, item in enumerate(out["bullets"]):
                if isinstance(item, dict) and isinstance(item.get("text"), str):
                    match = _BULLET_ID_RE.match(str(item.get("id", "")).strip())
                    if not match or f"{match.group(1)}{match.group(2)}" != entry_id:
                        item = {**item, "id": f"{entry_id}.{k}"}
                bullets.append(item)
        # A provider answering in the single-call nested shape (fakes, older
        # responses) is folded in too; `_llm_bullets` falls back to it when
        # the flat list is empty.
        for item in out.get("experience") if isinstance(out.get("experience"), list) else []:
            if isinstance(item, dict) and isinstance(item.get("index"), int):
                nested_experience.setdefault(item["index"], item)
        for item in out.get("projects") if isinstance(out.get("projects"), list) else []:
            if isinstance(item, dict) and isinstance(item.get("index"), int):
                nested_projects.setdefault(item["index"], item)
    combined["bullets"] = bullets
    if nested_experience:
        combined["experience"] = list(nested_experience.values())
    if nested_projects:
        combined["projects"] = list(nested_projects.values())
    return combined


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


async def _generate_from_selected(llm: LLMProvider, resume_profile: dict, jd_analysis: dict) -> tuple[dict, dict]:
    """Returns (tailored_profile, tailoring_report).

    One small LLM call per job/project (its bullets only) plus one call for
    the summary/skills/project order, run concurrently. Small, focused
    calls are what keep even a 7B local model from truncating or
    cross-wiring bullets. Units whose rewrites the referee mostly rejected
    get one retry carrying the referee's reasons. Nothing here raises for
    quality problems; if every call fails outright, a deterministic
    fallback still produces a correct, job-ordered resume and the report
    says so in `llm_error`."""
    ctx = build_context(resume_profile, jd_analysis)
    units = _units(resume_profile)
    calls = _Calls(llm)

    # Pass 1: everything at once.
    summary_task = calls.run(SYSTEM_PROMPT_SUMMARY, _build_summary_prompt(resume_profile, jd_analysis, ctx), "summary")
    unit_tasks = [calls.run(SYSTEM_PROMPT_BULLETS, _build_bullets_prompt(u, jd_analysis, ctx), u["entry"]["id"]) for u in units]
    results = await asyncio.gather(summary_task, *unit_tasks)
    summary_out, unit_outs = results[0], {u["entry"]["id"]: r for u, r in zip(units, results[1:])}

    total_calls = 1 + len(units)
    if len(calls.errors) == total_calls:
        logger.error("tailoring fell back to deterministic ordering: %s", calls.errors[0])
        tailored, report = _merge(resume_profile, _deterministic_llm_output(resume_profile, jd_analysis), ctx)
        report["attempts"] = 1
        report["llm_error"] = calls.errors[0]
        return tailored, report

    tailored, report = _merge(resume_profile, _combine(summary_out, unit_outs), ctx)
    attempts = 1

    # Pass 2: retry only the weak units, with the referee's reasons.
    retry_units = []
    for unit in units:
        rejected = len(_rejections_for(report, _unit_prefix(unit) + "."))
        if rejected / len(unit["bullets"]) > _RETRY_UNIT_IF_REJECTION_RATIO_ABOVE:
            retry_units.append(unit)
    retry_summary = report["summary"] != "rewritten" or bool(report["skills_dropped_as_invented"]) or bool(report["skills_restored"])

    if retry_units or retry_summary:
        attempts = 2
        tasks = []
        if retry_summary:
            tasks.append(calls.run(SYSTEM_PROMPT_SUMMARY, _build_summary_prompt(resume_profile, jd_analysis, ctx, _summary_feedback(report)), "summary"))
        for unit in retry_units:
            feedback = _unit_feedback(_rejections_for(report, _unit_prefix(unit) + "."))
            tasks.append(calls.run(SYSTEM_PROMPT_BULLETS, _build_bullets_prompt(unit, jd_analysis, ctx, feedback), unit["entry"]["id"]))
        retry_results = await asyncio.gather(*tasks)
        idx = 0
        if retry_summary:
            summary_retry = retry_results[0]
            idx = 1
        else:
            summary_retry = None
        candidate_unit_outs = dict(unit_outs)
        for unit, out in zip(retry_units, retry_results[idx:]):
            if out is not None:
                candidate_unit_outs[unit["entry"]["id"]] = out
        candidate_summary = summary_retry if summary_retry is not None else summary_out
        tailored2, report2 = _merge(resume_profile, _combine(candidate_summary, candidate_unit_outs), ctx)
        # Keep the retry only where it did better; a retry can regress.
        if report2["bullets_kept_source"] <= report["bullets_kept_source"] and (
            report2["summary"] == "rewritten" or report["summary"] != "rewritten"
        ):
            tailored, report = tailored2, report2

    report["attempts"] = attempts
    report["llm_calls"] = calls.count
    if calls.errors:
        report["llm_warnings"] = calls.errors
    violations = validate_no_fabrication(tailored, resume_profile)
    if violations:  # unreachable by construction; belt and braces
        logger.error("post-merge fabrication check failed, using deterministic fallback: %s", violations)
        tailored, report = _merge(resume_profile, _deterministic_llm_output(resume_profile, jd_analysis), ctx)
        report["attempts"] = attempts
        report["llm_error"] = "post-merge fabrication check failed: " + "; ".join(violations)
    return tailored, report


def _relevance(text: str, jd_terms: set[str]) -> int:
    lowered = text.lower()
    return sum(1 for term in jd_terms if term and term.lower() in lowered)


def _deterministic_llm_output(resume_profile: dict, jd_analysis: dict) -> dict:
    """An LLM-shaped response built without a model: every bullet verbatim,
    projects and skills sorted by how many JD terms they mention."""
    jd_terms: set[str] = set()
    for key in ("required_skills", "preferred_skills", "technologies", "keywords"):
        jd_terms.update(str(t) for t in jd_analysis.get(key) or [])
    experience = [
        {"index": i, "bullets": experience_bullets(resume_profile, i)}
        for i in range(len(resume_profile.get("experience") or []))
    ]
    projects = []
    for i in range(len(resume_profile.get("projects") or [])):
        title, bullets = project_parts(resume_profile, i)
        projects.append({"index": i, "bullets": bullets, "_score": _relevance(f"{title} {' '.join(bullets)}", jd_terms)})
    order = [p["index"] for p in sorted(projects, key=lambda p: -p["_score"])]
    skills = {
        category: sorted(values or [], key=lambda s: -_relevance(s, jd_terms))
        for category, values in (resume_profile.get("skills") or {}).items()
    }
    return {
        "summary": resume_profile.get("summary"),
        "experience": experience,
        "projects": [{"index": p["index"], "bullets": p["bullets"]} for p in projects],
        "projects_order": order,
        "skills": skills,
    }
