import pytest
import xlrd

from scripts.extract_spf_dispersion import growth, initial_realization, quarter_available


def test_growth_uses_within_forecaster_current_and_previous_levels():
    assert growth(100, 101) == pytest.approx(4.060401)
    for value in (None, "#N/A", 0, -1, float("nan"), True):
        assert growth(value, 101) is None


def test_excel_error_42_is_missing_but_numeric_42_is_not():
    assert initial_realization(42, xlrd.XL_CELL_ERROR) is None
    assert initial_realization(42, xlrd.XL_CELL_NUMBER) == 42
    assert initial_realization(3.95, xlrd.XL_CELL_NUMBER) == 4
    assert quarter_available("2025Q4") < quarter_available("2026Q1")
