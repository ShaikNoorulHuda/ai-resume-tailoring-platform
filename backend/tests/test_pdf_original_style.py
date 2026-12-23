from io import BytesIO

from pypdf import PdfReader

from app.pdf.original_style import OriginalStyleTemplate, _bold_phrases

PROFILE = {
    "personal_information": {
        "name": "Jane Doe", "email": "jane@example.com", "phone": "555-1234",
        "location": "Edinburgh, UK", "links": ["LinkedIn"],
    },
    "summary": "Backend engineer building Python APIs — reliable, scalable systems for “analytics” teams.",
    "education": [
        {"degree": "BS Computer Science", "institution": "State University", "start_date": "2016", "end_date": "2020",
         "description": "Focused on distributed systems and databases."},
    ],
    "experience": [
        {"title": "Senior Engineer", "company": "Acme Corp", "start_date": "2020", "end_date": "Present",
         "description": "• Led migration of 12 services to Kubernetes.\n• Built internal tooling adopted by 30 engineers."},
    ],
    "projects": ["CLI tool | 2019\nBuilt an internal CLI tool used by 30 engineers."],
    "skills": {"programming": ["Python", "Go"], "data": [], "cloud": ["AWS"], "ai_ml": [], "databases": ["PostgreSQL"], "tools": ["Git"]},
    "certifications": ["AWS Certified Developer"],
    "languages": ["English"],
    "achievements": ["Employee of the month"],
    "soft_skills": ["Communication: Presents findings clearly to stakeholders."],
}

