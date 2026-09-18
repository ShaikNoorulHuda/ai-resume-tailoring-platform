import re

from app.core.evidence import stem
from app.core.resume_text import split_bullets

# Stemmed so "Analysed", "Analyzing" and "Analyse" all count. Present and
# past forms both appear on real resumes (current role vs previous roles).
_ACTION_VERBS_RAW = """
led lead built build designed design improved improve managed manage developed develop created create
implemented implement launched launch increased increase decreased decrease reduced reduce optimised optimized
optimise optimize architected architect delivered deliver drove drive spearheaded spearhead established establish
automated automate migrated migrate scaled scale mentored mentor coordinated coordinate analysed analyzed analyse
analyze evaluated evaluate engineered engineer deployed deploy integrated integrate maintained maintain monitored
monitor supported support collaborated collaborate communicated communicate presented present researched research
trained train tested test validated validate documented document authored author owned own executed execute
streamlined streamline accelerated accelerate enhanced enhance transformed transform modernised modernized
refactored refactor resolved resolve diagnosed diagnose investigated investigate identified identify defined define
planned plan prioritised prioritized negotiated negotiate partnered partner facilitated facilitate championed
champion pioneered pioneer initiated initiate orchestrated orchestrate standardised standardized consolidated
consolidate generated generate produced produce achieved achieve exceeded exceed surpassed surpass secured secure
translated translate visualised visualized visualise visualize modelled modeled fine-tuned finetuned tuned tune
benchmarked benchmark profiled profile shipped ship contributed contribute conducted conduct performed perform
processed process programmed program configured configure applied apply utilised utilized leveraged leverage
""".split()
ACTION_VERBS = {stem(v) for v in _ACTION_VERBS_RAW} | set(_ACTION_VERBS_RAW)


def _has_metric_or_verb(bullet: str) -> bool:
    if re.search(r"\d", bullet):
        return True
    first_word_match = re.search(r"[a-zA-Z][a-zA-Z\-]*", bullet)
    if first_word_match:
        word = first_word_match.group(0).lower()
        if word in ACTION_VERBS or stem(word) in ACTION_VERBS:
            return True
    return False


def compute_ats_score(profile: dict) -> dict:
    issues: list[dict] = []
    points = 0.0

    personal = profile.get("personal_information") or {}
    if personal.get("email") and personal.get("phone"):
        points += 20
    else:
        issues.append({"check": "contact_info", "message": "Missing email or phone number", "severity": "warning"})

    experience = profile.get("experience") or []
    education = profile.get("education") or []
    skills = profile.get("skills") or {}
    has_skills = any(skills.get(category) for category in skills)
    if experience and education and has_skills:
        points += 25
    else:
        missing = [
            name
            for name, present in [("experience", bool(experience)), ("education", bool(education)), ("skills", has_skills)]
            if not present
        ]
        issues.append({"check": "core_sections", "message": f"Missing section(s): {', '.join(missing)}", "severity": "warning"})

    summary = (profile.get("summary") or "").strip()
    if summary:
        points += 10
    else:
        issues.append({"check": "summary", "message": "No professional summary found", "severity": "warning"})

    descriptions = [e.get("description") for e in experience if e.get("description")]
    bullets = []
    for description in descriptions:
        bullets.extend(split_bullets(description))

    if bullets:
        quantified = sum(1 for bullet in bullets if _has_metric_or_verb(bullet))
        fraction = quantified / len(bullets)
        points += 25 * fraction
        if fraction < 0.5:
            issues.append({
                "check": "quantified_bullets",
                "message": f"{len(bullets) - quantified} of {len(bullets)} experience bullets have no metric or action verb",
                "severity": "warning",
            })
        overlong = sum(1 for bullet in bullets if len(bullet.split()) > 40)
        if overlong:
            issues.append({
                "check": "bullet_length",
                "message": f"{overlong} experience bullet(s) exceed 40 words; ATS parsers and recruiters skim best at 15-30",
                "severity": "info",
            })
    else:
        issues.append({"check": "quantified_bullets", "message": "No experience bullet points found", "severity": "warning"})

    total_length = len(summary) + sum(len(d or "") for d in descriptions)
    if 200 <= total_length <= 6000:
        points += 10
    else:
        issues.append({"check": "length", "message": "Resume content looks too short or too long", "severity": "warning"})

    empty_experience = sum(1 for e in experience if not any([e.get("title"), e.get("company"), e.get("description")]))
    empty_education = sum(1 for e in education if not any([e.get("degree"), e.get("institution")]))
    if empty_experience == 0 and empty_education == 0:
        points += 10
    else:
        issues.append({"check": "empty_entries", "message": "Some experience or education entries are empty", "severity": "warning"})

    return {"score": round(points), "issues": issues}
