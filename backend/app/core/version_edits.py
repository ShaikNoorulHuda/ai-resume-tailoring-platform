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
