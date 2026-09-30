"""The default resume template: a faithful, cleaner version of the classic
single-column CV the platform's users upload (centered name, one contact
line, bold-underlined ALL-CAPS section titles, "Title – Company | Dates"
entry headers, real bullet glyphs with a hanging indent, skills grouped by
category, "Label: text" soft skills).

ATS-safe by construction: one column, no tables, no images, no text in
graphics, real selectable text, standard section names, standard fonts.

Layout rules that keep it looking designed rather than generated:
- Calibri (the source resumes' own face) when the host has it, Helvetica
  otherwise; body 11pt, entry headers bold 11pt, section titles bold 12pt.
- Consistent vertical rhythm: 1.35 line height, fixed gaps before/after
  sections and between entries, never a section title or entry header
  stranded at the bottom of a page.
- Two-page budget: if the content overflows two pages at 11pt the body
  steps down through 10.5 and 10pt before anything is allowed to spill to a
  third page. Nothing is ever cut.
- Evidenced job-description terminology (passed in as `highlight_terms`)
  is bolded inside the summary and education text, exactly the way a
  human-written CV emphasises its key phrases.
"""

from __future__ import annotations

import copy
import math
import re
import threading
from collections import defaultdict
from pathlib import Path

from fontTools import ttLib
from fpdf import FPDF, XPos, YPos
from fpdf.fonts import SubsetMap, TTFFont

from app.pdf.base import ResumeTemplate, sanitize_text
from app.core.resume_text import split_bullets, split_project

_MARGIN_X = 18.0
_MARGIN_TOP = 14.0
_MARGIN_BOTTOM = 14.0

_NAME_SIZE = 24
_CONTACT_SIZE = 10.5
_HEADING_SIZE = 12
# Body-size floors: a generated (tailored) profile never goes below 10.5pt;
# a user's own edits render as-is, down the whole ladder.
TAILORED_MIN_BODY_SIZE = 10.5
USER_EDIT_MIN_BODY_SIZE = 10.0

_ACCENT_RGB = (31, 56, 100)  # deep navy for section titles / rule
_LINK_RGB = (17, 85, 204)

_BULLET_INDENT = 4.0  # mm from left margin to the bullet glyph
_BULLET_TEXT_INDENT = 9.0  # mm from left margin to the bullet text

# Referenced from this machine's own installed copy at generation time only —
# never copied into the repo/redistributed (Calibri's license doesn't allow
# shipping the font file). Falls back to fpdf2's built-in Helvetica.
_CALIBRI_DIR = Path(r"C:\Windows\Fonts")
_CALIBRI_FILES = {"": "calibri.ttf", "B": "calibrib.ttf", "I": "calibrii.ttf", "BI": "calibriz.ttf"}

_CALIBRI_EXTRA_CHARS = "•–—‘’“”…"

SKILL_CATEGORY_LABELS = {
    "programming": "Programming",
    "ai_ml": "AI & Machine Learning",
    "data": "Data & Pipelines",
    "cloud": "Cloud & Platforms",
    "databases": "Databases",
    "tools": "Tools & Visualisation",
}
_SKILL_CATEGORY_ORDER = ("programming", "ai_ml", "data", "cloud", "databases", "tools")

_MD_ESCAPE = [("**", "\u2217\u2217"), ("__", "\u2017"), ("--", "–")]


def _light_sanitize(text: object) -> str:
    if text is None:
        return ""
    return "".join(c if (ord(c) < 256 or c in _CALIBRI_EXTRA_CHARS) else "?" for c in str(text))


# Parsing a Calibri file (cmap + glyph widths) is about a third of a whole
# build, and the page fit builds many times, so each style is parsed once
# per process. Every document still gets its own TTFFont (own subset map,
# font descriptor, width table and a freshly opened font file for output's
# subsetting, which mutates it) — only the read-only parse results are
# shared. Prototypes are built under a lock; worker threads render
# concurrently.
_FONT_PROTOTYPES: dict[tuple[str, str], TTFFont] = {}
_FONT_LOCK = threading.Lock()


def _font_prototype(style: str, path: Path) -> TTFFont:
    with _FONT_LOCK:
        proto = _FONT_PROTOTYPES.get((style, str(path)))
        if proto is None:
            scratch = FPDF()
            scratch.add_font("Calibri", style, str(path))
            proto = scratch.fonts[f"calibri{style}"]
            proto.ttfont.close()  # everything later documents read is already parsed out
            _FONT_PROTOTYPES[(style, str(path))] = proto
        return proto


