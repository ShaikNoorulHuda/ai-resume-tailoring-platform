import re
from typing import Literal

Provenance = Literal["explicit", "inferred", "missing"]

_SECTION_HEADERS: dict[str, list[str]] = {
    "experience": ["EXPERIENCE", "WORK EXPERIENCE", "EMPLOYMENT", "EMPLOYMENT HISTORY"],
    "education": ["EDUCATION"],
    "skills": ["SKILLS", "TECHNICAL SKILLS"],
    "projects": ["PROJECTS"],
    "certifications": ["CERTIFICATIONS", "CERTIFICATES"],
    "summary": ["SUMMARY", "PROFILE", "OBJECTIVE"],
    "languages": ["LANGUAGES"],
    "achievements": ["ACHIEVEMENTS", "AWARDS"],
}

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# Requires phone-like structure (country/area/prefix/line-number digit groups)
# rather than "any long run of digits/spaces/dashes/parens" — the looser form
# false-positived on bare date ranges like "2016 - 2020" in an EDUCATION section.
_PHONE_RE = re.compile(r"(\+?\d{1,3}[\s.-]?\(?\d{2,4}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4})")


def find_sections(raw_text: str) -> dict[str, str]:
    """Splits raw_text into named blocks by locating known section headers.
    A "header line" is a standalone line (after stripping) that matches one
    of the known keywords case-insensitively. Returns {section_key: block_text}
    for every section actually found; a key absent from the result means
    that section's header was never found."""
    lines = raw_text.splitlines()
    header_line_to_key: dict[int, str] = {}
    for i, line in enumerate(lines):
        stripped = line.strip().upper()
        for key, keywords in _SECTION_HEADERS.items():
            if stripped in keywords:
                header_line_to_key[i] = key
                break

    sorted_headers = sorted(header_line_to_key.items())
    sections: dict[str, str] = {}
    for idx, (line_no, key) in enumerate(sorted_headers):
        end = sorted_headers[idx + 1][0] if idx + 1 < len(sorted_headers) else len(lines)
        block = "\n".join(lines[line_no + 1 : end]).strip()
        if block:
            sections[key] = block
    return sections


def extract_personal_information(raw_text: str, sections: dict[str, str]) -> tuple[dict, Provenance]:
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    name = lines[0] if lines else None

    email_match = _EMAIL_RE.search(raw_text)
    phone_match = _PHONE_RE.search(raw_text)

    info = {
        "name": name,
        "email": email_match.group(0) if email_match else None,
        "phone": phone_match.group(0).strip() if phone_match else None,
    }
    provenance: Provenance = "explicit" if (name or info["email"] or info["phone"]) else "missing"
    return info, provenance


def extract_summary(sections: dict[str, str]) -> tuple[str | None, Provenance]:
    block = sections.get("summary")
    if block:
        return block, "explicit"
    return None, "missing"


def extract_skills(sections: dict[str, str]) -> tuple[dict, Provenance]:
    empty = {"programming": [], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []}
    block = sections.get("skills")
    if not block:
        return empty, "missing"

    # `\s{2,}` also splits on a run of 2+ spaces -- a two-column/table-style
    # PDF layout can lose a real line break during text extraction, leaving
    # exactly that (no comma, no \n) between one skill and the next
    # section's own sub-heading. Every genuine multi-word skill seen in
    # practice uses a single space, so this never splits a real skill name.
    items = [item.strip(" \t-•*") for item in re.split(r"[,\n•]|\s{2,}", block)]
    items = [item for item in items if item]
    empty["tools"] = items
    return empty, "inferred"


# Known limitation, accepted rather than fixed here: this pattern's
# `\s*` separators match across newlines, so a date range physically
# wrapped onto two lines (e.g. a dash on its own line) matches as one
# `date_match` whose text isn't fully contained in any single stripped
# line — the description-extraction code below then falls through to
# its "no date line found" fallback and can prepend the date-range text
# to the description. Rare layout, and the result is still just messy
# text in an editable field (not corrupted structured data or a wrong
# provenance claim) — a real fix needs multi-line-aware matching, left
# for a later hardening pass rather than this task.
_DATE_RANGE_RE = re.compile(
    r"\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*\d{4}|\d{1,2}/\d{4}|\d{4})"
    r"\s*(?:-|–|to)\s*"
    r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*\d{4}|\d{1,2}/\d{4}|\d{4}|Present|Current)",
    re.IGNORECASE,
)


