"""Original #48: first-release claims calendar model with causal calibration."""

import hashlib
import itertools
import json
import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from scipy.stats import norm
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_holiday_filter import parse_calendar

OUT = Path("reports/kalshi/claims_calendar_v1")
SPEC = Path("experiments/specs/claims_calendar_v1.json")
SOURCE = "kalshi_claims_candles_v1"
RELEASES = Path("data/derived/claims_v1/first_releases.json")


def catalog():
    markets = {}
    hashes = []
    for payload, meta in RawStore().iter_records("kalshi_economics_research_v1"):
        hashes.append(meta["sha256"])
        for market in json.loads(payload)["markets"]:
            if market["ticker"].startswith("KXJOBLESSCLAIMS-"):
                markets[market["ticker"]] = market
    return markets, hashes


def prepare(markets):
    groups = defaultdict(list)
    excluded = defaultdict(int)
    events = []
    for ticker, market in markets.items():
        groups[market["event_ticker"]].append(ticker)
    for event, tickers in sorted(groups.items()):
        try:
            release = datetime.strptime(event.split("-")[1], "%y%b%d").replace(tzinfo=UTC)
            valid = []
            targets = set()
            for ticker in tickers:
                rule = " ".join(markets[ticker].get("rules_primary", "").split())
                match = re.fullmatch(
                    r"If there are at least ([\d,]+) (?:seasonally adjusted )?initial jobless claims for the week ending ([A-Za-z]+ \d{1,2}, \d{4}), then the market resolves to Yes\.",
                    rule,
                )
                if not match:
                    excluded["unsupported_rule"] += 1
                    continue
                try:
                    target = datetime.strptime(match[2], "%b %d, %Y").date()
                except ValueError:
                    target = datetime.strptime(match[2], "%B %d, %Y").date()
                if target.weekday() != 5 or not 0 < (release.date() - target).days <= 14:
                    excluded["invalid_target_week"] += 1
                    continue
                targets.add(target.isoformat())
                valid.append((ticker, int(match[1].replace(",", ""))))
            if len(targets) != 1 or not valid:
                excluded["inconsistent_event_target"] += 1
                continue
            decision = int((release - timedelta(days=1) + timedelta(hours=12)).timestamp())
            events.append(
                {
                    "event": event,
                    "target": targets.pop(),
                    "publication_date": release.date().isoformat(),
                    "decision": decision,
                    "entry": decision + 3600,
                    "tickers": valid,
                }
            )
        except (ValueError, KeyError, IndexError):
            excluded["metadata_error"] += 1
    return sorted(events, key=lambda row: row["decision"]), dict(excluded)


def features(event, releases, holidays):
    prior = sorted(
        (
            r
            for r in releases
            if r["available"] < event["decision"] and r["target"] < event["target"]
        ),
        key=lambda r: r["target"],
    )
    if len(prior) < 4:
        return None
    recent = prior[-4:]
    dates = [datetime.fromisoformat(r["target"]).date() for r in recent] + [
        datetime.fromisoformat(event["target"]).date()
    ]
    if any((b - a).days != 7 for a, b in itertools.pairwise(dates)):
        return None

    def holiday_in_week(end):
        return int(any((end - timedelta(days=k)).isoformat() in holidays for k in range(7)))

    values = [r["actual"] / 1000 for r in recent]
    return [
        values[-1],
        float(np.mean(values)),
        values[-1] - values[-2],
        holiday_in_week(dates[-1]),
        holiday_in_week(dates[-2]),
        int(datetime.fromisoformat(event["publication_date"]).weekday() == 2),
    ]


