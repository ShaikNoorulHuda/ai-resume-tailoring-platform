import re
from dataclasses import dataclass

from app.core.evidence import STOPWORDS, content_tokens, stem
from app.core.keywords import _SEGMENT_SPLIT, _fragments, _segment_stems, cv_segments, job_keywords, keyword_coverage

SYNONYMS = {
    "js": "javascript",
    "ts": "typescript",
    "py": "python",
    "k8s": "kubernetes",
    "ml": "machine learning",
    "ai": "artificial intelligence",
    "db": "database",
    "aws": "amazon web services",
    "gcp": "google cloud platform",
    "nlp": "natural language processing",
    "oop": "object oriented programming",
    "api": "application programming interface",
    "ui": "user interface",
    "ux": "user experience",
    "sql": "structured query language",
    "nosql": "non relational database",
    "vm": "virtual machine",
    "cv": "computer vision",
    "llm": "large language model",
}


def _normalize(s: str) -> str:
    cleaned = s.strip().lower()
    return SYNONYMS.get(cleaned, cleaned)


def _tokens(s: str) -> set[str]:
    """Content tokens only: stopwords such as "and"/"with"/"experience"
    never count as overlap, so "R and SQL" does not weakly match every JD
    phrase containing "and". Stemmed, so "LLMs" matches "LLM-based"."""
    return {stem(t) for t in re.findall(r"[a-z0-9+#]+", s.lower()) if t not in STOPWORDS}


def _abbreviation_tokens(text: str) -> set[str]:
    """Tokens of the long form of every known abbreviation in `text`
    ("aws" -> amazon, web, servic; "llms" -> large, language, model). The
    JD side is normalised to the long form, so a resume skill such as
    "AWS (Glue, Athena)" or "Generative AI (LLMs, RAG)" must be expanded the
    same way or it never matches."""
    out: set[str] = set()
    for word in re.findall(r"[a-z0-9+#]+", text.lower()):
        long_form = SYNONYMS.get(word) or (SYNONYMS.get(word[:-1]) if word.endswith("s") else None)
        if long_form:
            out |= _tokens(long_form)
    return out


def _skill_tokens(resume_terms: set[str] | frozenset[str]) -> set[str]:
    """Content tokens of every listed skill, abbreviations expanded."""
    out: set[str] = set()
    for resume_term in resume_terms:
        out |= _tokens(resume_term) | _abbreviation_tokens(resume_term)
    return out


def _status(
    jd_term: str,
    resume_terms: set[str],
    resume_text_tokens: set[str] | None = None,
    skill_tokens: set[str] | frozenset[str] | None = None,
) -> str:
    """strong: the JD term (or its synonym) is a listed skill, or every
    content token of a short JD phrase is covered by the listed skills'
    own tokens ("SQL" is covered by "R and SQL", "Python" by "Python 3").
    weak: at least half its content tokens are covered by the skills list,
    or by the rest of the resume's prose (`resume_text_tokens`).
    missing: otherwise. `skill_tokens` is `_skill_tokens(resume_terms)`,
    passed in by callers that score many terms against one resume."""
    norm = _normalize(jd_term)
    if norm in resume_terms:
        return "strong"
    jd_tokens = _tokens(norm)
    if not jd_tokens:
        return "missing"
    if skill_tokens is None:
        skill_tokens = _skill_tokens(resume_terms)
    covered = jd_tokens & skill_tokens
    if len(jd_tokens) <= 4 and covered == jd_tokens:
        return "strong"
    if len(covered) / len(jd_tokens) >= 0.5:
        return "weak"
    if resume_text_tokens:
        if norm != jd_term.strip().lower():
            # An abbreviation: the prose must name it ("AWS") or spell all of
            # it out -- half of "amazon web services" is just "web services".
            short, long_form = content_tokens(jd_term), content_tokens(norm)
            if (short and short <= resume_text_tokens) or (long_form and long_form <= resume_text_tokens):
                return "weak"
            return "missing"
        stemmed = content_tokens(norm)
        if stemmed and len(stemmed & resume_text_tokens) / len(stemmed) >= 0.5:
            return "weak"
    return "missing"


def _score_terms(
    jd_terms: list[str],
    resume_terms: set[str],
    weight_map: dict[str, float] | None,
    category: str,
    resume_text_tokens: set[str] | None = None,
    skill_tokens: set[str] | frozenset[str] | None = None,
) -> tuple[float, list[dict]]:
    if not jd_terms:
        return 100.0, []

    if skill_tokens is None:
        skill_tokens = _skill_tokens(resume_terms)
    total_weight = 0.0
    matched_weight = 0.0
    requirements = []
    for term in jd_terms:
        weight = (weight_map or {}).get(term, 1.0)
        total_weight += weight
        status = _status(term, resume_terms, resume_text_tokens, skill_tokens)
        if status == "strong":
            matched_weight += weight
        elif status == "weak":
            matched_weight += weight * 0.5
        requirements.append({"text": term, "category": category, "status": status})

    score = (matched_weight / total_weight) * 100 if total_weight else 100.0
    return round(score, 10), requirements