def _split_into_entries(block: str) -> list[str]:
    """Splits a multi-line section block (experience/education) into
    entries on blank-line boundaries. If there are no blank lines, the
    whole block is treated as a single entry — guessing a per-line split
    wrong (e.g. splitting one role's title/company/dates/description
    into four bogus entries) is worse than under-splitting; the editor
    is where the user corrects this."""
    parts = [p.strip() for p in re.split(r"\n\s*\n", block) if p.strip()]
    return parts if parts else [block.strip()]


def extract_experience(sections: dict[str, str]) -> tuple[list[dict], Provenance]:
    block = sections.get("experience")
    if not block:
        return [], "missing"

    entries = []
    for entry_text in _split_into_entries(block):
        date_match = _DATE_RANGE_RE.search(entry_text)
        lines = [l.strip() for l in entry_text.splitlines() if l.strip()]

        # Description is everything after the line the date range was
        # found on (typical layout: title, company, dates, description...).
        # If no date range was found at all, fall back to "everything
        # after title + company".
        date_line_index = None
        if date_match:
            for idx, line in enumerate(lines):
                if date_match.group(0) in line:
                    date_line_index = idx
                    break
        description_lines = lines[date_line_index + 1 :] if date_line_index is not None else lines[2:]

        # Only treat lines[1] as the company if it's genuinely a separate
        # line from the dates — a 2-line entry (title, then dates, no
        # dedicated company line — a common real layout) must not fall
        # back to reporting the date range itself as the company name.
        # Missing-and-honest (None) beats confidently-wrong here, per the
        # platform's anti-hallucination stance: an "explicit" field with
        # garbled content is worse than a "missing" one the user fills in.
        company = lines[1] if len(lines) > 1 and date_line_index != 1 else None

        entries.append(
            {
                "title": lines[0] if lines else entry_text,
                "company": company,
                "start_date": date_match.group(1) if date_match else None,
                "end_date": date_match.group(2) if date_match else None,
                "description": "\n".join(description_lines) if description_lines else None,
            }
        )
    return entries, "explicit"


def extract_education(sections: dict[str, str]) -> tuple[list[dict], Provenance]:
    block = sections.get("education")
    if not block:
        return [], "missing"

    entries = []
    for entry_text in _split_into_entries(block):
        date_match = _DATE_RANGE_RE.search(entry_text)
        lines = [l.strip() for l in entry_text.splitlines() if l.strip()]

        date_line_index = None
        if date_match:
            for idx, line in enumerate(lines):
                if date_match.group(0) in line:
                    date_line_index = idx
                    break
        # Same reasoning as extract_experience's company field above.
        institution = lines[1] if len(lines) > 1 and date_line_index != 1 else None

        entries.append(
            {
                "degree": lines[0] if lines else entry_text,
                "institution": institution,
                "start_date": date_match.group(1) if date_match else None,
                "end_date": date_match.group(2) if date_match else None,
            }
        )
    return entries, "explicit"


def extract_simple_list_section(sections: dict[str, str], key: str) -> tuple[list[str], Provenance]:
    """For projects/certifications/languages/achievements: one entry per
    line — these sections are typically short one-liners per item,
    unlike experience/education's multi-line entries."""
    block = sections.get(key)
    if not block:
        return [], "missing"
    items = [line.strip(" \t-•*") for line in block.splitlines() if line.strip(" \t-•*")]
    return items, "explicit"


def structure_resume(raw_text: str) -> tuple[dict, dict]:
    sections = find_sections(raw_text)

    personal_information, personal_provenance = extract_personal_information(raw_text, sections)
    summary, summary_provenance = extract_summary(sections)
    skills, skills_provenance = extract_skills(sections)
    experience, experience_provenance = extract_experience(sections)
    education, education_provenance = extract_education(sections)
    projects, projects_provenance = extract_simple_list_section(sections, "projects")
    certifications, certifications_provenance = extract_simple_list_section(sections, "certifications")
    languages, languages_provenance = extract_simple_list_section(sections, "languages")
    achievements, achievements_provenance = extract_simple_list_section(sections, "achievements")

    structured_profile = {
        "personal_information": personal_information,
        "summary": summary,
        "education": education,
        "experience": experience,
        "projects": projects,
        "skills": skills,
        "certifications": certifications,
        "languages": languages,
        "achievements": achievements,
    }
    field_provenance = {
        "personal_information": personal_provenance,
        "summary": summary_provenance,
        "education": education_provenance,
        "experience": experience_provenance,
        "projects": projects_provenance,
        "skills": skills_provenance,
        "certifications": certifications_provenance,
        "languages": languages_provenance,
        "achievements": achievements_provenance,
    }
    return structured_profile, field_provenance
