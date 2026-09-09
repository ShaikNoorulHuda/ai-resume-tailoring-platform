import re

# Checked in specificity order: a title mentioning multiple keywords
# resolves to the most specific one, not whichever pattern happens to run
# first ("Principal Senior Engineer" -> "principal", not "senior").
_LEVEL_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("principal", re.compile(r"\bprincipal\b", re.IGNORECASE)),
    ("lead", re.compile(r"\blead\b|\bstaff\b", re.IGNORECASE)),
    ("senior", re.compile(r"\bsenior\b|\bsr\.?\b", re.IGNORECASE)),
    (
        "entry",
        re.compile(r"\bentry.level\b|\bgraduate\b|\bjunior\b|\bjr\.?\b|\bintern(ship)?\b", re.IGNORECASE),
    ),
]


def experience_level(title: str, description: str) -> str | None:
    """Best-effort keyword scan — not authoritative, mirrors
    job_provider.py's `_remote_type` heuristic. Checks `title` first (most
    reliable signal) in specificity order; only falls back to scanning
    `description` if nothing in the title matched. "mid" is a valid stored
    value elsewhere (a future signal source, or manual data) but this
    heuristic never infers it — there's no reliable "mid-level" keyword the
    way there is for the other five. Returns None rather than guessing when
    nothing matches."""
    for text in (title, description):
        for level, pattern in _LEVEL_PATTERNS:
            if pattern.search(text):
                return level
    return None
