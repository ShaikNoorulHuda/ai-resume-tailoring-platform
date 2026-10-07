"""Shared plain-text helpers for structured_profile content.

Experience/project descriptions are stored as newline-separated bullet
lines. Older rows (and freshly parsed PDFs) may still carry a leading
bullet glyph on each line and hard-wrapped continuation lines, so every
consumer (parser, tailoring, PDF templates, ATS scoring) goes through
`split_bullets` instead of splitting on "\\n" itself.
"""

import re

BULLET_CHARS = "•◦▪‣●○■-*–—"

_LEADING_BULLET_RE = re.compile(rf"^[{re.escape(BULLET_CHARS)}]+\s*")
_SENTENCE_END = (".", "!", "?", ":", ";")


def strip_bullet(line: str) -> str:
    return _LEADING_BULLET_RE.sub("", line.strip()).strip()


def split_bullets(description: str | None) -> list[str]:
    """Turns a description block into a clean list of bullet strings.

    A line that starts with a bullet glyph always starts a new bullet. A
    line that doesn't is a hard-wrapped continuation of the previous
    bullet ONLY when the previous line didn't end a sentence — otherwise
    it is its own bullet (plain one-sentence-per-line descriptions, the
    shape the resume editor produces, must not be glued together)."""
    if not description:
        return []
    bullets: list[str] = []
    for raw in description.splitlines():
        line = raw.strip()
        if not line:
            continue
        starts_new = bool(_LEADING_BULLET_RE.match(line))
        text = strip_bullet(line)
        if not text:
            continue
        if bullets and not starts_new and not bullets[-1].endswith(_SENTENCE_END):
            bullets[-1] = f"{bullets[-1]} {text}"
        else:
            bullets.append(text)
    return bullets


BULLET_MARK = "• "


def _one_line(text: str) -> str:
    return " ".join(part.strip() for part in text.splitlines() if part.strip())


def join_bullets(bullets: list[str]) -> str | None:
    """The canonical form for every description this app writes (selection,
    tailoring, page fit, edits): one "• "-marked line per bullet. The mark
    makes the text split-stable — `split_bullets` always starts a new bullet
    on a glyph, so a bullet without closing punctuation is never read back
    as the continuation of the one before it. Line breaks inside a bullet
    are flattened for the same reason. The resume parser stores this form
    too; migration 0017 converted rows written before it did."""
    cleaned = [_one_line(b) for b in bullets if b and b.strip()]
    cleaned = [b for b in cleaned if b]
    return "\n".join(BULLET_MARK + b for b in cleaned) if cleaned else None


def split_project(project: str) -> tuple[str, list[str]]:
    """A project string is "<title line>\\n<bullet>\\n<bullet>..." — the title
    is whatever comes before the first newline, un-bulleted. A project
    stored as a single bullet-less line is a title with no bullets."""
    title, _, rest = (project or "").partition("\n")
    return strip_bullet(title), split_bullets(rest)


def join_project(title: str, bullets: list[str]) -> str:
    body = join_bullets(bullets)
    return f"{title}\n{body}" if body else title


def entry_evidence(profile: dict, entry_id: str) -> tuple[list[str], list[str]]:
    """The user's own attestation for one job/project (`skill_evidence`
    in structured_profile, keyed "e{i}" / "p{i}"): which listed skills
    were genuinely used there, plus extra bullets they never wrote down.
    Both are user-entered facts, so they count as source text."""
    evidence = (profile.get("skill_evidence") or {}).get(entry_id) or {}
    skills = [s.strip() for s in evidence.get("skills") or [] if isinstance(s, str) and s.strip()]
    notes = split_bullets("\n".join(n for n in evidence.get("notes") or [] if isinstance(n, str)))
    return skills, notes


def experience_bullets(profile: dict, index: int) -> list[str]:
    """Source bullets for experience[index]: the description's bullets
    followed by any evidence notes the user added for that job."""
    entry = (profile.get("experience") or [])[index]
    _, notes = entry_evidence(profile, f"e{index}")
    return split_bullets(entry.get("description")) + notes


def project_parts(profile: dict, index: int) -> tuple[str, list[str]]:
    """(title, bullets) for projects[index], evidence notes appended."""
    title, bullets = split_project((profile.get("projects") or [])[index])
    _, notes = entry_evidence(profile, f"p{index}")
    return title, bullets + notes


def entry_context(heading: str, bullets: list[str], skills_used: list[str]) -> str:
    """Everything a rewrite of this entry may draw on: heading, its own
    bullets, and the skills the user attested were used here."""
    parts = [heading, *bullets]
    if skills_used:
        parts.append("Skills used: " + ", ".join(skills_used))
    return " ".join(p for p in parts if p)


def profile_full_text(profile: dict) -> str:
    """Every human-written string in a profile, space-joined — the
    evidence pool a tailored resume must trace back to."""
    parts: list[str] = [profile.get("summary") or ""]
    for evidence in (profile.get("skill_evidence") or {}).values():
        if isinstance(evidence, dict):
            parts.extend(str(x) for x in (evidence.get("skills") or []) if isinstance(x, str))
            parts.extend(str(x) for x in (evidence.get("notes") or []) if isinstance(x, str))
    personal = profile.get("personal_information") or {}
    parts.extend(str(v) for v in personal.values() if isinstance(v, str))
    for entry in profile.get("experience") or []:
        parts.extend(str(entry.get(k) or "") for k in ("title", "company", "description"))
    for entry in profile.get("education") or []:
        parts.extend(str(entry.get(k) or "") for k in ("degree", "institution", "description"))
    parts.extend(profile.get("projects") or [])
    for values in (profile.get("skills") or {}).values():
        parts.extend(values or [])
    for key in ("certifications", "languages", "achievements", "soft_skills"):
        parts.extend(profile.get(key) or [])
    return " ".join(p for p in parts if p)


def uses_british_spelling(text: str) -> bool:
    british = len(re.findall(r"\b\w+is(?:e|ed|es|ing|ation|ations)\b", text, re.IGNORECASE))
    american = len(re.findall(r"\b\w+iz(?:e|ed|es|ing|ation|ations)\b", text, re.IGNORECASE))
    return british > american