def forecasts(releases, events, holidays, spec):
    # DOL report examples include weeks without contracts, never current labels
    # before their assumed availability. Contract decisions use ticker schedules.
    examples = []
    for release in releases:
        day = datetime.fromisoformat(release["publication_date"]).replace(tzinfo=UTC)
        example = dict(
            release, decision=int((day - timedelta(days=1) + timedelta(hours=12)).timestamp())
        )
        x = features(example, releases, holidays)
        if x is not None:
            examples.append(dict(example, x=x))
    requested = {event["decision"]: event for event in events}
    decisions = sorted(set(requested) | {r["decision"] for r in examples})
    examples_by_time = {r["decision"]: r for r in examples}
    if len(examples_by_time) != len(examples) or len(requested) != len(events):
        raise ValueError("Duplicate release decision times require a separate adapter")
    errors = defaultdict(list)
    output = []
    diagnostics = defaultdict(int)
    for decision in decisions:
        current = requested.get(decision) or examples_by_time[decision]
        request_matches = True
        if (
            decision in requested
            and decision in examples_by_time
            and requested[decision]["target"] != examples_by_time[decision]["target"]
        ):
            current = examples_by_time[decision]
            request_matches = False
            diagnostics["contract_report_target_conflict"] += 1
        x = features(current, releases, holidays)
        if x is None:
            diagnostics["discontinuous_or_missing_lag_history"] += 1
            continue
        train = [
            r
            for r in examples
            if r["available"] < decision
            and r["decision"] < decision
            and r["target"] < current["target"]
        ]
        if len(train) < spec["minimum_train_examples"]:
            diagnostics["insufficient_training_examples"] += 1
            continue
        fit = make_pipeline(StandardScaler(), Ridge(alpha=spec["ridge_alpha"]))
        fit.fit([r["x"] for r in train], [r["actual"] / 1000 for r in train])
        autoregressive = make_pipeline(StandardScaler(), Ridge(alpha=spec["ridge_alpha"]))
        autoregressive.fit([r["x"][:3] for r in train], [r["actual"] / 1000 for r in train])
        raw = {
            "calendar_ridge": float(fit.predict([x])[0]) * 1000,
            "trailing4_control": x[1] * 1000,
            "autoregressive_ridge_control": float(autoregressive.predict([x[:3]])[0]) * 1000,
        }
        raw = {model: raw[model] for model in spec["models"]}
        calibrated = {}
        for model, point in raw.items():
            prior = [r["actual"] - r["point"] for r in errors[model] if r["available"] < decision]
            if len(prior) >= spec["minimum_prequential_calibration_errors"]:
                calibrated[model] = {
                    "mean": point + float(np.mean(prior)),
                    "sigma": max(10000.0, float(np.std(prior, ddof=1))),
                    "training_examples": len(train),
                    "calibration_examples": len(prior),
                }
        if len(calibrated) == len(spec["models"]) and decision in requested and request_matches:
            output.append(dict(current, models=calibrated))
        else:
            diagnostics["common_calibration_burnin_or_noncontract_week"] += 1
        if decision in examples_by_time:
            label = examples_by_time[decision]
            for model, point in raw.items():
                errors[model].append(
                    {"point": point, "actual": label["actual"], "available": label["available"]}
                )
    return output, dict(diagnostics)


