from abc import ABC, abstractmethod


class ResumeTemplate(ABC):
    @abstractmethod
    def render(self, profile: dict, **options) -> bytes:
        """Renders a structured_profile-shaped dict into PDF bytes.

        `options` are template-specific hints (e.g. `highlight_terms`);
        every template must accept and may ignore any of them."""
        raise NotImplementedError


# Common "smart typography" characters LLM-generated prose routinely produces,
# transliterated to their closest ASCII/latin-1 equivalents so fpdf2's core
# Helvetica font (strict latin-1) never chokes on them.
_TYPOGRAPHY_TRANSLATION = str.maketrans(
    {
        "—": "-",  # em dash —
        "–": "-",  # en dash –
        "‘": "'",  # left single quote '
        "’": "'",  # right single quote '
        "“": '"',  # left double quote "
        "”": '"',  # right double quote "
        "…": "...",  # ellipsis …
        "•": "-",  # bullet •
        " ": " ",  # non-breaking space
    }
)


def sanitize_text(text: object) -> str:
    """Coerce to str and make text safe for fpdf2's latin-1-only core fonts.

    First transliterates common smart-typography punctuation to ASCII
    equivalents, then replaces any character still outside latin-1 (emoji,
    non-Latin scripts, etc.) so rendering never raises
    FPDFUnicodeEncodingException, even on input the translation table above
    doesn't cover."""
    if text is None:
        return ""
    normalized = str(text).translate(_TYPOGRAPHY_TRANSLATION)
    return normalized.encode("latin-1", errors="replace").decode("latin-1")