from app.core.timeutil import utcnow

WEIGHTS = {
    "skills": 0.30,
    "experience": 0.20,
    "responsibilities": 0.15,
    "technology": 0.15,
    "education": 0.10,
    "keywords": 0.05,
    "ats_compatibility": 0.05,
}

DEGREE_LEVELS = ["phd", "doctorate", "master", "bachelor", "associate"]
DEGREE_RANK = {"associate": 1, "bachelor": 2, "master": 3, "phd": 4, "doctorate": 4}


def _extract_year(text: str | None) -> int | None:
    if not text:
        return None
    match = re.search(r"(19|20)\d{2}", text)
    return int(match.group(0)) if match else None


def _extract_years_required(text: str) -> int | None:
    match = re.search(r"(\d+)\+?\s*years?", text.lower())
    return int(match.group(1)) if match else None


def _resume_total_years(experience: list[dict]) -> float:
    total = 0.0
    current_year = utcnow().year
    for entry in experience:
        start = _extract_year(entry.get("start_date"))
        end_raw = (entry.get("end_date") or "").strip().lower()
        end = current_year if end_raw in ("present", "current", "") else _extract_year(entry.get("end_date"))
        if start and end and end >= start:
            total += end - start
    return total


def _score_experience(jd_reqs: list[str], resume_experience: list[dict]) -> tuple[float, list[dict]]:
    resume_years = _resume_total_years(resume_experience)
    requirements = []
    total = 0.0
    matched = 0.0
    for req in jd_reqs:
        required_years = _extract_years_required(req)
        if required_years is None:
            continue
        total += 1
        if resume_years >= required_years:
            status = "strong"
            matched += 1
        elif resume_years >= required_years * 0.7:
            status = "weak"
            matched += 0.5
        else:
            status = "missing"
        requirements.append({"text": req, "category": "experience", "status": status})
    score = (matched / total * 100) if total else 100.0
    return round(score, 10), requirements


def _extract_degree_level(text: str) -> str | None:
    lowered = text.lower()
    for level in DEGREE_LEVELS:
        if level in lowered:
            return level
    return None


def _score_education(jd_reqs: list[str], resume_education: list[dict]) -> tuple[float, list[dict]]:
    if not jd_reqs:
        return 100.0, []

    resume_levels = [_extract_degree_level(e.get("degree") or "") for e in resume_education]
    resume_levels = [level for level in resume_levels if level]
    resume_max_rank = max((DEGREE_RANK[level] for level in resume_levels), default=0)

    requirements = []
    total = 0.0
    matched = 0.0
    for req in jd_reqs:
        level = _extract_degree_level(req)
        if level is None:
            continue
        total += 1
        required_rank = DEGREE_RANK[level]
        if resume_max_rank >= required_rank:
            status = "strong"
            matched += 1
        elif resume_max_rank == required_rank - 1:
            status = "weak"
            matched += 0.5
        else:
            status = "missing"
        requirements.append({"text": req, "category": "education", "status": status})
    score = (matched / total * 100) if total else 100.0
    return round(score, 10), requirements


def _score_prose_overlap(jd_phrases: list[str], text: str) -> float:
    return _prose_overlap([content_tokens(phrase) for phrase in jd_phrases], content_tokens(text))


def _prose_overlap(phrase_tokens: list[set[str]], text_tokens: set[str] | frozenset[str]) -> float:
    """`_score_prose_overlap` on already-tokenised phrases and text: the
    share of phrases at least half of whose content tokens appear."""
    if not phrase_tokens:
        return 100.0
    hits = 0
    for tokens in phrase_tokens:
        if not tokens:
            continue
        if len(tokens & text_tokens) / len(tokens) >= 0.5:
            hits += 1
    return round((hits / len(phrase_tokens)) * 100, 10)


def _flatten_skills(profile: dict) -> set[str]:
    skills = profile.get("skills") or {}
    flat = set()
    for category_list in skills.values():
        for item in category_list:
            norm = _normalize(item)
            if norm:
                flat.add(norm)
    return flat


def _experience_text(profile: dict) -> str:
    parts = [profile.get("summary") or ""]
    for entry in profile.get("experience") or []:
        parts.append(entry.get("description") or "")
    return " ".join(parts)


def _full_resume_text(profile: dict) -> str:
    parts = [profile.get("summary") or ""]
    parts.extend(profile.get("key_skills") or [])
    for entry in profile.get("experience") or []:
        parts.append(entry.get("title") or "")
        parts.append(entry.get("company") or "")
        parts.append(entry.get("description") or "")
    for entry in profile.get("education") or []:
        parts.append(entry.get("degree") or "")
        parts.append(entry.get("description") or "")
    for category_list in (profile.get("skills") or {}).values():
        parts.extend(category_list)
    parts.extend(profile.get("projects") or [])
    parts.extend(profile.get("certifications") or [])
    parts.extend(profile.get("achievements") or [])
    parts.extend(profile.get("soft_skills") or [])
    return " ".join(parts)


