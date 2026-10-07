import re
from typing import Literal

from app.core.resume_text import join_bullets, join_project, split_bullets, strip_bullet

Provenance = Literal["explicit", "inferred", "missing"]

_SECTION_HEADERS: dict[str, list[str]] = {
    "experience": [
        "EXPERIENCE", "WORK EXPERIENCE", "PROFESSIONAL EXPERIENCE", "EMPLOYMENT", "EMPLOYMENT HISTORY",
        "WORK HISTORY", "CAREER HISTORY", "RELEVANT EXPERIENCE",
    ],
    "education": ["EDUCATION", "ACADEMIC BACKGROUND", "EDUCATION & QUALIFICATIONS", "QUALIFICATIONS", "ACADEMICS"],
    "skills": ["SKILLS", "TECHNICAL SKILLS", "CORE SKILLS", "KEY SKILLS", "CORE COMPETENCIES", "TECHNOLOGIES", "TECHNICAL PROFICIENCIES"],
    "projects": ["PROJECTS", "KEY PROJECTS", "PERSONAL PROJECTS", "ACADEMIC PROJECTS", "SELECTED PROJECTS"],
    "certifications": ["CERTIFICATIONS", "CERTIFICATES", "CERTIFICATIONS & TRAINING", "LICENSES & CERTIFICATIONS"],
    "summary": [
        "SUMMARY", "PROFILE", "OBJECTIVE", "CAREER OBJECTIVE", "PROFESSIONAL SUMMARY", "CAREER SUMMARY",
        "PROFESSIONAL PROFILE", "EXECUTIVE SUMMARY", "ABOUT ME", "ABOUT", "PERSONAL STATEMENT", "CAREER PROFILE",
        "PERSONAL PROFILE",
    ],
    "languages": ["LANGUAGES"],
    "achievements": ["ACHIEVEMENTS", "AWARDS", "HONOURS", "HONORS", "AWARDS & ACHIEVEMENTS", "ACHIEVEMENTS & AWARDS"],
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


def _normalize_header(line: str) -> str:
    """A header line may carry a trailing colon, a leading bullet/space, or
    decorative underscores/dashes; none of that makes it a different
    header."""
    cleaned = line.strip().strip("_-=—–|:• 	").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.upper()


def find_sections(raw_text: str) -> dict[str, str]:
    """Splits raw_text into named blocks by locating known section headers.
    A "header line" is a standalone line (after stripping) that matches one
    of the known keywords case-insensitively. Returns {section_key: block_text}
    for every section actually found; a key absent from the result means
    that section's header was never found."""
    lines = raw_text.splitlines()
    header_line_to_key: dict[int, str] = {}
    for i, line in enumerate(lines):
        stripped = _normalize_header(line)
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
        paragraph = re.sub(r"\s+", " ", block).strip()
        return paragraph, "explicit"
    return None, "missing"


_SKILL_COMMA_RE = re.compile(r",(?![^(]*\))")  # never splits a comma inside "(...)"
_SKILL_LABEL_LINE_RE = re.compile(r"^([A-Za-z][A-Za-z&/ ,-]{2,50}):\s*(.*)$")

SKILL_CATEGORY_KEYS = ("programming", "data", "cloud", "ai_ml", "databases", "tools")

# Heading words -> category. Checked in order; first hit wins.
_HEADING_CATEGORY_RULES: list[tuple[tuple[str, ...], str]] = [
    (("database", "sql", "storage", "warehouse"), "databases"),
    (("cloud", "platform", "infra", "devops", "deployment"), "cloud"),
    (("machine learning", "deep learning", "ai", "ml", "nlp", "framework", "librar", "model"), "ai_ml"),
    (("data", "pipeline", "analytics", "etl", "engineering"), "data"),
    (("program", "language", "coding", "development"), "programming"),
    (("tool", "visual", "report", "other", "soft", "misc", "version"), "tools"),
]

# Item words -> category, consulted before the heading so a "Programming
# & AI Development" block still files TensorFlow under ai_ml.
_ITEM_CATEGORY_RULES: list[tuple[tuple[str, ...], str]] = [
    (("azure", "aws", "amazon web", "gcp", "google cloud", "databricks", "kubernetes", "docker", "terraform", "devops", "ci/cd", "mlops", "sagemaker", "vertex"), "cloud"),
    (("sql server", "postgres", "mysql", "mongodb", "snowflake", "bigquery", "redshift", "oracle", "sqlite", "nosql", "dynamodb", "cassandra", "redis", "elasticsearch", "database"), "databases"),
    (("machine learning", "deep learning", "neural", "nlp", "natural language", "generative", "llm", "rag", "transformer", "tensorflow", "pytorch", "keras", "scikit", "sklearn", "xgboost", "lightgbm", "hugging", "langchain", "opencv", "computer vision", "mlflow", "model evaluation", "hyperparameter", "bert", "gpt", "reinforcement"), "ai_ml"),
    (("pandas", "numpy", "spark", "pyspark", "airflow", "kafka", "hadoop", "dbt", "etl", "pipeline", "feature engineering", "data prep", "data cleaning", "data wrangling", "data engineering", "data modelling", "data modeling", "data quality", "data warehous"), "data"),
    (("python", "java", "scala", "c++", "c#", "javascript", "typescript", "golang", "rust", "matlab", "bash", "shell", "r and", " r,", "r,", "sql", "html", "css", "react", "node", "fastapi", "django", "flask"), "programming"),
    (("power bi", "tableau", "matplotlib", "seaborn", "plotly", "excel", "looker", "git", "jira", "confluence", "linux", "jupyter", "vs code", "postman", "streamlit", "dash"), "tools"),
]


def _category_for_heading(heading: str | None) -> str | None:
    if not heading:
        return None
    lowered = heading.lower()
    for needles, category in _HEADING_CATEGORY_RULES:
        if any(n in lowered for n in needles):
            return category
    return None


def _category_for_item(item: str) -> str | None:
    lowered = f" {item.lower()} "
    for needles, category in _ITEM_CATEGORY_RULES:
        if any(n in lowered for n in needles):
            return category
    return None


def classify_skill(item: str, heading: str | None = None) -> str:
    return _category_for_item(item) or _category_for_heading(heading) or "tools"


def _split_skill_line(content: str) -> list[str]:
    pieces = []
    for piece in _SKILL_COMMA_RE.split(content):
        # `\s{2,}` also splits on a run of 2+ spaces -- a two-column/table-style
        # PDF layout can lose a real line break during text extraction, leaving
        # exactly that (no comma, no newline) between one skill and the next
        # section's own sub-heading. Every genuine multi-word skill seen in
        # practice uses a single space, so this never splits a real skill name.
        pieces.extend(re.split(r"\s{2,}", piece))
    return [p.strip(" \t") for p in pieces if p.strip(" \t")]


def _empty_skills() -> dict[str, list[str]]:
    return {key: [] for key in SKILL_CATEGORY_KEYS}


def extract_skills(sections: dict[str, str]) -> tuple[dict, Provenance]:
    """Reads a skills block laid out as any mix of:
      - "Heading" line followed by bulleted items
      - "Heading: a, b, c" label lines
      - flat "a, b, c" comma lists
    and files each skill under one of the six fixed categories, using the
    item's own name first and its heading second."""
    skills = _empty_skills()
    block = sections.get("skills")
    if not block:
        return skills, "missing"

    lines = [l for l in block.splitlines() if l.strip()]
    has_bullets = any(line.strip().startswith(tuple(_BULLET_CHARS)) for line in lines)
    seen: set[str] = set()

    def add(item: str, heading: str | None) -> None:
        cleaned = item.strip(" 	-•*:")
        if not cleaned or cleaned.lower() in seen:
            return
        seen.add(cleaned.lower())
        skills[classify_skill(cleaned, heading)].append(cleaned)

    heading: str | None = None
    for line in lines:
        stripped = line.strip()
        is_bullet = stripped.startswith(tuple(_BULLET_CHARS))
        content = stripped.lstrip(_BULLET_CHARS + " 	")
        label_match = _SKILL_LABEL_LINE_RE.match(content)
        if label_match and not is_bullet:
            # "Programming: Python, SQL" -- label is the heading, rest are items.
            heading = label_match.group(1).strip()
            for item in _split_skill_line(label_match.group(2)):
                add(item, heading)
            continue
        if has_bullets and not is_bullet:
            # Bulleted layout: a bare line is a category sub-heading, not a skill.
            heading = content.rstrip(":").strip()
            continue
        for item in _split_skill_line(content):
            add(item, heading)

    return skills, "inferred"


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
# Each date may sit in [brackets] or (parens) — "[Sep 2024] – [Present]" is
# a common UK Word template — and the brackets are part of the match so
# _remove_date_range strips them with the dates.
_DATE_RANGE_RE = re.compile(
    r"[\[(]?\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*\d{4}|\d{1,2}/\d{4}|\d{4})[\])]?"
    r"\s*(?:-|–|—|to)\s*"
    r"[\[(]?((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*\d{4}|\d{1,2}/\d{4}|\d{4}|Present|Current)\b[\])]?",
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


def _bullets(lines: list[str], paragraph_lines: bool) -> list[str]:
    """Bullet texts for a description block. PDF text hard-wraps, so a
    glyph-less line may continue the previous bullet (split_bullets decides).
    Word paragraphs never wrap, so there every line is its own bullet."""
    if paragraph_lines:
        return [b for b in (strip_bullet(line) for line in lines) if b]
    return split_bullets("\n".join(lines))


def extract_experience(sections: dict[str, str], *, paragraph_lines: bool = False) -> tuple[list[dict], Provenance]:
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
                # Marked ("• " per bullet), the form every other writer uses,
                # so the boundaries found here survive later splits.
                "description": join_bullets(_bullets(description_lines, paragraph_lines)),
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
        # Everything after the header/institution lines is a free-text
        # description (modules, thesis, focus areas) -- a real part of the
        # resume that was previously thrown away.
        if date_line_index == 0:
            description_lines = lines[1:]
        elif date_line_index is not None:
            description_lines = lines[date_line_index + 1 :]
        else:
            description_lines = lines[2:]
        description = re.sub(r"\s+", " ", " ".join(strip_bullet(l) for l in description_lines)).strip() or None
        if date_line_index == 0 and date_match:
            # Degree, institution and dates all on one line (e.g. "MSc Data
            # Science, University of Aberdeen | 2024 - 2025") -- lines[1] is
            # already the description paragraph, not an institution line.
            # Pull institution out of the header itself: the common
            # "<degree>, <institution>" convention, split on the last comma.
            # "<degree> – <institution>" is checked first: an institution
            # name may itself hold a comma ("University of X, London").
            header = _remove_date_range(lines[0], date_match)
            dash_parts = re.split(r"\s[-–]\s", header, maxsplit=1)
            if len(dash_parts) == 2:
                degree, institution = dash_parts[0].strip(), dash_parts[1].strip()
            elif "," in header:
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
                "description": description,
            }
        )
    return entries, "explicit"


