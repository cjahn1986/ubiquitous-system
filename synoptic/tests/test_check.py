from synoptic import check, ocr

import pytest


@pytest.mark.skipif(ocr.tesseract_cmd() is None, reason="tesseract not installed")
def test_check_passes_without_recursing_into_pytest(capsys):
    assert check.run_check(run_tests=False) is True
    out = capsys.readouterr().out
    assert "RESULT: PASS" in out and "3g Database-write hook" in out
    assert "4h Question screen" in out and "5h Metadata lookups" in out and "5i Dashboard exports" in out
    assert "\nFAIL" not in out
