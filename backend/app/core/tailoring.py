import json

from app.core.llm_provider import LLMProvider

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
        if isinstance(override, str):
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
        override = projects_descriptions.get(str(idx))
        projects.append(override if isinstance(override, str) else source_projects[idx])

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
        "soft_skills": source.get("soft_skills") or [],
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
    for field in ("certifications", "languages", "achievements", "soft_skills"):
        if (tailored.get(field) or []) != (source.get(field) or []):
            violations.append(f"{field} was changed")

    source_experience = source.get("experience") or []
    for entry in tailored.get("experience") or []:
        match = any(
            all(entry.get(f) == src.get(f) for f in _LOCKED_EXPERIENCE_FIELDS) for src in source_experience
        )
        if not match:
            violations.append(f"experience entry not found in source: {entry.get('title')!r} at {entry.get('company')!r}")

    if len(tailored.get("experience") or []) > len(source_experience):
        violations.append("more experience entries than source had")

    source_education = source.get("education") or []
    for entry in tailored.get("education") or []:
        match = any(
            all(entry.get(f) == src.get(f) for f in _LOCKED_EDUCATION_FIELDS) for src in source_education
        )
        if not match:
            violations.append(f"education entry not found in source: {entry.get('degree')!r} at {entry.get('institution')!r}")

    if len(tailored.get("education") or []) > len(source_education):
        violations.append("more education entries than source had")

    source_project_count = len(source.get("projects") or [])
    if len(tailored.get("projects") or []) > source_project_count:
        violations.append("more project entries than source had")

    source_skills = _flatten_skill_strings(source.get("skills") or {})
    tailored_skills = _flatten_skill_strings(tailored.get("skills") or {})
    invented = tailored_skills - source_skills
    if invented:
        violations.append(f"skills not present in source: {sorted(invented)}")

    return violations


SYSTEM_PROMPT = """You are a resume tailoring assistant. You will be given a job description's structured analysis and a list of the candidate's existing resume content, each item identified by its index. Rewrite ONLY what is provided to make it more relevant to the job.

Rules:
- Do not invent new companies, job titles, dates, degrees, institutions, or skills not already listed.
- You may rewrite the professional summary.
- You may rewrite experience and project text to emphasize relevant work, using only facts implied by the original text.
- You may reorder experience, education, and project entries by index (most relevant first).
- You may omit an entry by leaving its index out of the corresponding "_order" list.
- You may reorder or recategorize skills, but only using skill strings that already appear in the provided skills list — never add a new skill string.

Evidence and terminology:
- When the job description's exact wording ("machine learning pipelines", "cross-functional collaboration", "model evaluation", etc.) truthfully describes something the candidate's original text already implies, use that exact wording instead of a paraphrase.
- For any skill genuinely evidenced in an experience or project entry, make sure that entry's rewritten text actually names the skill/technology — don't leave a real technology's only appearance in the skills list when the original text already shows it being used.
- Prefer concrete phrasing (technology + action + purpose, e.g. "Developed NLP models using PyTorch for text classification") over a bare technology name or a generic claim.
- Never write these filler words: passionate, results-driven, dynamic, innovative, motivated, synergy, enthusiastic, hard-working.
- Do not repeat the same keyword in every bullet — repetition across summary/experience/skills is fine, stuffing one bullet with unrelated keywords is not.
- Every rewritten sentence must remain something the candidate could defend in an interview — do not upgrade scope, scale, or seniority beyond what the original text says.

Return ONLY a JSON object with exactly these keys:
summary (string), experience_order (list of integers), experience_descriptions (object mapping index-as-string to new text, only for indices you changed), education_order (list of integers), projects_order (list of integers), projects_descriptions (object mapping index-as-string to new text, only for indices you changed), skills (object with the same category keys you were given, each a list of strings drawn only from the skills you were given).

Do not include any text outside the JSON object — no markdown code fences, no explanation, just the raw JSON object."""


class TailoringError(Exception):
    """Raised when the LLM response can't be parsed/merged into a valid, fabrication-free tailored profile."""


def _build_user_prompt(resume_profile: dict, jd_analysis: dict) -> str:
    experience = [
        {"index": i, "description": e.get("description")}
        for i, e in enumerate(resume_profile.get("experience") or [])
    ]
    projects = [
        {"index": i, "text": p}
        for i, p in enumerate(resume_profile.get("projects") or [])
    ]
    payload = {
        "job_description_analysis": jd_analysis,
        "summary": resume_profile.get("summary"),
        "experience": experience,
        "education_count": len(resume_profile.get("education") or []),
        "projects": projects,
        "skills": resume_profile.get("skills") or {},
    }
    return json.dumps(payload)


_MAX_ATTEMPTS = 2  # LLM output is stochastic -- a JSON-parse glitch or an
# invented skill (a smaller/local model ignoring the "never add a new skill
# string" rule) often doesn't repeat on a fresh completion, so one retry
# clears most of these without the caller ever seeing an error.


async def _generate_tailored_profile_once(llm: LLMProvider, resume_profile: dict, jd_analysis: dict, user_prompt: str) -> dict:
    try:
        response = await llm.complete(system=SYSTEM_PROMPT, user=user_prompt, max_tokens=4096)
    except Exception as exc:
        raise TailoringError(f"LLM request failed: {exc}") from exc
    cleaned = response.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()

    try:
        llm_output = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise TailoringError(f"LLM response was not valid JSON: {exc}") from exc
    if not isinstance(llm_output, dict):
        raise TailoringError("LLM response was not a JSON object")

    tailored = _merge(resume_profile, llm_output)
    violations = validate_no_fabrication(tailored, resume_profile)
    if violations:
        raise TailoringError("Tailored resume failed fabrication check: " + "; ".join(violations))

    return tailored


async def generate_tailored_profile(llm: LLMProvider, resume_profile: dict, jd_analysis: dict) -> dict:
    user_prompt = _build_user_prompt(resume_profile, jd_analysis)
    last_error: TailoringError | None = None
    for attempt in range(_MAX_ATTEMPTS):
        try:
            return await _generate_tailored_profile_once(llm, resume_profile, jd_analysis, user_prompt)
        except TailoringError as exc:
            last_error = exc
    raise last_error
