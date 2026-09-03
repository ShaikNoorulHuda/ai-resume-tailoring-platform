from io import BytesIO

from pypdf import PdfReader

from app.pdf.classic_ats import ClassicAtsTemplate

FULL_PROFILE = {
    "personal_information": {"name": "Jane Doe", "email": "jane@example.com", "phone": "555-1234"},
    "summary": "Backend engineer with a track record of shipping reliable systems.",
    "education": [
        {"degree": "BS Computer Science", "institution": "State University", "start_date": "2016", "end_date": "2020"},
    ],
    "experience": [
        {"title": "Senior Engineer", "company": "Acme Corp", "start_date": "2020", "end_date": "Present", "description": "Led migration of 12 services to Kubernetes."},
    ],
    "projects": ["Built an internal CLI tool used by 30 engineers."],
    "skills": {"programming": ["Python", "Go"], "data": [], "cloud": ["AWS"], "ai_ml": [], "databases": [], "tools": []},
    "certifications": ["AWS Certified Developer"],
    "languages": ["English"],
    "achievements": ["Employee of the month"],
}

EMPTY_PROFILE = {
    "personal_information": {"name": None, "email": None, "phone": None},
    "summary": None,
    "education": [],
    "experience": [],
    "projects": [],
    "skills": {"programming": [], "data": [], "cloud": [], "ai_ml": [], "databases": [], "tools": []},
    "certifications": [],
    "languages": [],
    "achievements": [],
}


def test_render_full_profile_produces_valid_pdf_with_expected_content():
    pdf_bytes = ClassicAtsTemplate().render(FULL_PROFILE)
    assert isinstance(pdf_bytes, bytes)
    assert len(pdf_bytes) > 0

    reader = PdfReader(BytesIO(pdf_bytes))
    assert len(reader.pages) >= 1
    text = reader.pages[0].extract_text()
    assert "Jane Doe" in text
    assert "Senior Engineer" in text
    assert "Acme Corp" in text
    assert "State University" in text
    assert "Python" in text


def test_render_empty_profile_does_not_crash_and_still_produces_a_page():
    pdf_bytes = ClassicAtsTemplate().render(EMPTY_PROFILE)
    reader = PdfReader(BytesIO(pdf_bytes))
    assert len(reader.pages) >= 1


def test_render_falls_back_to_generic_heading_when_name_missing():
    pdf_bytes = ClassicAtsTemplate().render(EMPTY_PROFILE)
    reader = PdfReader(BytesIO(pdf_bytes))
    text = reader.pages[0].extract_text()
    assert "Resume" in text


def test_render_sanitizes_smart_typography_instead_of_crashing():
    profile = {
        **EMPTY_PROFILE,
        "personal_information": {"name": "Jane Doe", "email": None, "phone": None},
        "summary": "Delivered results — exceeded goals… team said ‘great’ and “impactful” work.",
        "experience": [
            {
                "title": "Senior Engineer",
                "company": "Acme Corp",
                "start_date": "2020",
                "end_date": "Present",
                "description": "Key wins:\n• Cut latency 40%\n• Led team — shipped early",
            },
        ],
    }

    pdf_bytes = ClassicAtsTemplate().render(profile)

    reader = PdfReader(BytesIO(pdf_bytes))
    text = reader.pages[0].extract_text()
    assert "Delivered results - exceeded goals..." in text
    assert "'great'" in text
    assert '"impactful"' in text
    assert "- Cut latency 40%" in text
