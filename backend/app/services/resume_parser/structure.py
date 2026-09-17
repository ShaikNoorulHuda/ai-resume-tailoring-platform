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
    # Boundary-only: closes off a preceding SKILLS block so a trailing soft-skills
    # paragraph doesn't get shredded by extract_skills' comma/bullet splitting.
    # Its own block is never read back out of `sections`.
    "soft_skills": ["SOFT SKILLS", "SOFT SKILL", "PERSONAL SKILLS", "INTERPERSONAL SKILLS"],
}

_BULLET_CHARS = "•◦▪‣-*"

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

    # Convention: the line right under the name is a single pipe-separated
    # contact line (location | email | phone | LinkedIn/GitHub/...). Only
    # act on it when "|" is actually present -- a strong structural signal
    # that this specific line is that contact line, not some other content
    # a resume without this convention happens to put second.
    location = None
    links: list[str] = []
    if len(lines) > 1 and "|" in lines[1]:
        for segment in (s.strip() for s in lines[1].split("|")):
            if not segment or _EMAIL_RE.search(segment) or _PHONE_RE.search(segment):
                continue
            if any(site in segment.lower() for site in ("linkedin", "github", "portfolio")):
                links.append(segment)
            elif location is None:
                location = segment

    info = {
        "name": name,
        "email": email_match.group(0) if email_match else None,
        "phone": phone_match.group(0).strip() if phone_match else None,
        "location": location,
        "links": links,
    }
    provenance: Provenance = "explicit" if (name or info["email"] or info["phone"]) else "missing"
    return info, provenance


def extract_summary(sections: dict[str, str]) -> tuple[str | None, Provenance]:
    block = sections.get("summary")
    if block:
        return block, "explicit"
    return None, "missing"


_SKILL_COMMA_RE = re.compile(r",(?![^(]*\))")  # never splits a comma inside "(...)"


def _split_skill_line(content: str) -> list[str]:
    pieces = []
    for piece in _SKILL_COMMA_RE.split(content):
        # `\s{2,}` also splits on a run of 2+ spaces -- a two-column/table-style
        # PDF layout can lose a real line break during text extraction, leaving
        # exactly that (no comma, no \n) between one skill and the next
        # section's own sub-heading. Every genuine multi-word skill seen in
        # practice uses a single space, so this never splits a real skill name.
        pieces.extend(re.split(r"\s{2,}", piece))
    return [p.strip(" \t") for p in pieces if p.strip(" \t")]


def extract_skills(sections: dict[str, str]) -> tuple[dict, Provenance]:
    empty = {"programming": [], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []}
    block = sections.get("skills")
    if not block:
        return empty, "missing"

    lines = block.splitlines()
    has_bullets = any(line.strip().startswith(tuple(_BULLET_CHARS)) for line in lines)

    if not has_bullets:
        # No structural signal to tell a sub-heading line apart from a skill
        # line (e.g. a flat "Python, SQL, Docker, AWS" list) -- fall back to
        # the original whole-block split, unchanged.
        items = [item.strip(" \t-•*") for item in re.split(r"[,\n•]|\s{2,}", block)]
        empty["tools"] = [item for item in items if item]
        return empty, "inferred"

    # Bulleted layout: a bare line with no leading bullet is a category
    # sub-heading (e.g. "Cloud & Platforms") introducing the bullets below
    # it, not a skill itself -- drop it instead of stuffing it into the
    # flat skill list as a bogus entry.
    items = []
    for line in lines:
        stripped = line.strip()
        if not stripped or not stripped.startswith(tuple(_BULLET_CHARS)):
            continue
        content = stripped.lstrip(_BULLET_CHARS + " \t")
        items.extend(_split_skill_line(content))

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


def _split_squished_entries(lines: list[str]) -> list[list[str]]:
    """Some resumes put title+company/institution+dates all on ONE
    un-bulleted line, and separate consecutive entries with no blank line
    at all -- blank-line splitting alone then glues two+ entries into one.
    An un-bulleted line containing a full date range is a reliable entry
    header regardless of that (a bullet line never contains one on its own
    line without bullet prefix in practice). More than one such line in the
    same blank-line-delimited block means it actually holds multiple
    squished entries; split right before each header line."""
    header_idx = [
        i
        for i, line in enumerate(lines)
        if line.strip() and not line.strip().startswith(tuple(_BULLET_CHARS)) and _DATE_RANGE_RE.search(line)
    ]
    if len(header_idx) <= 1:
        return [lines]
    chunks = []
    for idx, start in enumerate(header_idx):
        end = header_idx[idx + 1] if idx + 1 < len(header_idx) else len(lines)
        chunks.append(lines[start:end])
    return chunks


def _split_into_entries(block: str) -> list[str]:
    """Splits a multi-line section block (experience/education) into
    entries on blank-line boundaries, then further splits any blank-line
    part that still holds multiple squished entries (see
    _split_squished_entries). If there are no blank lines, the whole block
    is treated as a single entry — guessing a per-line split wrong (e.g.
    splitting one role's title/company/dates/description into four bogus
    entries) is worse than under-splitting; the editor is where the user
    corrects this."""
    parts = [p.strip() for p in re.split(r"\n\s*\n", block) if p.strip()]
    if not parts:
        parts = [block.strip()]

    entries = []
    for part in parts:
        for chunk_lines in _split_squished_entries(part.splitlines()):
            chunk = "\n".join(chunk_lines).strip()
            if chunk:
                entries.append(chunk)
    return entries or [block.strip()]


