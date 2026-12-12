import pytest

from scripts.extract_payroll_revisions import build
from scripts.payroll_revision_inputs import combined_revision, monthly_changes


def test_two_change_revisions_use_same_previous_publication_and_telescope():
    previous = {"2026-01": "1000", "2026-02": "1100", "2026-03": "1300"}
    current = {"2026-01": "1010", "2026-02": "1087", "2026-03": "1294", "2026-04": "9000"}
    # Older change: 77-100=-23; newer:207-200=+7; sum=-16.
    assert combined_revision(current, previous, "2026-04") == "-16"
    changed = dict(current, **{"2026-02": "2000", "2026-04": "1"})
    assert combined_revision(changed, previous, "2026-04") == "-16"
    assert combined_revision(current, {}, "2026-04") is None


def test_monthly_predictors_need_four_consecutive_predecision_levels():
    levels = {"2025-12": "900", "2026-01": "1000", "2026-02": "1100", "2026-03": "1300"}
    assert monthly_changes(levels, "2026-04") == [200, 100, 100]
    assert monthly_changes({k: v for k, v in levels.items() if k != "2026-02"}, "2026-04") is None
    with pytest.raises(ValueError):
        monthly_changes(dict(levels, **{"2026-02": "NaN"}), "2026-04")


def test_missing_release_month_is_not_treated_as_one_step_revision():
    seed = {
        "vintage": "2026-04-03",
        "available": 1,
        "raw_sha256": "seed",
        "observations": {"2026-01": "1000", "2026-02": "1100", "2026-03": "1300"},
    }
    gap = {
        "vintage": "2026-06-05",
        "available": 2,
        "raw_sha256": "later",
        "observations": {
            "2026-02": "1101",
            "2026-03": "1305",
            "2026-04": "1400",
            "2026-05": "1500",
        },
    }
    releases, ignored = build([seed, gap])
    assert len(releases) == 1 and not ignored
    assert releases[0]["revision_thousands"] is None
    assert not releases[0]["consecutive_target_months"]
