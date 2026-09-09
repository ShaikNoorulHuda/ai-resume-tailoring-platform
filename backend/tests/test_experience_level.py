from app.core.experience_level import experience_level


def test_principal_in_title():
    assert experience_level("Principal Engineer", "") == "principal"


def test_lead_in_title():
    assert experience_level("Lead Data Scientist", "") == "lead"


def test_staff_counts_as_lead():
    assert experience_level("Staff Software Engineer", "") == "lead"


def test_senior_in_title():
    assert experience_level("Senior Backend Engineer", "") == "senior"


def test_sr_abbreviation_counts_as_senior():
    assert experience_level("Sr. Data Engineer", "") == "senior"


def test_graduate_counts_as_entry():
    assert experience_level("Graduate Software Engineer", "") == "entry"


def test_junior_counts_as_entry():
    assert experience_level("Junior Developer", "") == "entry"


def test_intern_counts_as_entry():
    assert experience_level("Summer Internship", "") == "entry"


def test_entry_level_hyphenated_counts_as_entry():
    assert experience_level("Entry-Level Analyst", "") == "entry"


def test_specificity_principal_beats_senior_in_same_title():
    assert experience_level("Principal Senior Engineer", "") == "principal"


def test_no_keyword_anywhere_returns_none():
    assert experience_level("Software Engineer", "Build things with Python.") is None


def test_falls_back_to_description_when_title_has_no_signal():
    assert experience_level("Software Engineer", "5+ years senior experience required.") == "senior"


def test_title_signal_wins_over_conflicting_description_signal():
    assert experience_level("Senior Engineer", "This is a junior-friendly team.") == "senior"


def test_mid_is_never_inferred():
    # "mid" is a valid stored value elsewhere but this heuristic never outputs it
    assert experience_level("Mid-Level Engineer", "") is None
