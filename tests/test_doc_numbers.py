"""Check quoted statistics against their published source artifacts."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CUMULATIVE_VALUE = re.compile(r"(?i)(holm[ _]?p|bh[ _]?q)\s*[:=]?\s*\d")
ATTEMPT_COUNT = re.compile(r"\d+\s+full attempts")
DECIMAL = re.compile(r"-?\d+\.\d{4,}")


@pytest.mark.parametrize("name", ["docs/research/ENSEMBLE.md", "README.md"])
def test_no_cumulative_statistics_in_docs(name):
    text = (ROOT / name).read_text()
    for pattern in (CUMULATIVE_VALUE, ATTEMPT_COUNT):
        assert not pattern.search(text), f"{name}: hard-coded cumulative statistic"


def test_doc_decimals_appear_verbatim_in_benchmark():
    text = (ROOT / "docs/research/ENSEMBLE.md").read_text()
    benchmark = (ROOT / "reports/synthetic/benchmark.md").read_text()
    numbers = set(DECIMAL.findall(text))
    assert numbers, "Ensemble notes contain no benchmark statistics to check"
    missing = sorted(number for number in numbers if number not in benchmark)
    assert not missing, f"Ensemble statistics absent from benchmark: {missing}"


def test_readme_historical_counts_match_summary():
    readme = (ROOT / "README.md").read_text()
    summary = json.loads((ROOT / "reports/research/nested_threshold_summary.json").read_text())
    for sample in ("hourly", "cpi_minute", "btc_minute"):
        count = summary[sample]["eligible_pair_timestamps"]
        assert f"{count:,}" in readme
