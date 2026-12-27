from synoptic import ocr

TSV = "\t".join(["level", "page_num", "block_num", "par_num", "line_num", "word_num", "left", "top",
                 "width", "height", "conf", "text"]) + "\n"


def row(level, block, par, line, word, conf, text):
    return "\t".join(map(str, [level, 1, block, par, line, word, 0, 0, 0, 0, conf, text])) + "\n"


def test_parse_tsv_rebuilds_lines_and_paragraphs():
    tsv = TSV + row(1, 0, 0, 0, 0, -1, "") + row(5, 1, 1, 1, 1, 90, "Hello") + row(5, 1, 1, 1, 2, 80, "world") \
        + row(5, 1, 1, 2, 1, 70, "again") + row(5, 2, 1, 1, 1, 60, "Next") + row(5, 2, 1, 1, 2, -1, " ")
    r = ocr.parse_tsv(tsv)
    assert r.text == "Hello world\nagain\n\nNext"
    assert r.confidence == 75.0


def test_parse_tsv_empty():
    r = ocr.parse_tsv(TSV)
    assert r.text == "" and r.confidence is None


def test_tesseract_cmd_env_override(monkeypatch, tmp_path):
    fake = tmp_path / "tess"
    fake.write_text("")
    monkeypatch.setenv("SYNOPTIC_TESSERACT", str(fake))
    assert ocr.tesseract_cmd() == str(fake)
