"""Keep narrative statistics consistent with the current generated benchmark."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CUMULATIVE_VALUE = re.compile(r"(?i)(holm[ _]?p|bh[ _]?q)\s*[:=]?\s*\d")
ATTEMPT_COUNT = re.compile(r"\d+\s+full attempts")
DECIMAL = re.compile(r"-?\d+\.\d{4,}")


def _step_9_and_later():
    text = (ROOT / "docs/CHECKPOINTS.md").read_text()
    sections = re.split(r"^## ", text, flags=re.MULTILINE)[1:]
    selected = []
    for section in sections:
        heading = section.splitlines()[0]
        steps = re.findall(r"\b(?:step|phase)\s+(\d+)\b", heading, flags=re.IGNORECASE)
        if any(int(step) >= 9 for step in steps) or "final checkpoint" in heading.lower():
            selected.append(section)
    assert any("final checkpoint" in section.splitlines()[0].lower() for section in selected), (
        "Final checkpoint must be included in the statistics policy"
    )
    assert selected, "No step-9-and-later checkpoint sections found"
    return "\n".join(selected)


def _doc_text(name):
    if name == "docs/CHECKPOINTS.md":
        return _step_9_and_later()
    return (ROOT / name).read_text()


@pytest.mark.parametrize("name", ["STRATEGY.md", "README.md", "docs/CHECKPOINTS.md"])
def test_no_cumulative_statistics_in_docs(name):
    text = _doc_text(name)
    for pattern in (CUMULATIVE_VALUE, ATTEMPT_COUNT):
        assert not pattern.search(text), f"{name}: hard-coded cumulative statistic"


@pytest.mark.parametrize("name", ["STRATEGY.md", "docs/CHECKPOINTS.md"])
def test_doc_decimals_appear_verbatim_in_benchmark(name):
    benchmark = (ROOT / "reports/synthetic/benchmark.md").read_text()
    missing = sorted({number for number in DECIMAL.findall(_doc_text(name))
                      if number not in benchmark})
    assert not missing, f"{name}: numbers absent from benchmark.md: {missing}"