_YEAR_RE = re.compile(r"(19|20)\d{2}")
_PROJECT_TITLE_MAX_CHARS = 100


def _prose_title_indices(lines: list[str]) -> list[int]:
    """Project titles with no year, in a block whose bullets are full
    sentences (a Word export loses the bullet glyphs, so every line is
    bare). A title is a short, un-bulleted line that starts with a capital,
    doesn't end a sentence, follows a finished sentence (so the first half
    of a hard-wrapped bullet never counts) and is followed by a line that
    starts with a capital or glyph (so the wrap's lower-case continuation
    rules it out too). Only trusted when the block opens with a title and
    has at least two; otherwise [] and the caller keeps one item per line."""
    rows = [(i, line.strip()) for i, line in enumerate(lines) if line.strip()]
    titles = []
    for n, (i, text) in enumerate(rows):
        prev = rows[n - 1][1] if n else None
        nxt = rows[n + 1][1] if n + 1 < len(rows) else None
        if (
            len(text) <= _PROJECT_TITLE_MAX_CHARS
            and not text.startswith(tuple(_BULLET_CHARS))
            and (text[0].isupper() or text[0].isdigit())
            and not text.endswith((".", "!", "?", ":", ";", ","))
            and (prev is None or prev.endswith(_SENTENCE_END))
            and nxt is not None
            and (nxt[0].isupper() or nxt.startswith(tuple(_BULLET_CHARS)))
        ):
            titles.append(i)
    if len(titles) < 2 or titles[0] != rows[0][0]:
        return []
    return titles


