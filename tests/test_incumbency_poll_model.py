import pytest

from scripts.kalshi_incumbency_poll_model import coefficients, fit


def fixture():
    flags = {2000: 0, 2004: -1, 2008: 0, 2012: 1, 2016: 0, 2020: -1}
    rows = [{"cycle": c, "error": 2 + flags[c] * 3 + i / 10} for c in flags for i in range(8)]
    return rows, flags


def test_equal_election_weight_survives_more_state_rows():
    rows, flags = fixture()
    result = coefficients(rows, flags, True)
    duplicated = rows + [r for r in rows if r["cycle"] == 2012] * 10
    other = coefficients(duplicated, flags, True)
    assert other["intercept"] == pytest.approx(result["intercept"])
    assert other["coefficient"] == pytest.approx(result["coefficient"])
    assert coefficients(rows, flags, False)["coefficient"] == 0


def test_held_cycle_is_excluded_from_its_fit():
    rows, flags = fixture()
    original = fit(rows, flags, True)
    changed = [dict(r, error=999) if r["cycle"] == 2012 else r for r in rows]
    updated = fit(changed, flags, True)
    first = next(r for r in original["folds"] if r["held_cycle"] == 2012)
    second = next(r for r in updated["folds"] if r["held_cycle"] == 2012)
    assert 2012 not in first["training_cycles"]
    assert first["intercept"] == second["intercept"]
    assert first["coefficient"] == second["coefficient"]
    assert original["df"] == 5
