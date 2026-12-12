from types import SimpleNamespace

import pytest

from scripts.extract_nba_injury_reports import parse_pdf


def word(text, x, y):
    return {"text": text, "x0": x, "top": y}


def test_continuation_page_keeps_first_player_above_table_header_height(monkeypatch):
    headings = [word(name, x, 107.7) for name, x in (("GameDate", 23), ("GameTime", 119), ("Matchup", 199), ("Team", 264), ("PlayerName", 424), ("CurrentStatus", 585), ("Reason", 666))]
    first = headings + [word("01/01/2026", 24, 129), word("07:00(ET)", 120, 129), word("MIA@DET", 201, 129), word("DetroitPistons", 265, 129), word("Harris,Tobias", 426, 129), word("Out", 586, 129), word("Page1of2", 398, 538)]
    second = [word("Other,Player", 426, 89), word("Questionable", 586, 89)]
    header = "Injury Report: 01/01/26 03:00 PM"
    pages = [SimpleNamespace(height=595.35, extract_text=lambda: header, extract_words=lambda: first), SimpleNamespace(height=595.35, extract_text=lambda: header, extract_words=lambda: second)]

    class Document:
        def __enter__(self):
            return SimpleNamespace(pages=pages)

        def __exit__(self, *args):
            return False

    monkeypatch.setattr("scripts.extract_nba_injury_reports.pdfplumber.open", lambda _: Document())
    meta = {"report_date": "2026-01-01", "slot": "03_00PM", "sha256": "fixture", "url": "fixture"}
    parsed = parse_pdf(b"fixture", meta)
    assert [r["name"] for r in parsed["rows"]] == ["Harris,Tobias", "Other,Player"]
    assert parsed["rows"][1]["matchup"] == "MIA@DET"
    assert parsed["rows"][1]["team"] == "DetroitPistons"
    with pytest.raises(ValueError, match="Printed header"):
        parse_pdf(b"fixture", dict(meta, slot="11_00AM"))
