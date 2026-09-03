_LOCKED_EXPERIENCE_FIELDS = ("title", "company", "start_date", "end_date")
_LOCKED_EDUCATION_FIELDS = ("degree", "institution", "start_date", "end_date")


def _reordered_entries(source_list: list, order: list, overrides: dict | None, override_field: str) -> list:
    result = []
    overrides = overrides or {}
    for idx in order:
        if not (isinstance(idx, int) and 0 <= idx < len(source_list)):
            continue
        entry = dict(source_list[idx])
        override = overrides.get(str(idx))
        if override is not None:
            entry[override_field] = override
        result.append(entry)
    return result


def _merge(source: dict, llm_output: dict) -> dict:
    """Reassembles a full structured_profile-shaped dict: rewritable
    fields (summary, experience/project text, skills selection) come from
    llm_output; every locked field (personal_information, employer/dates/
    degree/institution, certifications, languages, achievements) is
    copied verbatim from source and llm_output is never even read for
    those keys — the LLM literally cannot overwrite them through this
    function, regardless of what a rogue response contains."""
    source_experience = source.get("experience") or []
    source_education = source.get("education") or []
    source_projects = source.get("projects") or []

    experience = _reordered_entries(
        source_experience, llm_output.get("experience_order") or [], llm_output.get("experience_descriptions"), "description"
    )
    education = [
        dict(source_education[i])
        for i in (llm_output.get("education_order") or [])
        if isinstance(i, int) and 0 <= i < len(source_education)
    ]

    projects_order = llm_output.get("projects_order") or []
    projects_descriptions = llm_output.get("projects_descriptions") or {}
    projects = []
    for idx in projects_order:
        if not (isinstance(idx, int) and 0 <= idx < len(source_projects)):
            continue
        projects.append(projects_descriptions.get(str(idx), source_projects[idx]))

    skills = llm_output.get("skills")
    if not isinstance(skills, dict):
        skills = source.get("skills") or {}

    summary = llm_output.get("summary")
    if not isinstance(summary, str):
        summary = source.get("summary")

    return {
        "personal_information": source.get("personal_information") or {},
        "summary": summary,
        "education": education,
        "experience": experience,
        "projects": projects,
        "skills": skills,
        "certifications": source.get("certifications") or [],
        "languages": source.get("languages") or [],
        "achievements": source.get("achievements") or [],
    }


def _flatten_skill_strings(skills: dict) -> set[str]:
    flat: set[str] = set()
    for values in (skills or {}).values():
        for item in values or []:
            flat.add(item)
    return flat


def validate_no_fabrication(tailored: dict, source: dict) -> list[str]:
    """Pure safety-net check: every fact in `tailored` must trace back to
    `source`. Returns a list of violation strings (empty = clean)."""
    violations: list[str] = []

    if tailored.get("personal_information") != (source.get("personal_information") or {}):
        violations.append("personal_information was changed")
    for field in ("certifications", "languages", "achievements"):
        if (tailored.get(field) or []) != (source.get(field) or []):
            violations.append(f"{field} was changed")

    source_experience = source.get("experience") or []
    for entry in tailored.get("experience") or []:
        match = any(
            all(entry.get(f) == src.get(f) for f in _LOCKED_EXPERIENCE_FIELDS) for src in source_experience
        )
        if not match:
            violations.append(f"experience entry not found in source: {entry.get('title')!r} at {entry.get('company')!r}")

    source_education = source.get("education") or []
    for entry in tailored.get("education") or []:
        match = any(
            all(entry.get(f) == src.get(f) for f in _LOCKED_EDUCATION_FIELDS) for src in source_education
        )
        if not match:
            violations.append(f"education entry not found in source: {entry.get('degree')!r} at {entry.get('institution')!r}")

    source_project_count = len(source.get("projects") or [])
    if len(tailored.get("projects") or []) > source_project_count:
        violations.append("more project entries than source had")

    source_skills = _flatten_skill_strings(source.get("skills") or {})
    tailored_skills = _flatten_skill_strings(tailored.get("skills") or {})
    invented = tailored_skills - source_skills
    if invented:
        violations.append(f"skills not present in source: {sorted(invented)}")

    return violations