def extract_projects(sections: dict[str, str], *, paragraph_lines: bool = False) -> tuple[list[str], Provenance]:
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
    ] or _prose_title_indices(lines)
    if not header_idx:
        # No detectable per-project headers -- fall back to one non-empty
        # line per item, same as the other simple-list sections.
        items = [line.strip(" \t-•*") for line in lines if line.strip(" \t-•*")]
        return items, "explicit"

    entries = []
    for idx, start in enumerate(header_idx):
        end = header_idx[idx + 1] if idx + 1 < len(header_idx) else len(lines)
        body = [l.strip() for l in lines[start + 1 : end] if l.strip()]
        entries.append(join_project(strip_bullet(lines[start]), _bullets(body, paragraph_lines)))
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
_SOFT_SKILL_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z][A-Za-z&/ -]{1,40}:\s)")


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
    joined: list[str] = []
    buffer = ""
    for line in lines:
        buffer = f"{buffer} {line}".strip() if buffer else line
        if buffer.endswith(_SENTENCE_END):
            joined.append(buffer)
            buffer = ""
    if buffer:
        joined.append(buffer)
    # A PDF line-wrap can glue two labelled items onto one extracted line
    # ("Collaboration: ... solutions. Stakeholder Management: ..."); a
    # capitalised "Label:" right after a sentence end starts a new item.
    items: list[str] = []
    for item in joined:
        items.extend(p.strip() for p in _SOFT_SKILL_SPLIT_RE.split(item) if p.strip())
    return items, "explicit"


def structure_resume(raw_text: str, *, paragraph_lines: bool = False) -> tuple[dict, dict]:
    """`paragraph_lines`: the text has one paragraph per line and is never
    hard-wrapped (Word documents), so each description line is one bullet."""
    sections = find_sections(raw_text)

    personal_information, personal_provenance = extract_personal_information(raw_text, sections)
    summary, summary_provenance = extract_summary(sections)
    skills, skills_provenance = extract_skills(sections)
    experience, experience_provenance = extract_experience(sections, paragraph_lines=paragraph_lines)
    education, education_provenance = extract_education(sections)
    projects, projects_provenance = extract_projects(sections, paragraph_lines=paragraph_lines)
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
