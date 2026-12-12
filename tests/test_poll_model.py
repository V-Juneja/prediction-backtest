import math

from scripts.kalshi_poll_model import aggregate, asof_polls, house_effects


def test_house_correction_uses_only_earlier_cycles_and_is_shrunk():
    rows = [
        {"cycle": 2020, "pollster": "P", "actual": 1, "margin": 3},
        {"cycle": 2024, "pollster": "P", "actual": 99, "margin": 0},
    ]
    assert house_effects(rows, 2024) == {"P": {"correction": -2 / 21, "polls": 1}}


def test_latest_pollster_question_variants_do_not_multiply_weight():
    rows = [
        {"pollster": "A", "end_date": "2024-10-20", "margin": 0},
        {"pollster": "A", "end_date": "2024-10-21", "margin": 2},
        {"pollster": "A", "end_date": "2024-10-21", "margin": 4},
        {"pollster": "A", "end_date": "2024-10-21", "margin": 4},
        {"pollster": "B", "end_date": "2024-10-21", "margin": 1},
    ]
    r = aggregate(rows, "2024-10-22", {})
    assert math.isclose(r["margin"], 2)
    assert r["pollsters"] == 2
    assert aggregate(rows[:-1], "2024-10-22", {}) is None


def test_publication_availability_overrides_old_fieldwork_end():
    poll = {
        "state": "Arizona",
        "pollster": "P",
        "available": 300,
        "dem_pct": 50,
        "gop_pct": 48,
        "end_date": "2024-09-25",
    }
    assert asof_polls([poll], "Arizona", 200, {}) == []
    assert asof_polls([poll], "Arizona", 300, {"P": "Expanded"})[0]["pollster"] == "Expanded"


def test_historical_calibration_excludes_district_and_national_codes(monkeypatch):
    import csv
    import io

    import scripts.kalshi_poll_model as model

    fields = [
        "type_simple",
        "year",
        "location",
        "cand1_party",
        "cand2_party",
        "polldate",
        "electiondate",
        "margin_poll",
        "margin_actual",
        "pollster",
        "poll_id",
        "question_id",
    ]
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields)
    writer.writeheader()
    for state in ("ME", "DC", "M1", "M2", "N2", "US"):
        writer.writerow(
            dict(
                zip(
                    fields,
                    [
                        "Pres-G",
                        "2020",
                        state,
                        "DEM",
                        "REP",
                        "10/27/2020",
                        "11/3/2020",
                        "2",
                        "1",
                        "Example",
                        state,
                        state,
                    ],
                    strict=True,
                )
            )
        )

    class Store:
        def iter_records(self, source):
            return [(out.getvalue().encode(), {"dataset": "ratings2023", "sha256": "fixture"})]

    monkeypatch.setattr(model, "RawStore", Store)
    rows, _ = model.historical()
    assert {r["state"] for r in rows} == {"ME", "DC"}
