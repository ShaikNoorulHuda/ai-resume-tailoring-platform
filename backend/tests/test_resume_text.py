"""split_bullets / join_bullets contract.

The same cases are mirrored in frontend/src/lib/versionProfile.test.ts —
the review page's splitBullets must read a description exactly the way the
backend does, so keep both lists in step.
"""

import pytest

from app.core.resume_text import join_bullets, join_project, split_bullets, split_project

# (description, bullets) — identical list in versionProfile.test.ts
SPLIT_CASES = [
    ("", []),
    ("One.\nTwo.", ["One.", "Two."]),
    ("One.\n\n• Two.", ["One.", "Two."]),
    ("• Built Python APIs\n• Deployed Docker services", ["Built Python APIs", "Deployed Docker services"]),
    # Raw PDF text: a glyph-less line after an unfinished line is a wrapped continuation.
    ("• Built Python APIs for the\nbilling team.\n• Wrote SQL reports", ["Built Python APIs for the billing team.", "Wrote SQL reports"]),
    ("Built Python APIs\nDeployed Docker services", ["Built Python APIs Deployed Docker services"]),
    ("Led the team:\nshipped v2", ["Led the team:", "shipped v2"]),
    ("- dash bullet\n* star bullet\n– en dash", ["dash bullet", "star bullet", "en dash"]),
    ("  •   padded  \r\n•\n• \n• next", ["padded", "next"]),
    ("• • doubled glyph", ["• doubled glyph"]),
]


@pytest.mark.parametrize(("description", "bullets"), SPLIT_CASES)
def test_split_bullets_cases(description, bullets):
    assert split_bullets(description) == bullets


def test_join_bullets_marks_every_bullet_so_a_split_gives_them_back():
    bullets = ["Built Python APIs", "Deployed Docker services", "Wrote SQL reports"]
    joined = join_bullets(bullets)
    assert joined == "• Built Python APIs\n• Deployed Docker services\n• Wrote SQL reports"
    assert split_bullets(joined) == bullets


@pytest.mark.parametrize("bullets", [
    ["Built Python APIs", "Deployed Docker services"],
    ["Led the team:", "shipped v2"],
    ["- starts with a dash", "* starts with a star", "• starts with a glyph"],
    ["Ends with a period.", "no period", "Also fine!"],
])
def test_join_then_split_is_stable(bullets):
    assert split_bullets(join_bullets(bullets)) == bullets
    assert join_bullets(split_bullets(join_bullets(bullets))) == join_bullets(bullets)


def test_join_bullets_drops_empties_and_flattens_line_breaks():
    assert join_bullets(["", "  "]) is None
    assert join_bullets(["Built a\nmulti-line bullet", " ", "Next"]) == "• Built a multi-line bullet\n• Next"


def test_join_project_round_trips_unpunctuated_bullets():
    project = join_project("Chatbot", ["Built NLP bot", "Deployed on AWS"])
    assert project == "Chatbot\n• Built NLP bot\n• Deployed on AWS"
    assert split_project(project) == ("Chatbot", ["Built NLP bot", "Deployed on AWS"])
    assert join_project("Chatbot", []) == "Chatbot"
