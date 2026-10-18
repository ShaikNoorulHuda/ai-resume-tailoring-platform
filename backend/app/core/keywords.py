"""Job keywords: the short, job-specific terms an ATS scans a CV for.

A job-description analysis often stores skills as whole sentences ("hands-on
experience with LLM serving frameworks such as vLLM, SGLang ...") and its
`keywords` list can be a bag of single words ("closely", "hiring"). Scoring
a CV against either mostly measures noise, so this module reduces the
analysis to 1-4 word keywords (tools, methods, concepts) and measures how
many of them a CV actually contains.

Everything here is deterministic: no model call, same answer every time.
"""

from __future__ import annotations

import re

from app.core.evidence import _TECH_LIKE_RE, raw_tokens, stem

_LEAD_INS = re.compile(
    r"^(?:(?:strong|solid|proven|deep|good|excellent|hands-on|practical|working|demonstrable|extensive|using|use of)\s+)*"
    r"(?:(?:experience|expertise|knowledge|understanding|familiarity|proficiency|background|skills?)\s+(?:with|in|of|using)\s+)?"
    r"(?:(?:the|a|an)\s+)?",
    re.IGNORECASE,
)
# Sentence skills are split on list punctuation and list phrases only, never
# on a bare "and": that would turn "machine learning and data" into noise.
_SPLIT = re.compile(r",|;|\(|\)|:|\bincluding\b|\bsuch as\b|\be\.g\.|\bi\.e\.|\bversus\b|\bvs\.?", re.IGNORECASE)
_LEADING_CONJ = re.compile(r"^(?:(?:and|or|as well as|for|with|in|of|to|on|across|within)\s+)+", re.IGNORECASE)
# Describing words dropped from the front of a fragment ("rigorous
# benchmarking" -> "benchmarking"). Nouns such as "data" or "machine" are
# never dropped: "data preparation" and "machine learning" are skills.
_LEADING_ADJ = frozenset(
    "rigorous scientific reproducible reliable robust scalable efficient modern latest current strong good "
    "excellent deep solid proven cutting-edge high-impact large-scale advanced".split()
)

# Only true function words are ignored when matching, so "attention variants"
# is never satisfied by "Attention to Detail".
_FUNCTION = frozenset("a an the and or of for to in on with by at as from into via".split())

# Words that never make a keyword on their own: they describe a job, not a skill.
_GENERIC = frozenset(
    """
    approach system solution ability environment team stakeholder business role company firm work task way
    level range variety number area focus impact result idea tool tooling latest current future modern
    cutting-edge high-impact scientific rigorous reproducible measurement reliable robust scalable efficient
    efficiency cost capability hardware engineer researcher research communication written verbal
    hiring closely evaluate familiarity experience knowledge skill
    strong good excellent deep understanding develop design build support deliver maintain improve
    """.split()
)
# Real skill words only when combined ("machine learning", "data
# engineering"); on their own they are noise.
_SINGLE_NOISE = frozenset("learning building engineering data model models machine testing".split())

_MAX_WORDS = 4


def _stems(text: str) -> set[str]:
    out: set[str] = set()
    for tok in raw_tokens(text):
        for piece in [tok] + tok.split("-"):
            piece = piece.lower().strip(".")
            if piece and piece not in _FUNCTION:
                out.add(stem(piece))
    return out


def _clean(fragment: str) -> str:
    frag = re.sub(r"\s+", " ", fragment).strip(" .-–—'\"")
    frag = _LEADING_CONJ.sub("", frag)
    frag = _LEAD_INS.sub("", frag).strip(" .-–—")
    frag = re.sub(r"\s+(?:skills?|experience|knowledge|frameworks?|ecosystem|techniques?|tools|librar(?:y|ies)|concepts|principles|practices)$", "", frag, flags=re.IGNORECASE)
    # drop leading describing words ("rigorous benchmarking" -> "benchmarking")
    words = frag.split(" ")
    while len(words) > 1 and words[0].lower() in _LEADING_ADJ:
        words = words[1:]
    return " ".join(words).strip(" .-–—")


def _is_keyword(phrase: str, curated: bool) -> bool:
    words = raw_tokens(phrase)
    if not words or len(words) > _MAX_WORDS:
        return False
    meaningful = [w for w in words if w.lower() not in _FUNCTION]
    if not meaningful or all(stem(w.lower()) in _GENERIC or w.lower() in _GENERIC for w in meaningful):
        return False
    if len(meaningful) > 1 or curated:
        return True
    word = meaningful[0]
    if word.lower() in _SINGLE_NOISE:
        return False
    # A lone word counts only if it names something: a product/acronym
    # ("PyTorch", "CUDA", "Python") or a technical method ("benchmarking").
    return bool(
        _TECH_LIKE_RE.match(word)
        or any(ch.isupper() for ch in word)
        or (len(word) >= 7 and re.search(r"(?:ing|isation|ization|ation)$", word.lower()))
    )


