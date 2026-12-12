from scripts.extract_ppi_vintages import extract, monthly_interval


def test_printed_precision_controls_label_certification():
    assert monthly_interval("100.000", "100.000")["headline"] == "0.0"
    assert monthly_interval("100.0", "100.0")["headline"] is None


def test_first_snapshot_is_not_first_release_and_denominator_uses_same_vintage():
    def record(vintage, rows):
        return (
            ("observation_date,PPIFIS_" + vintage.replace("-", "") + "\n" + rows).encode(),
            {"series": "PPIFIS", "vintage": vintage, "kind": "graph_csv", "sha256": vintage},
        )

    records = [
        record("2026-02-10", "2025-12-01,100.000\n2026-01-01,101.000\n"),
        record("2026-03-10", "2025-12-01,100.000\n2026-01-01,102.000\n2026-02-01,103.020\n"),
    ]
    releases = extract(records)["first_releases"]["PPIFIS"]
    assert len(releases) == 1
    assert releases[0]["target"] == "2026-02"
    assert releases[0]["previous_index_same_vintage"] == "102.000"
    assert releases[0]["change"]["headline"] == "1.0"