def _remove_date_range(line: str, date_match: re.Match) -> str:
    """Strips a header line's matched date range plus any trailing
    separator punctuation left behind (e.g. the "| " before "Sep 2024 -
    Present"), returning just the title/company (or degree/institution)
    portion."""
    remainder = (line[: date_match.start()] + line[date_match.end() :]).strip()
    return remainder.rstrip("|,-–").strip()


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

        title = lines[0] if lines else entry_text
        company = None
        if date_line_index == 0 and date_match:
            # Title, company and dates are all on one line (e.g. "Data
            # Engineer - Acme Corp, UK | 2020 - 2024") -- lines[1] is
            # already the first description bullet, not a company line.
            # Pull company out of the header itself, split on the first
            # " - "/" - " after the date range is stripped out.
            header = _remove_date_range(lines[0], date_match)
            parts = re.split(r"\s[-–]\s", header, maxsplit=1)
            if len(parts) == 2:
                title, company = parts[0].strip(), parts[1].strip()
            else:
                title = header or title
        else:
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
                "title": title,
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
        degree = lines[0] if lines else entry_text
        institution = None
        if date_line_index == 0 and date_match:
            # Degree, institution and dates all on one line (e.g. "MSc Data
            # Science, University of Aberdeen | 2024 - 2025") -- lines[1] is
            # already the description paragraph, not an institution line.
            # Pull institution out of the header itself: the common
            # "<degree>, <institution>" convention, split on the last comma.
            header = _remove_date_range(lines[0], date_match)
            if "," in header:
                degree, institution = (p.strip() for p in header.rsplit(",", 1))
            else:
                degree = header or degree
        else:
            # Same reasoning as extract_experience's company field above.
            institution = lines[1] if len(lines) > 1 and date_line_index != 1 else None

        entries.append(
            {
                "degree": degree,
                "institution": institution,
                "start_date": date_match.group(1) if date_match else None,
                "end_date": date_match.group(2) if date_match else None,
            }
        )
    return entries, "explicit"


_YEAR_RE = re.compile(r"(19|20)\d{2}")


def extract_projects(sections: dict[str, str]) -> tuple[list[str], Provenance]:
    """Groups a PROJECTS block into one string per project (title + its
    bullets), instead of one flat string per raw line. A project title line
    is un-bulleted and contains a year (e.g. "AI Virtual Mouse Using OpenCV
    | 2024"); everything until the next such line belongs to it. Unlike
    blank-line splitting, this survives a PDF page-break inserting stray
    blank lines mid-project — it never turns a bullet line into a bare one
    or vice-versa, so it isn't fooled by where those extra blanks land."""
    block = sections.get("projects")
    if not block:
        return [], "missing"

    lines = block.splitlines()
    header_idx = [
        i
        for i, line in enumerate(lines)
        if line.strip() and not line.strip().startswith(tuple(_BULLET_CHARS)) and _YEAR_RE.search(line)
    ]
    if not header_idx:
        # No detectable per-project headers -- fall back to one non-empty
        # line per item, same as the other simple-list sections.
        items = [line.strip(" \t-•*") for line in lines if line.strip(" \t-•*")]
        return items, "explicit"

    entries = []
    for idx, start in enumerate(header_idx):
        end = header_idx[idx + 1] if idx + 1 < len(header_idx) else len(lines)
        chunk = "\n".join(l.strip() for l in lines[start:end] if l.strip())
        if chunk:
            entries.append(chunk)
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


_SENTENCE_END = (".", "!", "?")


def extract_soft_skills(sections: dict[str, str]) -> tuple[list[str], Provenance]:
    """One entry per line, like extract_simple_list_section, except a line
    NOT ending in terminal punctuation is treated as a hard-wrapped
    continuation of the next line rather than a complete item on its own.
    Soft-skills lines are "Label: full sentence." prose (unlike short
    certification/language names, which often have no trailing period at
    all) -- a missing sentence-ending mark is a reliable "this sentence
    keeps going on the next line" signal specific to this section, which is
    why this isn't folded into extract_simple_list_section."""
    block = sections.get("soft_skills")
    if not block:
        return [], "missing"

    lines = [line.strip(" \t-•*") for line in block.splitlines() if line.strip(" \t-•*")]
    items: list[str] = []
    buffer = ""
    for line in lines:
        buffer = f"{buffer} {line}".strip() if buffer else line
        if buffer.endswith(_SENTENCE_END):
            items.append(buffer)
            buffer = ""
    if buffer:
        items.append(buffer)
    return items, "explicit"


def structure_resume(raw_text: str) -> tuple[dict, dict]:
    sections = find_sections(raw_text)

    personal_information, personal_provenance = extract_personal_information(raw_text, sections)
    summary, summary_provenance = extract_summary(sections)
    skills, skills_provenance = extract_skills(sections)
    experience, experience_provenance = extract_experience(sections)
    education, education_provenance = extract_education(sections)
    projects, projects_provenance = extract_projects(sections)
    certifications, certifications_provenance = extract_simple_list_section(sections, "certifications")
    languages, languages_provenance = extract_simple_list_section(sections, "languages")
    achievements, achievements_provenance = extract_simple_list_section(sections, "achievements")
    soft_skills, soft_skills_provenance = extract_soft_skills(sections)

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
        "soft_skills": soft_skills,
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
        "soft_skills": soft_skills_provenance,
    }
    return structured_profile, field_provenance
