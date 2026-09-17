import math
from pathlib import Path

from fpdf import FPDF, XPos, YPos

from app.pdf.base import ResumeTemplate, sanitize_text

_MARGIN = 15
_NAME_SIZE = 20
_HEADING_SIZE = 11
_BODY_SIZE = 10

# Referenced from this machine's own installed copy at generation time only —
# never copied into the repo/redistributed, since Calibri's license doesn't
# allow shipping the font file itself. Gets the source resume's actual
# typeface (and real bullet/en-dash glyphs, no ASCII downgrade needed) on any
# Windows machine that has it installed; falls back to fpdf2's built-in
# Helvetica anywhere it doesn't.
_CALIBRI_DIR = Path(r"C:\Windows\Fonts")
_CALIBRI_FILES = {"": "calibri.ttf", "B": "calibrib.ttf", "I": "calibrii.ttf", "BI": "calibriz.ttf"}

# Characters known to exist in Calibri beyond plain Latin-1: the smart
# typography a tailored bullet/summary routinely contains. Anything outside
# Latin-1 and this set (emoji, non-Latin scripts) falls back to "?" rather
# than raising fpdf2's FPDFUnicodeEncodingException mid-render.
_CALIBRI_EXTRA_CHARS = "•–—''""…"


def _light_sanitize(text: object) -> str:
    if text is None:
        return ""
    return "".join(c if (ord(c) < 256 or c in _CALIBRI_EXTRA_CHARS) else "?" for c in str(text))


def _estimate_block_height(pdf: FPDF, texts: list[str], width: float, line_h: float = 5) -> float:
    """Rough wrapped-line-count estimate (no drawing) so a short block-style
    section (summary/skills/certifications/soft skills) can be kept off a
    page it won't fit on, instead of splitting mid-block. Uses the
    currently-set font, so callers must set_font to what they'll actually
    render with before calling this."""
    lines = 0
    for text in texts:
        for line in (text or "").split("\n"):
            lines += max(1, math.ceil(pdf.get_string_width(line) / width)) if width > 0 else 1
    return lines * line_h


def _register_font(pdf: FPDF) -> str:
    if all((_CALIBRI_DIR / fname).exists() for fname in _CALIBRI_FILES.values()):
        for style, fname in _CALIBRI_FILES.items():
            pdf.add_font("Calibri", style, str(_CALIBRI_DIR / fname))
        return "Calibri"
    return "Helvetica"


_HEADER_OVERHEAD_MM = 10


