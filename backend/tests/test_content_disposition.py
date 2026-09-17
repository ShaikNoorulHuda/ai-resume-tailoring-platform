from app.core.content_disposition import content_disposition_attachment


def test_plain_ascii_filename_is_unchanged_from_pre_fix_behavior():
    assert content_disposition_attachment("resume.pdf") == 'attachment; filename="resume.pdf"'


def test_escapes_backslash_and_quote_in_ascii_filename():
    assert content_disposition_attachment('evil".txt') == 'attachment; filename="evil\\".txt"'
    assert content_disposition_attachment("a\\b.txt") == 'attachment; filename="a\\\\b.txt"'


def test_non_ascii_filename_adds_rfc5987_extended_parameter():
    header = content_disposition_attachment("Résumé.pdf")
    assert 'filename="Rsum.pdf"' in header
    assert "filename*=UTF-8''R%C3%A9sum%C3%A9.pdf" in header


def test_filename_that_is_entirely_non_ascii_falls_back_to_download():
    header = content_disposition_attachment("简历")
    assert 'filename="download"' in header
    assert "filename*=UTF-8''" in header
