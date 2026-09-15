from app.core.application_priority import priority_for_score


def test_priority_bands():
    assert priority_for_score(95) == "Apply First"
    assert priority_for_score(85) == "Apply First"
    assert priority_for_score(84) == "Strong Match"
    assert priority_for_score(70) == "Strong Match"
    assert priority_for_score(69) == "Consider"
    assert priority_for_score(55) == "Consider"
    assert priority_for_score(54) == "Stretch"
    assert priority_for_score(40) == "Stretch"
    assert priority_for_score(39) == "Low Match"
    assert priority_for_score(0) == "Low Match"
