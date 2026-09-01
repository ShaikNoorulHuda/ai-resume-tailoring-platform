import re

ACTION_VERBS = {
    "led", "built", "designed", "improved", "managed", "developed", "created",
    "implemented", "launched", "increased", "decreased", "reduced", "optimized",
    "architected", "delivered", "drove", "spearheaded", "established", "automated",
    "migrated", "scaled", "mentored", "coordinated", "reduced",
}


def _has_metric_or_verb(bullet: str) -> bool:
    if re.search(r"\d", bullet):
        return True
    first_word_match = re.match(r"[a-zA-Z]+", bullet.strip())
    if first_word_match and first_word_match.group(0).lower() in ACTION_VERBS:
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
        bullets.extend(line.strip() for line in description.split("\n") if line.strip())

    if bullets:
        quantified = sum(1 for bullet in bullets if _has_metric_or_verb(bullet))
        fraction = quantified / len(bullets)
        points += 25 * fraction
        if fraction < 0.5:
            issues.append({
                "check": "quantified_bullets",
                "message": f"{quantified} of {len(bullets)} experience bullets have no metric or action verb",
                "severity": "warning",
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
