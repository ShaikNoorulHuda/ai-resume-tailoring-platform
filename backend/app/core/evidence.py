"""Deterministic evidence checks for LLM-rewritten resume prose.

The tailoring LLM is only ever allowed to *rephrase* what the source resume
already says. This module is the pure-Python referee that decides whether a
rewritten sentence is still grounded in the source — it needs no model, so
it behaves identically whether the text came from Claude or from a small
local model that ignored half the prompt.

Three independent checks, any one of which rejects a sentence:

1. Forbidden terms — a content token that appears in the job description
   but nowhere in the source resume (e.g. "CUDA", "vLLM", "benchmarking"
   for a candidate whose resume never mentions them). This is the classic
   "copy the JD into the summary" failure.
2. Invented numbers — any number in the rewrite that the source resume
   never states. No "improved by 40%" unless the candidate wrote it.
3. Novel technical tokens — an acronym / CamelCase name / digit-bearing
   token (TensorRT, KV-cache, GPT4) that isn't in the source resume,
   whether or not it came from the JD.

Plus a grounding check: a rewritten bullet must share enough content
tokens with the source entry it claims to rewrite, which catches bullets
that were wired to the wrong employer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

STOPWORDS: frozenset[str] = frozenset(
    """
a an the and or but if then than that this these those of for to in on at by with from as into onto over
under about across after before between through during without within is are was were be been being am
has have had having do does did doing will would shall should can could may might must not no nor so such
very more most much many few less least own same other another any all each both either neither also just
only ever never always often sometimes here there where when while which who whom whose what why how it its
they them their theirs we us our ours you your yours he him his she her hers i me my mine one ones
via per etc eg ie e.g i.e vs using use used uses ability able experience experienced experiences skilled
skills skill strong solid good great excellent proven hands hands-on knowledge understanding familiar
familiarity working work works worked role roles team teams member candidate candidates ideal
required requirement requirements preferred plus bonus nice years year including include includes
etc. across within related relevant various multiple different new existing key core deep
large small scale modern latest ensure ensuring ensures design designing designed develop developer
developing approach approaches adapt adapting evolve evolving influence equivalent evidence measurement
efficient efficiency reliable reliability quality range stack solution solutions long-term short-term
maintain maintaining support supporting deliver delivering improve improving building build built
led long term versus evolves ecosystem behaviour behavior variants technique techniques reference software
bachelor bachelors master masters phd degree
""".split()
)

_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9+#.\-]*[A-Za-z0-9+#]|[A-Za-z]")
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
_TECH_LIKE_RE = re.compile(r"^(?:[A-Z]{2,}[A-Za-z0-9\-]*|[A-Z][a-z]+[A-Z][A-Za-z0-9]*|[A-Za-z]*\d[A-Za-z0-9\-]*)$")

# Acronyms/product names whose *shape* looks technical but that appear in
# ordinary prose (or as the candidate's own section labels) — never worth
# rejecting a sentence over.
_TECH_LIKE_ALLOWLIST = frozenset({"AI", "ML", "IT", "UK", "US", "USA", "EU", "SLA", "SLAs", "KPI", "KPIs", "CV", "ETL"})


def stem(token: str) -> str:
    """Crude, deterministic normaliser — enough to make optimise/optimising/
    optimization, model/models and pipeline/pipelines compare equal."""
    t = token.lower()
    # British -> American first so both spellings collapse to one stem.
    t = re.sub(r"is(ation|ations|ing|ed|es|e)$", r"iz\1", t)
    for suffix in ("izations", "ization", "izing", "izes", "ized"):
        if len(t) > len(suffix) + 2 and t.endswith(suffix):
            return t[: -len(suffix)] + "ize"
    if len(t) > 5 and t.endswith("ies"):
        t = t[:-3] + "y"
    elif len(t) > 5 and t.endswith("ing"):
        t = t[:-3]
    elif len(t) > 4 and t.endswith("ed"):
        t = t[:-2]
    elif len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        t = t[:-1]
    return t


def raw_tokens(text: str | None) -> list[str]:
    return _TOKEN_RE.findall(text or "")


def _expand_hyphenated(token: str) -> list[str]:
    """"LLM-based" evidences both "llm-based" and "llm"; "cross-functional"
    evidences "cross" and "functional". Both the compound and its parts
    count, so a JD's "LLM" is satisfied by a resume's "LLM-based"."""
    parts = [p for p in token.split("-") if p]
    return [token] + parts if len(parts) > 1 else [token]


def content_tokens(text: str | None) -> set[str]:
    out: set[str] = set()
    for tok in raw_tokens(text):
        for piece in _expand_hyphenated(tok.lower().strip(".")):
            if len(piece) < 2 or piece in STOPWORDS:
                continue
            out.add(stem(piece))
    return out


def numbers_in(text: str | None) -> set[str]:
    return {n.replace(",", "") for n in _NUMBER_RE.findall(text or "")}


def tech_like_tokens(text: str | None) -> set[str]:
    out: set[str] = set()
    for tok in raw_tokens(text):
        cleaned = tok.strip(".")
        if cleaned in _TECH_LIKE_ALLOWLIST:
            continue
        if _TECH_LIKE_RE.match(cleaned):
            out.add(cleaned.lower())
    return out


_JD_TERM_KEYS = ("required_skills", "preferred_skills", "technologies", "keywords", "responsibilities", "qualifications")


@dataclass
class EvidenceContext:
    """Everything the guard needs, computed once per tailoring run."""

    source_text: str
    source_tokens: set[str] = field(default_factory=set)
    source_numbers: set[str] = field(default_factory=set)
    source_tech_tokens: set[str] = field(default_factory=set)
    forbidden_tokens: set[str] = field(default_factory=set)
    # The job-description words behind forbidden_tokens, as the JD spells
    # them ("benchmarking", "GPU"), so the prompt can name exactly what the
    # referee will reject instead of leaving the model to guess.
    forbidden_words: list[str] = field(default_factory=list)
    evidenced_terms: list[str] = field(default_factory=list)
    unevidenced_terms: list[str] = field(default_factory=list)
    # Content stems of every JD term, used to rank the candidate's own
    # skills by relevance without trusting the model's ordering.
    jd_tokens: set[str] = field(default_factory=set)
    # Job keywords (job's own wording) this resume evidences; filled by the
    # tailoring module, which owns keyword extraction.
    key_skills: list[str] = field(default_factory=list)
    # One-word skill names from the resume's own skills list ("python",
    # "pandas", "snowflake"). Plain capitalised words don't look technical
    # to tech_like_tokens, so without this "using Python" could be wired
    # into a job that never used Python.
    skill_words: set[str] = field(default_factory=set)

    @classmethod
    def build(cls, source_profile_text: str, jd_analysis: dict) -> "EvidenceContext":
        ctx = cls(source_text=source_profile_text)
        ctx.source_tokens = content_tokens(source_profile_text)
        ctx.source_numbers = numbers_in(source_profile_text)
        ctx.source_tech_tokens = {
            piece for t in raw_tokens(source_profile_text) for piece in _expand_hyphenated(t.lower().strip("."))
        } | tech_like_tokens(source_profile_text)

        seen: set[str] = set()
        words: list[str] = []
        for key in _JD_TERM_KEYS:
            for term in jd_analysis.get(key) or []:
                if not isinstance(term, str) or term.strip() in seen:
                    continue
                seen.add(term.strip())
                toks = content_tokens(term)
                if not toks:
                    continue
                ctx.jd_tokens |= toks
                missing = toks - ctx.source_tokens
                ctx.forbidden_tokens |= missing
                for tok in raw_tokens(term):
                    for piece in _expand_hyphenated(tok.lower().strip(".")):
                        if stem(piece) in missing and piece not in words:
                            words.append(piece)
                # Long responsibility sentences are rarely "evidenced" wholesale;
                # only short skill/technology/keyword phrases make the allow-list.
                if key != "responsibilities" and key != "qualifications" and len(toks) <= 6:
                    if not missing:
                        ctx.evidenced_terms.append(term.strip())
                    else:
                        ctx.unevidenced_terms.append(term.strip())
        ctx.forbidden_words = sorted(words)
        return ctx


@dataclass
class Verdict:
    ok: bool
    reasons: list[str] = field(default_factory=list)


def check_grounded(
    ctx: EvidenceContext,
    text: str,
    *,
    source_entry_text: str | None = None,
    min_overlap: float = 0.3,
) -> Verdict:
    """Is `text` a defensible rewrite of the candidate's own resume?

    `source_entry_text`, when given, is the specific entry (one job, one
    project, the summary) this text claims to rewrite; the overlap check
    runs against it so a bullet wired to the wrong employer is rejected
    even though every word exists *somewhere* in the resume."""
    reasons: list[str] = []
    out_tokens = content_tokens(text)

    forbidden = sorted(out_tokens & ctx.forbidden_tokens)
    if forbidden:
        reasons.append(f"uses job-description terms the resume never evidences: {forbidden}")

    invented_numbers = sorted(numbers_in(text) - ctx.source_numbers)
    if invented_numbers:
        reasons.append(f"states numbers the resume never gives: {invented_numbers}")

    novel_tech = sorted(t for t in tech_like_tokens(text) if t not in ctx.source_tech_tokens and stem(t) not in ctx.source_tokens)
    if novel_tech:
        reasons.append(f"names technologies/acronyms the resume never mentions: {novel_tech}")

    if source_entry_text is not None and out_tokens:
        entry_tokens = content_tokens(source_entry_text)
        overlap = len(out_tokens & entry_tokens) / len(out_tokens)
        if overlap < min_overlap:
            reasons.append(f"shares only {overlap:.0%} of its content with the entry it rewrites (minimum {min_overlap:.0%})")
        # A technology may be listed in the skills section and still never
        # have been used in *this* job: "Developed LLMs at Acme" is a new
        # claim if Acme's own bullets only ever said "NLP models". Tech-like
        # tokens must be evidenced by the entry itself, not just the resume.
        entry_tech = {
            piece for t in raw_tokens(source_entry_text) for piece in _expand_hyphenated(t.lower().strip("."))
        } | tech_like_tokens(source_entry_text)
        entry_stems = entry_tokens
        named = tech_like_tokens(text) | {t.lower().strip(".") for t in raw_tokens(text) if t.lower().strip(".") in ctx.skill_words}
        misplaced = sorted(
            t for t in named
            if t not in entry_tech and stem(t) not in entry_stems and (t in ctx.source_tech_tokens or stem(t) in ctx.source_tokens)
        )
        if misplaced:
            reasons.append(f"names technologies this entry itself never mentions (they appear elsewhere in the resume): {misplaced}")
        # Job keywords go where the source puts them. A keyword the candidate
        # has, bolted onto an entry that never involved it ("gesture
        # recognition ... ensuring reliable Natural Language Processing"),
        # is both a false claim about that entry and unreadable English.
        # The Key Skills section is where keywords are listed.
        stuffed = []
        for term in dict.fromkeys([*ctx.key_skills, *ctx.evidenced_terms]):
            for part in re.split(r"[()]", term):
                part_stems = content_tokens(part)
                if part_stems and part_stems <= out_tokens and not part_stems <= entry_tokens:
                    stuffed.append(part.strip())
        if stuffed:
            reasons.append(f"adds job keywords this entry never mentions: {sorted(set(stuffed))}")

    return Verdict(ok=not reasons, reasons=reasons)


def technologies_outside_entry(source_text: str, entry_text: str) -> list[str]:
    """Technology names the resume mentions somewhere but this entry never
    does — exactly what check_grounded's "names technologies this entry
    itself never mentions" rule rejects, listed up front so the prompt can
    tell the model not to write them for this entry."""
    entry_tech = {
        piece for t in raw_tokens(entry_text) for piece in _expand_hyphenated(t.lower().strip("."))
    } | tech_like_tokens(entry_text)
    entry_stems = content_tokens(entry_text)
    found: dict[str, str] = {}
    for tok in raw_tokens(source_text):
        cleaned = tok.strip(".")
        if cleaned in _TECH_LIKE_ALLOWLIST or not _TECH_LIKE_RE.match(cleaned):
            continue
        low = cleaned.lower()
        if low in entry_tech or stem(low) in entry_stems:
            continue
        found.setdefault(low, cleaned)
    return sorted(found.values(), key=str.lower)


def overlap_ratio(text: str, reference: str) -> float:
    out = content_tokens(text)
    if not out:
        return 0.0
    return len(out & content_tokens(reference)) / len(out)


def phrases_present(phrases: list[str], text: str) -> list[str]:
    """Which of `phrases` literally occur (case-insensitive, whitespace-
    normalised) in `text` — used to bold evidenced JD terminology in the
    rendered PDF without touching the underlying text."""
    lowered = re.sub(r"\s+", " ", text.lower())
    hits = []
    for phrase in phrases:
        p = re.sub(r"\s+", " ", phrase.strip().lower())
        if len(p) >= 3 and p in lowered:
            hits.append(phrase.strip())
    return hits
