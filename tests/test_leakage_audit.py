"""Keep the leakage inventory complete and its test references resolvable."""

import ast
import re
from pathlib import Path

from pp.data.build import FEATURE_COLUMNS
from pp.forecasters import REGISTRY

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "docs/LEAKAGE_AUDIT.md"
CROSS_CUTTING = {
    "post_volume/post_liquidity exclusion",
    "scheduled_close_ts snapshot selection",
    "contract-level holdout plus lock",
    "history() strict resolved_ts < as_of",
    "AEC updated only at resolution",
    "strategy inner-split embargo",
    "LLM training-cutoff contamination",
    "history-only category vocabularies and standardisation",
    "hourly last-price-at-or-before-t",
    "report statistics from archived trial bootstraps",
    "documentation statistics policy",
}


def test_audit_covers_features_forecasters_and_cross_cutting_rules():
    rows = [line.split("|")[1:-1] for line in AUDIT.read_text().splitlines()
            if line.startswith("| `")]
    items = [cells[0].strip().strip("`") for cells in rows]
    assert len(items) == len(set(items)), "duplicate audit items"
    assert set(items) == set(FEATURE_COLUMNS) | set(REGISTRY) | CROSS_CUTTING
    for cells in rows:
        assert len(cells) == 5
        assert all(cell.strip() for cell in cells)
        assert re.search(r"tests/[\w/]+\.py::test_\w+", cells[3]), cells[0]


def test_audit_test_references_exist():
    references = re.findall(r"tests/[\w/]+\.py::\w+", AUDIT.read_text())
    assert references, "audit has no covering tests"
    for reference in references:
        filename, name = reference.split("::")
        path = ROOT / filename
        assert path.is_file(), reference
        tree = ast.parse(path.read_text())
        definitions = {node.name for node in ast.walk(tree)
                       if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
        assert name in definitions, reference