def _fragments(term: str, curated: bool) -> list[str]:
    whole = _clean(term)
    if _is_keyword(whole, curated):
        return [whole]
    out = []
    for piece in _SPLIT.split(term):
        # "or" never joins one skill name; "and" only splits a fragment that
        # is too long to be one keyword ("benchmarking and optimising ...").
        for sub in re.split(r"\bor\b", piece, flags=re.IGNORECASE):
            parts = [sub] if len(raw_tokens(_clean(sub))) <= _MAX_WORDS else re.split(r"\band\b", sub, flags=re.IGNORECASE)
            for part in parts:
                part = _clean(part)
                if _is_keyword(part, curated):
                    out.append(part)
    return out


# Abbreviation <-> long form, as stems. A CV that says "NLP" has the keyword
# "Natural Language Processing" and vice versa.
_EQUIVALENT = {
    "llm": {"large", "language", "model"},
    "nlp": {"natural", "language", "process"},
    "ml": {"machine", "learn"},
    "ai": {"artificial", "intelligence"},
    "cv": {"computer", "vision"},
}


def _expand(stems: set[str]) -> set[str]:
    out = set(stems)
    for abbr, long_form in _EQUIVALENT.items():
        if long_form <= out:
            out -= long_form
            out.add(abbr)
    return out


def job_keywords(jd_analysis: dict, limit: int = 30) -> list[str]:
    """Keywords in the job's own wording, most important first: the
    analyser's curated `ats_keywords` when present, then technologies,
    required and preferred skills, and keywords, each reduced to 1-4 word
    terms. Deduplicated so "LLMs" and "large language models (LLMs)" count
    once."""
    ordered: list[str] = []
    for key in ("ats_keywords", "technologies", "required_skills", "preferred_skills", "keywords"):
        for term in jd_analysis.get(key) or []:
            if isinstance(term, str):
                ordered.extend(_fragments(term, curated=key == "ats_keywords"))
    seen: list[frozenset[str]] = []
    result: list[str] = []
    for phrase in ordered:
        full = _expand(_stems(phrase))
        # compare on the skill words only: "benchmarking and reproducible
        # measurement" is the same keyword as "benchmarking"
        key = frozenset(full - _GENERIC) or frozenset(full)
        if not key or any(key == s for s in seen):
            continue
        seen.append(key)
        result.append(phrase)
        if len(result) >= limit:
            break
    return result


_SEGMENT_SPLIT = re.compile(r"\n+|(?<=[.;!?])\s+|\s+\|\s+")


def cv_segments(profile: dict) -> list[str]:
    """Every sentence, bullet and single skill of a profile as its own
    segment, so a multi-word keyword only counts when its words appear
    together ("performance engineering" is not evidenced by "Performance
    Monitoring" in one skill and "Feature Engineering" in another)."""
    parts: list[str] = [profile.get("summary") or ""]
    parts += [k for k in profile.get("key_skills") or [] if isinstance(k, str)]
    for entry in profile.get("experience") or []:
        parts += [entry.get("title") or "", entry.get("company") or "", entry.get("description") or ""]
    for entry in profile.get("education") or []:
        parts += [entry.get("degree") or "", entry.get("description") or ""]
    parts += [p for p in profile.get("projects") or [] if isinstance(p, str)]
    for values in (profile.get("skills") or {}).values():
        parts += [s for s in values or [] if isinstance(s, str)]
    for key in ("certifications", "achievements", "soft_skills", "languages"):
        parts += [s for s in profile.get(key) or [] if isinstance(s, str)]
    for evidence in (profile.get("skill_evidence") or {}).values():
        if isinstance(evidence, dict):
            parts += [s for s in (evidence.get("skills") or []) + (evidence.get("notes") or []) if isinstance(s, str)]
    segments: list[str] = []
    for part in parts:
        segments += [s for s in _SEGMENT_SPLIT.split(part) if s.strip()]
    return segments


def _segment_stems(segments: list[str] | str) -> list[set[str]]:
    if isinstance(segments, str):
        segments = [s for s in _SEGMENT_SPLIT.split(segments) if s.strip()]
    return [_expand(_stems(s)) for s in segments]


def keyword_present(keyword: str, segments: list[str] | str | list[set[str]]) -> bool:
    """True when every word of `keyword` occurs within one segment (one
    sentence, bullet or skill) of the CV. Abbreviations and long forms
    count as the same ("NLP" = "Natural Language Processing")."""
    need = _expand(_stems(keyword))
    if not need:
        return False
    seg_stems = segments if segments and isinstance(segments, list) and isinstance(segments[0], set) else _segment_stems(segments)  # type: ignore[arg-type]
    return any(need <= seg for seg in seg_stems)


def keyword_coverage(segments: list[str] | str | list[set[str]], keywords: list[str]) -> dict:
    """{"score": 0-100, "matched": [...], "missing": [...], "total": n} in the job's wording.
    `segments` may already be `_segment_stems` output (one set per segment)."""
    if segments and isinstance(segments, list) and isinstance(segments[0], set):
        stems = segments
    else:
        stems = _segment_stems(segments)  # type: ignore[arg-type]
    matched = [k for k in keywords if keyword_present(k, stems)]
    missing = [k for k in keywords if k not in matched]
    score = round(100 * len(matched) / len(keywords)) if keywords else 100
    return {"score": score, "matched": matched, "missing": missing, "total": len(keywords)}