@dataclass(frozen=True)
class ResumeIndex:
    """Everything compute_match derives from the resume alone, computed once
    so a caller scoring one resume against many jobs (the skill-gap planner)
    doesn't re-tokenise the whole resume for every job. Passing an index
    never changes a score: compute_match builds the same one itself when
    none is given."""

    terms: frozenset[str]
    skill_tokens: frozenset[str]
    text_tokens: frozenset[str]
    segment_stems: tuple[set[str], ...]
    experience_tokens: frozenset[str]


def index_resume(profile: dict) -> ResumeIndex:
    terms = frozenset(_flatten_skills(profile))
    return ResumeIndex(
        terms=terms,
        skill_tokens=frozenset(_skill_tokens(terms)),
        text_tokens=frozenset(content_tokens(_full_resume_text(profile))),
        segment_stems=tuple(_segment_stems(cv_segments(profile))),
        experience_tokens=frozenset(content_tokens(_experience_text(profile))),
    )


def extend_index(index: ResumeIndex, skills: list[str]) -> ResumeIndex:
    """The index of the same profile with `skills` appended to one of its
    skills lists -- equal to `index_resume` of that profile, without
    re-reading the rest of the resume. Skills never touch the experience
    text, so `experience_tokens` carries over. `index` is not modified."""
    new_terms = {_normalize(s) for s in skills if _normalize(s)}
    text_tokens: set[str] = set()
    segments: list[str] = []
    for skill in skills:
        text_tokens |= content_tokens(skill)
        segments += [s for s in _SEGMENT_SPLIT.split(skill) if s.strip()]
    return ResumeIndex(
        terms=index.terms | new_terms,
        skill_tokens=index.skill_tokens | _skill_tokens(new_terms),
        text_tokens=index.text_tokens | text_tokens,
        segment_stems=index.segment_stems + tuple(_segment_stems(segments)),
        experience_tokens=index.experience_tokens,
    )


def compute_match(
    resume_profile: dict,
    jd_analysis: dict,
    index: ResumeIndex | None = None,
    keywords: list[str] | None = None,
) -> dict:
    """`index` must be `index_resume(resume_profile)` (or an equal
    `extend_index` result) and `keywords` must be `job_keywords(jd_analysis)`;
    omit either and it is computed here. Neither ever changes the result."""
    if index is None:
        index = index_resume(resume_profile)
    if keywords is None:
        keywords = job_keywords(jd_analysis)
    resume_terms = set(index.terms)
    resume_text_tokens = set(index.text_tokens)

    # A skill written as a whole sentence ("hands-on experience with vLLM,
    # SGLang or TGI") can never be matched as one term; score its keywords.
    skills_weight_map: dict[str, float] = {}
    for key, weight in (("required_skills", 2.0), ("preferred_skills", 1.0)):
        for s in jd_analysis.get(key, []):
            for term in _atomic(s):
                skills_weight_map.setdefault(term, weight)
    skills_score, skills_reqs = _score_terms(
        list(skills_weight_map.keys()), resume_terms, skills_weight_map, category="skills",
        resume_text_tokens=resume_text_tokens, skill_tokens=index.skill_tokens,
    )

    tech_score, tech_reqs = _score_terms(
        jd_analysis.get("technologies", []), resume_terms, None, category="technology",
        resume_text_tokens=resume_text_tokens, skill_tokens=index.skill_tokens,
    )

    exp_score, exp_reqs = _score_experience(
        jd_analysis.get("experience_requirements", []), resume_profile.get("experience") or []
    )

    edu_score, edu_reqs = _score_education(
        jd_analysis.get("education_requirements", []), resume_profile.get("education") or []
    )

    resp_score = _prose_overlap(
        [content_tokens(phrase) for phrase in jd_analysis.get("responsibilities", [])], index.experience_tokens
    )
    keyword_match = keyword_coverage(list(index.segment_stems), keywords)
    keywords_score = float(keyword_match["score"])
    ats_score = round((skills_score + keywords_score) / 2, 10)

    categories = {
        "skills": round(skills_score),
        "experience": round(exp_score),
        "education": round(edu_score),
        "technology": round(tech_score),
        "keywords": round(keywords_score),
        "responsibilities": round(resp_score),
        "ats_compatibility": round(ats_score),
    }
    overall_score = round(sum(categories[c] * WEIGHTS[c] for c in WEIGHTS))
    requirements = skills_reqs + tech_reqs + exp_reqs + edu_reqs

    return {
        "overall_score": overall_score,
        "categories": categories,
        "requirements": requirements,
        "keyword_match": keyword_match,
    }


def _atomic(term: str) -> list[str]:
    """Short skills stay as written; sentence-length ones become keywords."""
    if len(term.split()) <= 4:
        return [term]
    return _fragments(term, curated=False) or [term]