def quotes(markets):
    values = defaultdict(dict)
    hashes = []
    excluded = defaultdict(int)
    for payload, meta in RawStore().iter_records(SOURCE):
        hashes.append(meta["sha256"])
        if meta.get("kind") != "candles":
            continue
        ticker = meta["ticker"]
        market = markets[ticker]
        for bar in json.loads(payload)["candlesticks"]:
            try:
                bid = float(bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close")))
                ask = float(bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close")))
                volume = float(bar.get("volume_fp", bar.get("volume")) or 0)
                ts = bar["end_period_ts"]
                if not (
                    0 < bid <= ask < 1
                    and ask - bid <= 0.05
                    and volume > 0
                    and timestamp(market["open_time"])
                    <= ts
                    < min(timestamp(market["close_time"]), timestamp(market["settlement_ts"]))
                ):
                    excluded["ineligible_quote"] += 1
                    continue
                values[ticker][ts] = bid, ask, volume
            except (TypeError, ValueError, KeyError):
                excluded["missing_quote"] += 1
    return values, hashes, dict(excluded)


def main():
    spec = json.loads(SPEC.read_text())
    markets, hashes = catalog()
    events, excluded = prepare(markets)
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"] or collection["contracts"] != sum(
        len(e["tickers"]) for e in events
    ):
        raise ValueError("Incomplete quote collection")
    vintages = json.loads(RELEASES.read_text())["releases"]
    by_target = {r["target"]: r for r in vintages}
    calendar_payload, calendar_meta = list(RawStore().iter_records("opm_calendar"))[-1]
    holidays = parse_calendar(calendar_payload.decode())
    fitted, diagnostics = forecasts(vintages, events, holidays, spec)
    q, qhashes, quality = quotes(markets)
    orders = defaultdict(list)
    predictions = []
    for event in fitted:
        release = by_target.get(event["target"])
        if release is None or release["publication_date"] != event["publication_date"]:
            excluded["missing_or_mismatched_first_release"] = (
                excluded.get("missing_or_mismatched_first_release", 0) + 1
            )
            continue
        actual = release["actual"]
        valid = []
        for ticker, threshold in event["tickers"]:
            market = markets[ticker]
            value = market.get("expiration_value")
            if value and int(str(value).replace(",", "")) != actual:
                excluded["first_release_settlement_conflict"] = (
                    excluded.get("first_release_settlement_conflict", 0) + 1
                )
                continue
            if market.get("result") not in ("yes", "no") or (actual >= threshold) != (
                market["result"] == "yes"
            ):
                excluded["binary_rule_conflict"] = excluded.get("binary_rule_conflict", 0) + 1
                continue
            valid.append((ticker, threshold))
        for model, estimate in event["models"].items():
            options = []
            for ticker, threshold in valid:
                if event["entry"] not in q.get(ticker, {}):
                    continue
                bid, ask, _ = q[ticker][event["entry"]]
                p = float(norm.sf((threshold - 500 - estimate["mean"]) / estimate["sigma"]))
                predictions.append(
                    dict(
                        model=model,
                        event=event["event"],
                        ticker=ticker,
                        decision=event["decision"],
                        entry=event["entry"],
                        p=p,
                        bid=bid,
                        ask=ask,
                        outcome=int(markets[ticker]["result"] == "yes"),
                        **estimate,
                    )
                )
                for side, price, winp in [("yes", ask, p), ("no", 1 - bid, 1 - p)]:
                    edge = winp - price - fee(price)
                    if edge >= spec["minimum_net_edge"]:
                        options.append((edge, ticker, side, price, winp))
            if options:
                _, ticker, side, price, winp = max(options, key=lambda o: (o[0], o[1], o[2]))
                orders[model].append(
                    Order(
                        model,
                        event["event"],
                        event["entry"],
                        timestamp(markets[ticker]["settlement_ts"]),
                        (Leg(ticker, side, price, float(markets[ticker]["result"] == side)),),
                        forecast_win_probability=winp,
                    )
                )
    later = {e["event"] for e in events[int(0.7 * len(events)) :]}
    results = []
    trades = []
    for model in spec["models"]:
        for split in ("development", "later_evaluation"):
            selected = [
                o for o in orders[model] if (o.event in later) == (split == "later_evaluation")
            ]
            for slip in spec["slippage_per_entry"]:
                stats, rows = simulate(selected, slippage=slip)
                stats.update(model=model, split=split, slippage=slip)
                results.append(stats)
                if slip == 0:
                    trades.extend(dict(r, split=split) for r in rows)
    manifest = {
        "original_ids": [48],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "catalog_events": len(events),
        "first_release_count": len(vintages),
        "forecast_events": len(fitted),
        "excluded": excluded,
        "diagnostics": diagnostics,
        "quote_quality": quality,
        "market_raw_sha256": hashes + qhashes,
        "vintage_file_sha256": hashlib.sha256(RELEASES.read_bytes()).hexdigest(),
        "calendar_raw_sha256": calendar_meta["sha256"],
        "later_event_ids": sorted(later),
    }
    for name, data in [
        ("manifest", manifest),
        ("results", results),
        ("trades", trades),
        ("predictions", predictions),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