EMPTY = {
    "personal_information": {"name": None, "email": None, "phone": None},
    "summary": None, "education": [], "experience": [], "projects": [],
    "skills": {"programming": [], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [], "languages": [], "achievements": [],
}


def _text(pdf_bytes: bytes) -> str:
    reader = PdfReader(BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() for page in reader.pages)


def test_render_full_profile_contains_every_section_and_no_raw_bullet_glyphs_in_source_text():
    pdf_bytes = OriginalStyleTemplate().render(PROFILE, highlight_terms=["Python APIs"])
    assert pdf_bytes.startswith(b"%PDF")
    text = _text(pdf_bytes)
    for needle in (
        "Jane Doe", "Edinburgh, UK", "jane@example.com", "PROFESSIONAL SUMMARY", "WORK EXPERIENCE",
        "Senior Engineer", "Acme Corp", "Led migration of 12 services to Kubernetes.", "EDUCATION",
        "State University", "Focused on distributed systems", "PROJECTS", "CLI tool | 2019",
        "TECHNICAL SKILLS", "Programming:", "Python, Go", "Databases:", "PostgreSQL", "CERTIFICATIONS",
        "SOFT SKILLS", "Communication:", "LANGUAGES", "English", "ACHIEVEMENTS",
    ):
        assert needle in text, needle
    # markdown control sequences never leak into the rendered text
    assert "**" not in text


def test_render_stays_within_two_pages_by_stepping_body_size_down():
    long_bullets = "\n".join(
        f"• Delivered feature number {i} across several product teams with measurable results for customers."
        for i in range(22)
    )
    profile = {
        **PROFILE,
        "experience": [{**PROFILE["experience"][0], "description": long_bullets} for _ in range(3)],
    }
    template = OriginalStyleTemplate()
    # overflows at the default size: 3 pages in Calibri, 4 in the Helvetica fallback used where Calibri isn't installed
    assert template._build(profile, [], 11.0).page > 2
    reader = PdfReader(BytesIO(template.render(profile)))
    assert len(reader.pages) == 2  # render() stepped the body size down instead
    # nothing was cut
    assert "Delivered feature number 21" in "\n".join(p.extract_text() for p in reader.pages)


def test_render_never_cuts_content_that_cannot_fit_two_pages():
    huge = "\n".join(f"• Delivered feature number {i} across several product teams with measurable results." for i in range(60))
    profile = {**PROFILE, "experience": [{**PROFILE["experience"][0], "description": huge} for _ in range(3)]}
    reader = PdfReader(BytesIO(OriginalStyleTemplate().render(profile)))
    assert len(reader.pages) >= 3
    assert "Delivered feature number 59" in "\n".join(p.extract_text() for p in reader.pages)


def test_render_empty_profile_does_not_crash():
    reader = PdfReader(BytesIO(OriginalStyleTemplate().render(EMPTY)))
    assert len(reader.pages) == 1
    assert "Resume" in reader.pages[0].extract_text()


def test_render_survives_emoji_and_non_latin_text():
    profile = {**EMPTY, "personal_information": {"name": "José Müller 🚀", "email": None, "phone": None}, "summary": "日本語 text — fine."}
    pdf_bytes = OriginalStyleTemplate().render(profile)
    assert pdf_bytes.startswith(b"%PDF")


def test_bold_phrases_wraps_longest_phrase_once_and_escapes_markdown():
    out = _bold_phrases("Uses Natural Language Processing (NLP) and NLP daily ** really", ["NLP", "Natural Language Processing (NLP)"])
    assert out.startswith("Uses **Natural Language Processing (NLP)** and **NLP** daily")
    assert "** really" not in out  # the literal asterisks were escaped


def test_render_with_pages_reports_page_count_and_matches_render():
    template = OriginalStyleTemplate()
    pdf, pages = template.render_with_pages(PROFILE)
    assert pages == 1
    assert len(PdfReader(BytesIO(pdf)).pages) == 1
    assert _text(pdf) == _text(template.render(PROFILE))


def test_render_with_pages_min_body_size_stops_ladder_early():
    long_profile = {**PROFILE, "experience": PROFILE["experience"] * 14}
    template = OriginalStyleTemplate()
    _, pages_full_ladder = template.render_with_pages(long_profile, min_body_size=10.0)
    _, pages_short_ladder = template.render_with_pages(long_profile, min_body_size=10.5)
    assert pages_short_ladder >= pages_full_ladder >= 2


def _sized(n_jobs: int) -> dict:
    return {**PROFILE, "experience": PROFILE["experience"] * n_jobs}


def test_measure_reports_floor_pages_and_fraction_of_the_last_page():
    template = OriginalStyleTemplate()
    for n in (1, 6, 14):
        profile = _sized(n)
        pages, filled = template.measure(profile, min_body_size=10.5)
        floor = template._build(profile, [], 10.5, 0.47)
        assert pages == floor.page
        assert pages - 1 < filled <= pages


def test_measure_never_calls_output(monkeypatch):
    from fpdf import FPDF

    def boom(self, *a, **k):
        raise AssertionError("measure must not serialise the PDF")

    monkeypatch.setattr(FPDF, "output", boom)
    assert OriginalStyleTemplate().measure(_sized(30), min_body_size=10.5)[0] >= 3


def test_builds_do_not_share_state_between_threads():
    from concurrent.futures import ThreadPoolExecutor

    template = OriginalStyleTemplate()
    small, large = _sized(1), _sized(14)
    expected = {
        id(small): (template.render_with_pages(small)[1], _text(template.render_with_pages(small)[0])),
        id(large): (template.render_with_pages(large)[1], _text(template.render_with_pages(large)[0])),
    }

    def run(p):
        pdf, pages = template.render_with_pages(p)
        return id(p), (pages, _text(pdf))

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(run, [small, large] * 6))
    assert all(got == expected[key] for key, got in results)


def test_cached_fonts_produce_the_same_pdf_as_registering_from_disk(monkeypatch):
    """Parsed Calibri metrics are cached across builds; a PDF built from the
    cache must be byte-identical to one built with fpdf's own add_font."""
    import datetime

    import app.pdf.original_style as original_style

    if not all((original_style._CALIBRI_DIR / f).exists() for f in original_style._CALIBRI_FILES.values()):
        import pytest

        pytest.skip("Calibri not installed on this host")

    stamp = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    profile = _sized(3)

    def build_bytes() -> bytes:
        pdf = OriginalStyleTemplate()._build(profile, ["Python"], 10.5, 0.47)
        pdf.set_creation_date(stamp)
        return bytes(pdf.output())

    cached_first, cached_again = build_bytes(), build_bytes()

    def no_cache(pdf, style, path):
        pdf.add_font("Calibri", style, str(path))

    monkeypatch.setattr(original_style, "_add_cached_font", no_cache)
    from_disk = build_bytes()
    assert cached_first == cached_again == from_disk