class OriginalStyleTemplate(ResumeTemplate):
    """Clones the visual identity of a common single-column resume layout:
    centered bold name, a centered contact line (location/email/phone/links),
    a bold rule under the header, bold-underlined ALL-CAPS section titles,
    and a single bold line per experience/education entry ("Title - Company |
    Start - End") instead of classic_ats's stacked title/date lines. Still
    selectable text, no tables/images/multi-column layout — ATS-safe like
    classic_ats. Content naturally flows to a 2nd page via fpdf2's
    auto-page-break; nothing here caps it at one page or pads it to two."""

    def render(self, profile: dict) -> bytes:
        pdf = FPDF()
        font = _register_font(pdf)
        self._font = font
        self._sanitize = _light_sanitize if font == "Calibri" else sanitize_text

        pdf.set_margins(_MARGIN, _MARGIN, _MARGIN)
        pdf.set_auto_page_break(auto=True, margin=_MARGIN)
        pdf.add_page()

        personal = profile.get("personal_information") or {}
        pdf.set_font(font, style="B", size=_NAME_SIZE)
        pdf.cell(w=0, h=10, text=self._sanitize(personal.get("name") or "Resume"), align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        contact_parts = [
            p
            for p in (personal.get("location"), personal.get("email"), personal.get("phone"), *(personal.get("links") or []))
            if p
        ]
        if contact_parts:
            pdf.set_font(font, size=_BODY_SIZE)
            pdf.cell(w=0, h=6, text=" | ".join(self._sanitize(p) for p in contact_parts), align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        pdf.ln(1)
        pdf.set_draw_color(0, 0, 0)
        pdf.set_line_width(0.6)
        pdf.line(_MARGIN, pdf.get_y(), pdf.w - _MARGIN, pdf.get_y())
        pdf.set_line_width(0.2)
        pdf.ln(3)

        usable_width = pdf.w - 2 * _MARGIN

        summary = profile.get("summary")
        if summary:
            pdf.set_font(font, size=_BODY_SIZE)
            self._section(pdf, "Career Objective", body_height=_estimate_block_height(pdf, [summary], usable_width))
            pdf.set_font(font, size=_BODY_SIZE)
            pdf.multi_cell(w=0, h=5, text=self._sanitize(summary), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        experience = profile.get("experience") or []
        if experience:
            self._section(pdf, "Work Experience")
            for entry in experience:
                self._experience_entry(pdf, entry)

        education = profile.get("education") or []
        if education:
            self._section(pdf, "Education")
            for entry in education:
                self._education_entry(pdf, entry)

        projects = profile.get("projects") or []
        if projects:
            self._section(pdf, "Projects")
            for project in projects:
                self._project_entry(pdf, project)

        skills = profile.get("skills") or {}
        flat_skills = [s for values in skills.values() for s in values]
        if flat_skills:
            skills_text = ", ".join(flat_skills)
            pdf.set_font(font, size=_BODY_SIZE)
            self._section(pdf, "Technical Skills", body_height=_estimate_block_height(pdf, [skills_text], usable_width))
            pdf.set_font(font, size=_BODY_SIZE)
            pdf.multi_cell(w=0, h=5, text=self._sanitize(skills_text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        certifications = profile.get("certifications") or []
        if certifications:
            certifications_text = ", ".join(certifications)
            pdf.set_font(font, size=_BODY_SIZE)
            self._section(pdf, "Certifications", body_height=_estimate_block_height(pdf, [certifications_text], usable_width))
            pdf.set_font(font, size=_BODY_SIZE)
            pdf.multi_cell(w=0, h=5, text=self._sanitize(certifications_text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        soft_skills = profile.get("soft_skills") or []
        if soft_skills:
            pdf.set_font(font, size=_BODY_SIZE)
            self._section(pdf, "Soft Skills", body_height=_estimate_block_height(pdf, soft_skills, usable_width))
            pdf.set_font(font, size=_BODY_SIZE)
            for item in soft_skills:
                pdf.multi_cell(w=0, h=5, text=self._sanitize(item), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        return bytes(pdf.output())

    def _section(self, pdf: FPDF, title: str, body_height: float | None = None) -> None:
        # A section that fits on one page by itself (body_height given) but
        # doesn't fit in what's left of the current page should move to a
        # fresh page as a whole block, instead of splitting so most of it
        # spills onto an almost-empty next page. Sections whose content
        # inherently spans multiple pages regardless of where they start
        # (experience/education/projects -- body_height omitted) keep the
        # older, simpler "don't strand the header alone" check instead.
        remaining = pdf.page_break_trigger - pdf.get_y()
        if body_height is not None:
            total = _HEADER_OVERHEAD_MM + body_height
            page_capacity = pdf.page_break_trigger - _MARGIN
            if total <= page_capacity and total > remaining:
                pdf.add_page()
        elif remaining < 20:
            pdf.add_page()
        pdf.ln(2)
        pdf.set_font(self._font, style="BU", size=_HEADING_SIZE)
        pdf.cell(w=0, h=7, text=self._sanitize(title.upper()), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1)

    def _entry_header(self, pdf: FPDF, primary: str, secondary: str | None, start: str | None, end: str | None) -> None:
        line = primary
        if secondary:
            line = f"{line} - {secondary}"
        dates = " - ".join(d for d in (start, end) if d)
        if dates:
            line = f"{line} | {dates}"
        pdf.set_font(self._font, style="B", size=_BODY_SIZE)
        pdf.multi_cell(w=0, h=5, text=self._sanitize(line), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def _experience_entry(self, pdf: FPDF, entry: dict) -> None:
        self._entry_header(pdf, entry.get("title") or "", entry.get("company"), entry.get("start_date"), entry.get("end_date"))
        description = entry.get("description")
        if description:
            pdf.set_font(self._font, size=_BODY_SIZE)
            pdf.multi_cell(w=0, h=5, text=self._sanitize(description), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(2)

    def _education_entry(self, pdf: FPDF, entry: dict) -> None:
        self._entry_header(pdf, entry.get("degree") or "", entry.get("institution"), entry.get("start_date"), entry.get("end_date"))
        pdf.ln(2)

    def _project_entry(self, pdf: FPDF, project: str) -> None:
        title, _, rest = project.partition("\n")
        pdf.set_font(self._font, style="B", size=_BODY_SIZE)
        pdf.multi_cell(w=0, h=5, text=self._sanitize(title), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if rest:
            pdf.set_font(self._font, size=_BODY_SIZE)
            pdf.multi_cell(w=0, h=5, text=self._sanitize(rest), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(2)


TEMPLATES: dict[str, ResumeTemplate] = {"original_style": OriginalStyleTemplate()}
