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

    items = [item.strip(" \t-•*") for item in re.split(r"[,\n•]", block)]
    items = [item for item in items if item]
    empty["tools"] = items
    return empty, "inferred"