def _add_cached_font(pdf: FPDF, style: str, path: Path) -> None:
    """`pdf.add_font("Calibri", style, path)` without re-parsing the file."""
    proto = _font_prototype(style, path)
    font = copy.copy(proto)
    font.i = len(pdf.fonts) + 1
    font.ttfont = ttLib.TTFont(str(path), recalcTimestamp=False, fontNumber=0, lazy=True)
    font.cw = defaultdict(proto.cw.default_factory, proto.cw)
    font.desc = copy.copy(proto.desc)
    font.missing_glyphs = []
    font.subset = SubsetMap(font, [ord(c) for c in _subset_identities(pdf)])
    pdf.fonts[proto.fontkey] = font


def _subset_identities(pdf: FPDF) -> str:
    # Same reserved characters TTFFont.__init__ maps 1:1 into the subset.
    identities = "\x00 \r\n"
    if pdf.str_alias_nb_pages:
        identities += "0123456789" + pdf.str_alias_nb_pages
    return identities


def _discard(pdf: FPDF) -> None:
    """Closes the font files of a document that will never be output()."""
    for font in pdf.fonts.values():
        close = getattr(font, "close", None)
        if close is not None:
            close()


def _register_font(pdf: FPDF) -> str:
    if all((_CALIBRI_DIR / fname).exists() for fname in _CALIBRI_FILES.values()):
        for style, fname in _CALIBRI_FILES.items():
            try:
                _add_cached_font(pdf, style, _CALIBRI_DIR / fname)
            except Exception:  # an fpdf internals change must never break rendering
                pdf.fonts.pop(f"calibri{style}", None)
                pdf.add_font("Calibri", style, str(_CALIBRI_DIR / fname))
        return "Calibri"
    return "Helvetica"


def _escape_markdown(text: str) -> str:
    for needle, replacement in _MD_ESCAPE:
        text = text.replace(needle, replacement)
    return text


def _bold_phrases(text: str, phrases: list[str], limit: int = 8) -> str:
    """Wraps up to `limit` distinct evidenced phrases in **bold** markdown,
    longest first so "Natural Language Processing (NLP)" is bolded as one
    unit rather than "NLP" alone inside it. Already-bolded spans are
    protected with placeholders while shorter phrases are applied."""
    text = _escape_markdown(text)
    if not phrases:
        return text
    placeholders: list[str] = []
    applied = 0
    for phrase in sorted({p.strip() for p in phrases if p and len(p.strip()) >= 3}, key=len, reverse=True):
        if applied >= limit:
            break
        pattern = re.compile(r"(?<![\w*])" + re.escape(phrase) + r"(?![\w*])", re.IGNORECASE)
        match = pattern.search(text)
        if not match:
            continue
        placeholders.append(f"**{match.group(0)}**")
        text = text[: match.start()] + f"\x00{len(placeholders) - 1}\x00" + text[match.end() :]
        applied += 1
    for idx, bolded in enumerate(placeholders):
        text = text.replace(f"\x00{idx}\x00", bolded)
    return text


