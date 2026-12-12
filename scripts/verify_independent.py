"""Independent metric and whole-block bootstrap audit; Python stdlib only."""

import argparse
import collections
import csv
import gzip
import math
import random
import sys

EPS = 1e-6  # Mirrors pp.scoring.EPS; deliberately not imported from the package.


def loss(p, y):
    if not math.isfinite(p) or not 0 <= p <= 1 or y not in (0, 1):
        raise ValueError("invalid probability or outcome")
    p = min(1 - EPS, max(EPS, p))
    return -(y * math.log(p) + (1 - y) * math.log1p(-p))


def quantile(values, q):
    position = (len(values) - 1) * q
    lower = int(position)
    upper = min(lower + 1, len(values) - 1)
    return values[lower] + (position - lower) * (values[upper] - values[lower])


def metrics(rows, n_boot, seed):
    losses, market_losses, squares = [], [], []
    blocks = collections.defaultdict(list)
    for row in rows:
        p, market, y = float(row["p"]), float(row["p_market"]), float(row["outcome"])
        a, b = loss(p, y), loss(market, y)
        losses.append(a)
        market_losses.append(b)
        squares.append((p - y) ** 2)
        blocks[row["block_id"]].append(a - b)
    n = len(rows)
    # Canonical block order makes random draws independent of CSV row ordering.
    aggregates = [(math.fsum(values), len(values)) for _, values in sorted(blocks.items())]
    rng = random.Random(seed)
    means = []
    for _ in range(n_boot):
        sampled = [aggregates[rng.randrange(len(aggregates))] for _ in aggregates]
        means.append(math.fsum(s for s, _ in sampled) / sum(c for _, c in sampled))
    means.sort()
    return {"log_loss": math.fsum(losses) / n,
            "market_log_loss": math.fsum(market_losses) / n,
            "brier": math.fsum(squares) / n,
            "mean_diff": math.fsum(a - b for a, b in zip(losses, market_losses)) / n,
            "n": n, "n_blocks": len(blocks),
            "ci_lo": quantile(means, 0.025), "ci_hi": quantile(means, 0.975),
            "p_one_sided": (1 + sum(value >= 0 for value in means)) / (1 + n_boot)}


def verify(data, root):
    if not data or data in {".", ".."} or any(c not in
            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in data):
        raise ValueError("invalid data name")
    directory = f"{root}/reports/{data}"
    export_dir = directory if data == "synthetic" else f"{root}/data/derived/{data}"
    with gzip.open(f"{export_dir}/preds_export.csv.gz", "rt", newline="") as stream:
        groups = collections.defaultdict(list)
        for row in csv.DictReader(stream):
            groups[(row["forecaster"], int(row["trial_number"]))].append(row)
    with open(f"{directory}/benchmark.csv", newline="") as stream:
        benchmark = {(row["forecaster"], int(float(row["trial_number"]))): row
                     for row in csv.DictReader(stream)
                     if row.get("status") == "ok" and row.get("trial_number")}
    failures = []
    if not groups:
        failures.append("empty prediction export")
    if groups.keys() != benchmark.keys():
        failures.append("export/benchmark forecaster and trial keys differ")
    for key, rows in groups.items():
        if key not in benchmark:
            continue
        row = benchmark[key]
        n_boot, seed = int(float(row["n_boot"])), int(float(row["seed"]))
        if n_boot < 1:
            raise ValueError("n_boot must be positive")
        if any(int(r["n_boot"]) != n_boot or int(r["seed"]) != seed or
               r["stage"] != row["stage"] for r in rows):
            failures.append(f"{key}: inconsistent evaluation settings")
        calculated = metrics(rows, n_boot, seed)
        differences = {}
        for name, value in calculated.items():
            tolerance = 0.05 if name == "p_one_sided" else (
                0.01 if name in {"ci_lo", "ci_hi"} else 1e-9)
            difference = value - float(row[name])
            if name in {"ci_lo", "ci_hi", "p_one_sided"}:
                differences[name] = difference
            if not math.isfinite(difference) or abs(difference) > tolerance + 1e-15:
                failures.append(f"{key}: {name} difference={difference:.12g} exceeds {tolerance}")
        print(f"{key}: bootstrap differences {differences}")
    if failures:
        print("FAIL\n" + "\n".join(failures))
        return 1
    print("PASS: independent point metrics and whole-block bootstrap")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True)
    parser.add_argument("--root", default=".")
    args = parser.parse_args()
    try:
        return verify(args.data, args.root)
    except (OSError, ValueError, KeyError, ZeroDivisionError) as exc:
        print(f"FAIL: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
