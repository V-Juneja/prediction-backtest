"""Original #6: rigorous continuous-price range/threshold bundle screen."""

import gzip
import hashlib
import itertools
import json
import re
import sqlite3
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import timestamp

OUT = Path("reports/kalshi/range_replication_v2")
SPEC = Path("experiments/specs/range_replication_v2.json")
SOURCE = "kalshi_range_replication_minute_v2"
NY = ZoneInfo("America/New_York")
FIELDS = (
    "rules_secondary",
    "market_type",
    "expected_expiration_time",
    "latest_expiration_time",
    "occurrence_datetime",
    "notional_value_dollars",
    "early_close_condition",
    "settlement_bounds_type",
    "settlement_timer_seconds",
)


def parse(m):
    text = " ".join(m.get("rules_primary", "").split())
    match = re.fullmatch(
        r"If the simple average of the sixty seconds of CF Benchmarks' Bitcoin Real-Time Index \(BRTI\) before (\d{1,2} [AP]M E[DS]T) is (above|below|between) ([\d.]+(?:-[\d.]+)?) at (\d{1,2} [AP]M E[DS]T) on ([A-Za-z]{3} \d{1,2}, \d{4}), then the market resolves to Yes\.",
        text,
    )
    if (
        not match
        or match[1] != match[4]
        or m.get("market_type") != "binary"
        or m.get("notional_value_dollars") != "1.0000"
    ):
        return None
    named = datetime.strptime(
        match[5] + " " + match[1].rsplit(" ", 1)[0], "%b %d, %Y %I %p"
    ).replace(tzinfo=NY)
    if named.tzname() != match[1].rsplit(" ", 1)[1] or int(named.timestamp()) != timestamp(
        m.get("close_time")
    ):
        return None
    op = match[2]
    try:
        values = [Decimal(v) for v in match[3].split("-")]
        floor = Decimal(str(m["floor_strike"])) if m.get("floor_strike") is not None else None
        cap = Decimal(str(m["cap_strike"])) if m.get("cap_strike") is not None else None
    except (InvalidOperation, TypeError, ValueError):
        return None
    if any(not value.is_finite() for value in values) or any(
        value is not None and not value.is_finite() for value in (floor, cap)
    ):
        return None
    if op == "between":
        if len(values) != 2 or values[0] > values[1] or m.get("strike_type") != "between":
            return None
        if floor != values[0] or cap != values[1]:
            return None
    elif op == "above":
        if len(values) != 1 or m.get("strike_type") != "greater" or floor != values[0]:
            return None
    else:
        if len(values) != 1 or m.get("strike_type") != "less" or cap != values[0]:
            return None
    signature = hashlib.sha256(
        json.dumps(
            dict(named_close=int(named.timestamp()), **{f: m.get(f) for f in FIELDS}),
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return {"op": op, "values": values, "signature": signature, "close": int(named.timestamp())}


def yes(parsed, value):
    if value is None:
        return 0
    if parsed["op"] == "above":
        return int(value > parsed["values"][0])
    if parsed["op"] == "below":
        return int(value < parsed["values"][0])
    lo, hi = parsed["values"]
    return int(lo <= value <= hi)


def certify(parsed, sides):
    boundaries = sorted({Decimal(0)} | {v for p in parsed for v in p["values"]})
    cases = set(boundaries)
    cases.update((a + b) / 2 for a, b in itertools.pairwise(boundaries))
    cases.add(boundaries[-1] + 1)
    outcomes = []
    for value in [*sorted(cases), None]:
        payout = sum(
            yes(p, value) if side == "yes" else 1 - yes(p, value)
            for p, side in zip(parsed, sides, strict=True)
        )
        outcomes.append(
            {"price": str(value) if value is not None else "no_data_all_NO", "payout": payout}
        )
    return {"minimum_payout": min(r["payout"] for r in outcomes), "cases": outcomes}


def select(spec):
    db = sqlite3.connect("file:data/kalshi_compact/catalog.sqlite?mode=ro", uri=True)
    codes = [
        datetime.fromisoformat(spec["target_date"]).strftime("%y%b%d").upper() + f"{hour:02}"
        for hour in spec["target_hours_local"]
    ]
    events = [series + "-" + code for code in codes for series in ("KXBTC", "KXBTCD")]
    placeholders = ",".join("?" for _ in events)
    pointers = db.execute(
        f"SELECT m.ticker,m.row_index,m.page_hash,p.path,p.url,p.params,p.fetched FROM markets m JOIN pages p ON p.hash=m.page_hash WHERE m.event IN ({placeholders})",
        events,
    ).fetchall()
    bypage = defaultdict(list)
    for row in pointers:
        bypage[row[2]].append(row)
    markets = {}
    provenance = {}
    store = RawStore()
    already = {
        m.get("compact_page_sha256")
        for _, m in store.iter_records(SOURCE)
        if m.get("kind") == "markets"
    }
    for digest, rows in bypage.items():
        payload = gzip.decompress(Path(rows[0][3]).read_bytes())
        if hashlib.sha256(payload).hexdigest() != digest:
            raise ValueError("Compact page hash mismatch")
        doc = json.loads(payload)
        for ticker, index, *_ in rows:
            m = doc["markets"][index]
            if m["ticker"] != ticker:
                raise ValueError("Compact pointer mismatch")
            markets[ticker] = m
            provenance[ticker] = {"page_sha256": digest, "row_index": index}
        if digest not in already:
            sample = rows[0]
            store.write_raw(
                SOURCE,
                "catalog-" + digest,
                payload,
                {
                    "url": sample[4],
                    "params": json.loads(sample[5]),
                    "kind": "markets",
                    "compact_page_sha256": digest,
                    "fetched_at": datetime.fromtimestamp(sample[6], UTC).isoformat(),
                },
            )
    db.close()
    parsed = {t: parse(m) for t, m in markets.items()}
    groups = defaultdict(list)
    excluded = defaultdict(int)
    for t, p in parsed.items():
        if p is None:
            excluded["unsupported_definition"] += 1
            continue
        if (
            markets[t].get("result") not in ("yes", "no")
            or timestamp(markets[t].get("settlement_ts")) is None
        ):
            excluded["unresolved_metadata"] += 1
            continue
        groups[p["signature"]].append(t)
    relations = []
    for signature, tickers in sorted(groups.items()):
        ranges = sorted(
            (t for t in tickers if parsed[t]["op"] == "between"),
            key=lambda t: parsed[t]["values"][0],
        )
        thresholds = sorted(
            (t for t in tickers if parsed[t]["op"] == "above"),
            key=lambda t: (parsed[t]["values"][0], t),
        )
        if not ranges or not thresholds:
            continue
        centers = [sum(parsed[t]["values"]) / 2 for t in ranges]
        median = (centers[(len(centers) - 1) // 2] + centers[len(centers) // 2]) / 2
        chosen = sorted(
            ranges,
            key=lambda t: (abs(sum(parsed[t]["values"]) / 2 - median), parsed[t]["values"][0], t),
        )[:20]
        for r in chosen:
            lo, hi = parsed[r]["values"]
            lower = [t for t in thresholds if parsed[t]["values"][0] <= lo]
            upper = [t for t in thresholds if parsed[t]["values"][0] >= hi]
            if not lower or not upper:
                excluded["missing_boundary_threshold"] += 1
                continue
            a = max(lower, key=lambda t: (parsed[t]["values"][0], t))
            b = min(upper, key=lambda t: (parsed[t]["values"][0], t))
            triple = [r, a, b]
            values = {markets[t].get("expiration_value") for t in triple}
            if len(values) != 1:
                excluded["different_recorded_values"] += 1
                continue
            value = values.pop()
            try:
                actual = Decimal(value)
            except (InvalidOperation, TypeError):
                excluded["missing_numeric_value"] += 1
                continue
            if not actual.is_finite() or any(
                yes(parsed[t], actual) != int(markets[t]["result"] == "yes") for t in triple
            ):
                excluded["recorded_value_payoff_conflict"] += 1
                continue
            certificates = {
                direction: certify([parsed[t] for t in triple], sides)
                for direction, sides in [
                    ("range_yes", ("yes", "no", "yes")),
                    ("range_no", ("no", "yes", "no")),
                ]
            }
            relations.append(
                {
                    "id": r,
                    "signature": signature,
                    "event": "BTC-BRTI-" + str(parsed[r]["close"]),
                    "tickers": triple,
                    "close": parsed[r]["close"],
                    "certificates": certificates,
                }
            )
    selected = {t for relation in relations for t in relation["tickers"]}
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [
        ("relations", relations),
        ("selected_markets", {t: markets[t] for t in sorted(selected)}),
        (
            "selection_manifest",
            {
                "spec": spec,
                "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
                "catalog_contracts": len(markets),
                "selected_contracts": len(selected),
                "relations": len(relations),
                "excluded": dict(excluded),
                "compact_provenance": {t: provenance[t] for t in sorted(selected)},
            },
        ),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    return relations, {t: markets[t] for t in selected}


def quote_parameters(m, spec):
    close, opened = timestamp(m["close_time"]), timestamp(m["open_time"])
    result = {
        "start_ts": max(opened, close - 3600),
        "end_ts": close - 60,
        "period_interval": spec["period_interval_minutes"],
    }
    if (
        not opened <= result["start_ts"] < result["end_ts"] < close
        or result["period_interval"] != 1
    ):
        raise ValueError("Quote window must lie within the actual trading hour")
    return result


def quotes(markets, spec):
    result = defaultdict(dict)
    hashes = []
    excluded = defaultdict(int)
    for payload, meta in RawStore().iter_records(SOURCE):
        hashes.append(meta["sha256"])
        if meta.get("kind") != "candles":
            continue
        ticker = meta["ticker"]
        m = markets[ticker]
        if meta["params"] != quote_parameters(m, spec):
            excluded["nonregistered_window_responses_ignored"] += 1
            continue
        for bar in json.loads(payload)["candlesticks"]:
            try:
                ts = bar["end_period_ts"]
                bid = float(bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close")))
                ask = float(bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close")))
                volume = float(bar.get("volume_fp", bar.get("volume")) or 0)
                if not (
                    0 < bid <= ask < 1
                    and ask - bid <= 0.05
                    and volume > 0
                    and timestamp(m["open_time"])
                    <= ts
                    < min(timestamp(m["close_time"]), timestamp(m["settlement_ts"]))
                ):
                    excluded["ineligible_quote"] += 1
                    continue
                result[ticker][ts] = bid, ask, volume
            except (ValueError, TypeError, KeyError):
                excluded["missing_quote"] += 1
    return result, hashes, dict(excluded)


def main():
    spec = json.loads(SPEC.read_text())
    relations = json.loads((OUT / "relations.json").read_text())
    markets = json.loads((OUT / "selected_markets.json").read_text())
    selection = json.loads((OUT / "selection_manifest.json").read_text())
    if hashlib.sha256(SPEC.read_bytes()).hexdigest() != selection["spec_sha256"]:
        raise ValueError("Selection specification changed")
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"] or collection["contracts"] != len(markets):
        raise ValueError("Incomplete quote collection")
    q, hashes, quality = quotes(markets, spec)
    orders = defaultdict(list)
    checks = defaultdict(int)
    observations = []
    for relation in relations:
        tickers = relation["tickers"]
        common = sorted(set.intersection(*(set(q[t]) for t in tickers)))
        for direction, sides in [
            ("range_yes", ("yes", "no", "yes")),
            ("range_no", ("no", "yes", "no")),
        ]:
            certificate = relation["certificates"][direction]
            minimum = certificate["minimum_payout"]
            if minimum == 0:
                checks["zero_minimum_payout_rejected"] += 1
                continue
            name = "range_replication:" + direction
            for entry in common:
                checks[direction + ":common_quote_checks"] += 1
                legs = tuple(
                    Leg(
                        t,
                        side,
                        q[t][entry][1] if side == "yes" else 1 - q[t][entry][0],
                        float(markets[t]["result"] == side),
                    )
                    for t, side in zip(tickers, sides, strict=True)
                )
                cost = sum(leg.price + fee(leg.price) for leg in legs)
                buffered = cost + 0.01 * len(legs)
                observations.append(
                    {
                        "relation": relation["id"],
                        "direction": direction,
                        "entry": entry,
                        "minimum_payout": minimum,
                        "modeled_unit_cost": cost,
                        "buffered_cost": buffered,
                        "legs": [
                            {"ticker": leg.ticker, "side": leg.side, "price": leg.price}
                            for leg in legs
                        ],
                        "fee_rounding_cost_per_unit": {
                            str(n): sum(leg.price + fee(leg.price, n) for leg in legs)
                            for n in (1, 10, 50, 100)
                        },
                    }
                )
                if buffered < minimum:
                    orders[name].append(
                        Order(
                            name,
                            relation["event"],
                            entry,
                            max(timestamp(markets[t]["settlement_ts"]) for t in tickers),
                            legs,
                        )
                    )
                    break
    results = []
    trades = []
    for direction in ("range_yes", "range_no"):
        name = "range_replication:" + direction
        for slip in spec["slippage_per_entry_leg"]:
            stats, rows = simulate(orders[name], slippage=slip)
            stats.update(model=name, split="diagnostic", slippage=slip)
            results.append(stats)
            if slip == 0:
                trades.extend(dict(row, split="diagnostic") for row in rows)
    manifest = {
        "original_ids": [6],
        "scope": spec["scope"],
        "selection": selection,
        "relations": len(relations),
        "checks": dict(checks),
        "qualifying_signals": sum(len(v) for v in orders.values()),
        "quote_quality": quality,
        "input_raw_sha256": hashes,
        "limitations": spec["limitations"],
    }
    for name, data in [
        ("manifest", manifest),
        ("results", results),
        ("trades", trades),
        ("quote_checks", observations),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(
        json.dumps(
            {
                "relations": len(relations),
                "checks": dict(checks),
                "qualifying_signals": manifest["qualifying_signals"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
