import pytest

from scripts.extract_ppi_headlines import parse


def test_dated_bls_headline_requires_target_and_embargo_agreement():
    source = "L176: 8:30 a.m. (EST), Friday, January, 13, 2017\nL181: PRODUCER PRICE INDEXES - DECEMBER 2016\nL183: The Producer Price Index for final demand declined 0.2 percent in December, seasonally adjusted"
    expected = {"target": "2016-12", "vintage": "2017-01-13"}
    assert parse(source, expected) == "-0.2"
    with pytest.raises(ValueError, match="embargo"):
        parse(source, dict(expected, vintage="2017-01-14"))
    with pytest.raises(ValueError, match="target"):
        parse(source, dict(expected, target="2016-11"))


def test_unchanged_is_zero_and_core_is_not_headline():
    source = "8:30 a.m. (ET), Tuesday, August 11, 2020 PRODUCER PRICE INDEXES - JULY 2020 The Producer Price Index for final demand was unchanged in July, seasonally adjusted"
    expected = {"target": "2020-07", "vintage": "2020-08-11"}
    assert float(parse(source, expected)) == 0
    with pytest.raises(ValueError, match="headline"):
        parse(
            source.replace("final demand was", "final demand less foods and energy was"), expected
        )
