import pytest

from scripts.extract_gdpnow_commentaries import extract


def headline(date="December 1, 2026", short="December 1", value="3.1"):
    return (f"<h2>{date}</h2><p>The GDPNow model estimate for real GDP growth "
            f"(seasonally adjusted annual rate) in the fourth quarter of 2026 "
            f"is {value} percent on {short}, up from 2.9 percent on November 25.</p>").encode()


def test_only_current_headline_and_conservative_availability():
    row, = extract(headline(value="-0.3"))
    assert row['forecast_saar_percent'] == -0.3
    assert row['target'] == '2026Q4'
    assert row['available_assumed'] == '2026-12-02T00:00:00-05:00'


def test_conflicting_dates_and_duplicate_updates_rejected():
    with pytest.raises(ValueError, match='disagree'):
        extract(headline(short="November 30"))
    with pytest.raises(ValueError, match='duplicate'):
        extract(headline() + headline(value="3.2"))
    assert len(extract(headline() + headline())) == 1


def test_script_content_cannot_supply_forecasts():
    with pytest.raises(ValueError, match='Missing'):
        extract(b'<script>' + headline() + b'</script>')