class OriginalStyleTemplate(ResumeTemplate):
    _LADDER = ((11.5, 0.52), (11.0, 0.5), (11.0, 0.47), (10.5, 0.47), (10.0, 0.47))

    def render(self, profile: dict, **options) -> bytes:
        return self.render_with_pages(profile, highlight_terms=options.get("highlight_terms"))[0]

    def render_with_pages(
        self, profile: dict, *, highlight_terms: list[str] | None = None, min_body_size: float = 10.0
    ) -> tuple[bytes, int]:
        """(pdf bytes, page count). Largest comfortable setting that still
        fits two pages: a short resume is set a little larger and airier
        instead of leaving most of page two blank; a long one steps down, but
        never below `min_body_size`. Nothing is ever cut here — trimming to
        fit is `app.core.selection.fit_to_two_pages`' job."""
        terms = list(highlight_terms or [])
        pdf: FPDF | None = None
        for body_size, leading in self._steps(min_body_size):
            if pdf is not None:
                _discard(pdf)
            pdf = self._build(profile, terms, body_size, leading)
            if pdf.page <= 2:
                break
        assert pdf is not None
        return bytes(pdf.output()), pdf.page

    def measure(
        self, profile: dict, *, highlight_terms: list[str] | None = None, min_body_size: float = 10.0
    ) -> tuple[int, float]:
        """(page count, pages filled) at the smallest allowed setting — the
        cheapest answer to "can this fit two pages at all?". Lays the
        document out once and never serialises it (no `output()`). `pages
        filled` is fractional (1.5 = page two half full) so a caller can
        estimate how far over it is."""
        body_size, leading = self._steps(min_body_size)[-1]
        pdf = self._build(profile, list(highlight_terms or []), body_size, leading)
        used = (pdf.get_y() - _MARGIN_TOP) / (pdf.page_break_trigger - _MARGIN_TOP)
        _discard(pdf)
        return pdf.page, pdf.page - 1 + min(max(used, 0.0), 1.0)

    def _steps(self, min_body_size: float) -> list[tuple[float, float]]:
        return [step for step in self._LADDER if step[0] >= min_body_size]

    # ------------------------------------------------------------------ build

    def _build(self, profile: dict, highlight_terms: list[str], body_size: float, leading: float = 0.47) -> FPDF:
        # All layout state (self._pdf, self._body, ...) lives on a throwaway
        # copy, never on this instance: TEMPLATES holds one shared instance
        # and renders run concurrently (threadpool routes, the page fit in a
        # worker thread).
        return copy.copy(self)._build_document(profile, highlight_terms, body_size, leading)

    def _build_document(self, profile: dict, highlight_terms: list[str], body_size: float, leading: float) -> FPDF:
        pdf = FPDF(format="A4")
        font = _register_font(pdf)
        self._pdf = pdf
        self._font = font
        self._body = body_size
        self._line = round(body_size * leading, 2)  # 0.47 ~ 1.33 line height in mm
        self._sanitize = _light_sanitize if font == "Calibri" else sanitize_text
        self._highlight = highlight_terms
        self._usable = pdf.w - 2 * _MARGIN_X

        pdf.set_margins(_MARGIN_X, _MARGIN_TOP, _MARGIN_X)
        pdf.set_auto_page_break(auto=True, margin=_MARGIN_BOTTOM)
        pdf.set_title(self._sanitize((profile.get("personal_information") or {}).get("name") or "Resume"))
        pdf.set_author(self._sanitize((profile.get("personal_information") or {}).get("name") or ""))
        pdf.add_page()

        self._header(profile.get("personal_information") or {})

        summary = profile.get("summary")
        if summary:
            self._section("Professional Summary", keep_with=self._paragraph_height(summary))
            self._paragraph(summary, bold_terms=True)

        key_skills = [k for k in profile.get("key_skills") or [] if isinstance(k, str) and k.strip()]
        if key_skills:
            self._section("Key Skills", keep_with=((len(key_skills) + 2) // 3) * self._line)
            self._key_skills_grid(key_skills)

        experience = profile.get("experience") or []
        if experience:
            self._section("Work Experience")
            for entry in experience:
                self._experience_entry(entry)

        education = profile.get("education") or []
        if education:
            self._section("Education")
            for entry in education:
                self._education_entry(entry)

        projects = profile.get("projects") or []
        if projects:
            self._section("Projects")
            for project in projects:
                self._project_entry(project)

        skills = profile.get("skills") or {}
        skill_lines = self._skill_lines(skills)
        if skill_lines:
            self._section("Technical Skills", keep_with=sum(self._paragraph_height(l) for l in skill_lines))
            for line in skill_lines:
                self._labelled_line(line)
            pdf.ln(1)

        certifications = profile.get("certifications") or []
        if certifications:
            self._section("Certifications", keep_with=len(certifications) * self._line)
            for item in certifications:
                self._bullet(item)
            pdf.ln(1)

        achievements = profile.get("achievements") or []
        if achievements:
            self._section("Achievements", keep_with=len(achievements) * self._line)
            for item in achievements:
                self._bullet(item)
            pdf.ln(1)

        soft_skills = profile.get("soft_skills") or []
        if soft_skills:
            self._section("Soft Skills", keep_with=sum(self._paragraph_height(s) for s in soft_skills))
            for item in soft_skills:
                self._labelled_line(item)
            pdf.ln(1)

        languages = profile.get("languages") or []
        if languages:
            self._section("Languages", keep_with=self._line * 2)
            self._paragraph(", ".join(languages))

        return pdf

    # ---------------------------------------------------------------- pieces

    def _header(self, personal: dict) -> None:
        pdf = self._pdf
        pdf.set_text_color(0, 0, 0)
        pdf.set_font(self._font, style="B", size=_NAME_SIZE)
        pdf.cell(w=0, h=11, text=self._sanitize(personal.get("name") or "Resume"), align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        parts: list[tuple[str, str | None]] = []
        if personal.get("location"):
            parts.append((personal["location"], None))
        if personal.get("email"):
            parts.append((personal["email"], f"mailto:{personal['email']}"))
        if personal.get("phone"):
            parts.append((personal["phone"], None))
        for link in personal.get("links") or []:
            url = link if link.lower().startswith(("http://", "https://", "www.")) else None
            parts.append((link, url))

        if parts:
            pdf.set_font(self._font, size=_CONTACT_SIZE)
            separator = "  |  "
            widths = [pdf.get_string_width(self._sanitize(t)) for t, _ in parts]
            sep_w = pdf.get_string_width(separator)
            total = sum(widths) + sep_w * (len(parts) - 1)
            x = max(_MARGIN_X, (pdf.w - total) / 2)
            y = pdf.get_y()
            pdf.set_xy(x, y)
            for i, ((text, url), w) in enumerate(zip(parts, widths)):
                if url:
                    pdf.set_text_color(*_LINK_RGB)
                    pdf.cell(w=w, h=6, text=self._sanitize(text), link=url if url.startswith("http") else url)
                    pdf.set_text_color(0, 0, 0)
                else:
                    pdf.cell(w=w, h=6, text=self._sanitize(text))
                if i < len(parts) - 1:
                    pdf.cell(w=sep_w, h=6, text=separator)
            pdf.ln(6)

        pdf.ln(1.5)
        pdf.set_draw_color(*_ACCENT_RGB)
        pdf.set_line_width(0.7)
        pdf.line(_MARGIN_X, pdf.get_y(), pdf.w - _MARGIN_X, pdf.get_y())
        pdf.set_line_width(0.2)
        pdf.ln(2.5)

    def _remaining(self) -> float:
        return self._pdf.page_break_trigger - self._pdf.get_y()

    def _section(self, title: str, keep_with: float | None = None) -> None:
        """Section title. `keep_with` is the height of a short body that
        should move to the next page together with its title rather than
        be split; long bodies (experience etc.) pass None and only the
        title-orphan rule applies."""
        pdf = self._pdf
        needed = 9 + (min(keep_with, 60) if keep_with is not None else 12)
        if self._remaining() < needed:
            pdf.add_page()
        pdf.ln(2.2)
        pdf.set_text_color(*_ACCENT_RGB)
        pdf.set_font(self._font, style="BU", size=_HEADING_SIZE)
        pdf.cell(w=0, h=6.5, text=self._sanitize(title.upper()), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_text_color(0, 0, 0)
        pdf.ln(1.2)

    def _paragraph_height(self, text: str) -> float:
        pdf = self._pdf
        pdf.set_font(self._font, size=self._body)
        lines = 0
        for line in (text or "").split("\n"):
            lines += max(1, math.ceil(pdf.get_string_width(self._sanitize(line)) / self._usable))
        return lines * self._line

    def _paragraph(self, text: str, bold_terms: bool = False) -> None:
        pdf = self._pdf
        pdf.set_font(self._font, size=self._body)
        content = self._sanitize(text)
        if bold_terms and self._highlight:
            pdf.multi_cell(w=0, h=self._line, text=_bold_phrases(content, self._highlight), markdown=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        else:
            pdf.multi_cell(w=0, h=self._line, text=content, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(0.8)

    def _labelled_line(self, text: str) -> None:
        """"Label: rest" rendered with the label in bold; plain otherwise."""
        pdf = self._pdf
        pdf.set_font(self._font, size=self._body)
        content = _escape_markdown(self._sanitize(text))
        match = re.match(r"^([^:]{2,60}):\s+(.+)$", content, re.DOTALL)
        if match:
            content = f"**{match.group(1)}:** {match.group(2)}"
        if self._remaining() < self._line * 2:
            pdf.add_page()
        pdf.multi_cell(w=0, h=self._line, text=content, markdown=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def _bullet(self, text: str) -> None:
        pdf = self._pdf
        pdf.set_font(self._font, size=self._body)
        content = self._sanitize(text)
        width = self._usable - _BULLET_TEXT_INDENT
        lines = max(1, math.ceil(pdf.get_string_width(content) / width))
        if lines <= 3 and self._remaining() < lines * self._line:
            pdf.add_page()
        y = pdf.get_y()
        pdf.set_xy(_MARGIN_X + _BULLET_INDENT, y)
        pdf.cell(w=_BULLET_TEXT_INDENT - _BULLET_INDENT, h=self._line, text=self._sanitize("•"))
        pdf.set_xy(_MARGIN_X + _BULLET_TEXT_INDENT, y)
        pdf.multi_cell(w=width, h=self._line, text=content, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def _key_skills_grid(self, items: list[str]) -> None:
        """Three columns of bulleted keywords, read left to right."""
        pdf = self._pdf
        pdf.set_font(self._font, size=self._body)
        col = self._usable / 3
        for start in range(0, len(items), 3):
            y = pdf.get_y()
            for i, item in enumerate(items[start : start + 3]):
                x = _MARGIN_X + i * col
                pdf.set_xy(x + _BULLET_INDENT, y)
                pdf.cell(w=_BULLET_TEXT_INDENT - _BULLET_INDENT, h=self._line, text=self._sanitize("•"))
                pdf.set_xy(x + _BULLET_TEXT_INDENT, y)
                text = self._sanitize(item[:1].upper() + item[1:])
                while pdf.get_string_width(text) > col - _BULLET_TEXT_INDENT - 1 and len(text) > 4:
                    text = text[:-2].rstrip() + "…"
                pdf.cell(w=col - _BULLET_TEXT_INDENT, h=self._line, text=text)
            pdf.set_xy(_MARGIN_X, y + self._line)
        pdf.ln(1)

    def _entry_header(self, primary: str, secondary: str | None, start: str | None, end: str | None) -> None:
        pdf = self._pdf
        line = primary.strip()
        if secondary:
            line = f"{line} – {secondary.strip()}"
        dates = " – ".join(d.strip() for d in (start, end) if d)
        if dates:
            line = f"{line}  |  {dates}"
        if self._remaining() < self._line * 3:
            pdf.add_page()
        pdf.set_font(self._font, style="B", size=self._body)
        pdf.multi_cell(w=0, h=self._line + 0.3, text=self._sanitize(line), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def _experience_entry(self, entry: dict) -> None:
        self._entry_header(entry.get("title") or "", entry.get("company"), entry.get("start_date"), entry.get("end_date"))
        for bullet in split_bullets(entry.get("description")):
            self._bullet(bullet)
        self._pdf.ln(1.8)

    def _education_entry(self, entry: dict) -> None:
        self._entry_header(entry.get("degree") or "", entry.get("institution"), entry.get("start_date"), entry.get("end_date"))
        description = entry.get("description")
        if description:
            self._paragraph(description, bold_terms=True)
        self._pdf.ln(1.0)

    def _project_entry(self, project: str) -> None:
        title, bullets = split_project(project)
        if not title and not bullets:
            return
        pdf = self._pdf
        if self._remaining() < self._line * 3:
            pdf.add_page()
        if title:
            pdf.set_font(self._font, style="B", size=self._body)
            pdf.multi_cell(w=0, h=self._line + 0.3, text=self._sanitize(title), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        for bullet in bullets:
            self._bullet(bullet)
        pdf.ln(1.8)

    def _skill_lines(self, skills: dict) -> list[str]:
        lines: list[str] = []
        ordered = [c for c in _SKILL_CATEGORY_ORDER if c in skills] + [c for c in skills if c not in _SKILL_CATEGORY_ORDER]
        for category in ordered:
            values = [s for s in (skills.get(category) or []) if s]
            if not values:
                continue
            label = SKILL_CATEGORY_LABELS.get(category, category.replace("_", " ").title())
            lines.append(f"{label}: {', '.join(values)}")
        return lines


TEMPLATES: dict[str, ResumeTemplate] = {"original_style": OriginalStyleTemplate()}
