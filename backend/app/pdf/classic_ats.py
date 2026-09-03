from fpdf import FPDF, XPos, YPos

from app.pdf.base import ResumeTemplate

_MARGIN = 15
_NAME_SIZE = 16
_HEADING_SIZE = 12
_BODY_SIZE = 10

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
        " ": " ",  # non-breaking space
    }
)


def _sanitize(text: object) -> str:
    """Coerce to str and make text safe for fpdf2's latin-1-only core fonts.

    First transliterates common smart-typography punctuation to ASCII
    equivalents, then replaces any character still outside latin-1 (emoji,
    non-Latin scripts, etc.) so rendering never raises
    FPDFUnicodeEncodingException, even on input the translation table above
    doesn't cover.
    """
    if text is None:
        return ""
    normalized = str(text).translate(_TYPOGRAPHY_TRANSLATION)
    return normalized.encode("latin-1", errors="replace").decode("latin-1")


class ClassicAtsTemplate(ResumeTemplate):
    """Single-column, standard section headings (Summary / Experience /
    Education / Skills / Projects / Certifications). Selectable text
    (fpdf2's default rendering, never rasterized), no rasterized images, no
    tables, no multi-column layout (a thin vector section-divider line is
    the one exception, not a raster graphic) — ATS-safe per master-prompt
    §13."""

    def render(self, profile: dict) -> bytes:
        pdf = FPDF()
        pdf.set_margins(_MARGIN, _MARGIN, _MARGIN)
        pdf.set_auto_page_break(auto=True, margin=_MARGIN)
        pdf.add_page()

        personal = profile.get("personal_information") or {}
        pdf.set_font("Helvetica", style="B", size=_NAME_SIZE)
        pdf.cell(w=0, h=8, text=_sanitize(personal.get("name") or "Resume"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        contact_parts = [p for p in (personal.get("email"), personal.get("phone")) if p]
        if contact_parts:
            pdf.set_font("Helvetica", size=_BODY_SIZE)
            pdf.cell(w=0, h=6, text=" | ".join(_sanitize(p) for p in contact_parts), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        summary = profile.get("summary")
        if summary:
            self._section(pdf, "Summary")
            pdf.set_font("Helvetica", size=_BODY_SIZE)
            pdf.multi_cell(w=0, h=5, text=_sanitize(summary), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        experience = profile.get("experience") or []
        if experience:
            self._section(pdf, "Experience")
            for entry in experience:
                self._experience_entry(pdf, entry)

        education = profile.get("education") or []
        if education:
            self._section(pdf, "Education")
            for entry in education:
                self._education_entry(pdf, entry)

        skills = profile.get("skills") or {}
        flat_skills = [s for values in skills.values() for s in values]
        if flat_skills:
            self._section(pdf, "Skills")
            pdf.set_font("Helvetica", size=_BODY_SIZE)
            pdf.multi_cell(w=0, h=5, text=_sanitize(", ".join(flat_skills)), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        projects = profile.get("projects") or []
        if projects:
            self._section(pdf, "Projects")
            pdf.set_font("Helvetica", size=_BODY_SIZE)
            for project in projects:
                pdf.multi_cell(w=0, h=5, text=_sanitize(f"- {project}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        certifications = profile.get("certifications") or []
        if certifications:
            self._section(pdf, "Certifications")
            pdf.set_font("Helvetica", size=_BODY_SIZE)
            pdf.multi_cell(w=0, h=5, text=", ".join(_sanitize(c) for c in certifications), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        return bytes(pdf.output())

    def _section(self, pdf: FPDF, title: str) -> None:
        pdf.ln(3)
        pdf.set_font("Helvetica", style="B", size=_HEADING_SIZE)
        pdf.cell(w=0, h=7, text=_sanitize(title), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_draw_color(200, 200, 200)
        pdf.line(pdf.get_x(), pdf.get_y(), pdf.w - _MARGIN, pdf.get_y())
        pdf.ln(2)

    def _experience_entry(self, pdf: FPDF, entry: dict) -> None:
        pdf.set_font("Helvetica", style="B", size=_BODY_SIZE)
        title_line = entry.get("title") or ""
        company = entry.get("company")
        if company:
            title_line = f"{title_line} - {company}"
        pdf.cell(w=0, h=5, text=_sanitize(title_line), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        dates = " - ".join(d for d in (entry.get("start_date"), entry.get("end_date")) if d)
        if dates:
            pdf.set_font("Helvetica", style="I", size=_BODY_SIZE - 1)
            pdf.cell(w=0, h=5, text=_sanitize(dates), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        description = entry.get("description")
        if description:
            pdf.set_font("Helvetica", size=_BODY_SIZE)
            pdf.multi_cell(w=0, h=5, text=_sanitize(description), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(2)

    def _education_entry(self, pdf: FPDF, entry: dict) -> None:
        pdf.set_font("Helvetica", style="B", size=_BODY_SIZE)
        degree_line = entry.get("degree") or ""
        institution = entry.get("institution")
        if institution:
            degree_line = f"{degree_line} - {institution}"
        pdf.cell(w=0, h=5, text=_sanitize(degree_line), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        dates = " - ".join(d for d in (entry.get("start_date"), entry.get("end_date")) if d)
        if dates:
            pdf.set_font("Helvetica", style="I", size=_BODY_SIZE - 1)
            pdf.cell(w=0, h=5, text=_sanitize(dates), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(2)


TEMPLATES: dict[str, ResumeTemplate] = {"classic_ats": ClassicAtsTemplate()}
