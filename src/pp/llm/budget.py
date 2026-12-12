"""Append-only spending ledger; reserve before dispatch, including uncertain failures."""

import fcntl
import json
import math
import os
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from pp.config import get_secret


class BudgetExceeded(RuntimeError):
    """No authorized budget remains."""


def valid_cost(value):
    value = float(value)
    if not math.isfinite(value) or value < 0:
        raise ValueError("cost/budget must be finite and nonnegative")
    return value


class BudgetLedger:
    def __init__(self, path="data/cache/jev/ledger.jsonl", budget_usd=None):
        self.path = Path(path)
        self.budget_usd = valid_cost(
            (get_secret("PP_BUDGET_USD") or 0) if budget_usd is None else budget_usd
        )

    def spent(self):
        if not self.path.exists():
            return 0.0
        return sum(
            valid_cost(json.loads(line)["cost_usd"]) for line in self.path.read_text().splitlines()
        )

    def check(self, estimated_cost):
        cost = valid_cost(estimated_cost)
        if self.budget_usd <= 0 or self.spent() + cost > self.budget_usd:
            raise BudgetExceeded("Jev budget exhausted or disabled")

    @contextmanager
    def locked(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.with_suffix(".lock").open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(stream, fcntl.LOCK_UN)

    def record(self, cost):
        cost = valid_cost(cost)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as stream:
            stream.write(
                json.dumps({"cost_usd": cost, "recorded_at": datetime.now(UTC).isoformat()}) + "\n"
            )
            stream.flush()
            os.fsync(stream.fileno())

    def reserve(self, cost):
        with self.locked():
            self.check(cost)
            self.record(cost)
