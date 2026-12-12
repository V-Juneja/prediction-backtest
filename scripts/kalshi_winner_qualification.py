"""Original #11: NBA implication prices, with documented exception states."""

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.collect_implication_catalog import SOURCE as CATALOG
from scripts.kalshi_evidence_suite import timestamp

OUT = Path("reports/kalshi/winner_qualification_v1")
SPEC = Path("experiments/specs/winner_qualification_v1.json")
SOURCE = "kalshi_winner_qualification_candles_v1"
EAST_CODES = {
    "ATL",
    "BOS",
    "BKN",
    "CHA",
    "CHI",
    "CLE",
    "DET",
    "IND",
    "MIA",
    "MIL",
    "NYK",
    "ORL",
    "PHI",
    "TOR",
    "WAS",
}
WEST_CODES = {
    "DAL",
    "DEN",
    "GSW",
    "HOU",
    "LAC",
    "LAL",
    "MEM",
    "MIN",
    "NOP",
    "OKC",
    "PHX",
    "POR",
    "SAC",
    "SAS",
    "UTA",
}


def bundle_payoff(winner_yes, qualifier_yes):
    if not 0 <= winner_yes <= 1 or not 0 <= qualifier_yes <= 1:
        raise ValueError("Invalid settlement fraction")
    return qualifier_yes + 1 - winner_yes


def catalog():
    markets = {}
    hashes = []
    for payload, meta in RawStore().iter_records(CATALOG):
        hashes.append(meta["sha256"])
        if meta.get("kind") == "markets":
            for m in json.loads(payload)["markets"]:
                if m["ticker"].split("-")[0] in ("KXNBA", "KXNBAEAST", "KXNBAWEST"):
                    markets[m["ticker"]] = m
    return markets, hashes


def parse(m, events):
    pieces = m["ticker"].split("-")
    if (
        len(pieces) != 3
        or pieces[0] not in ("KXNBA", "KXNBAEAST", "KXNBAWEST")
        or pieces[1] not in ("25", "26")
    ):
        return None
    season = 2000 + int(pieces[1])
    event = events.get(m["event_ticker"], {})
    subtitle = event.get("sub_title", "").strip()
    if not (
        re.search(rf"(?<!\d){season}(?!\d)", subtitle)
        or subtitle == f"{season - 1}-{str(season)[-2:]}"
    ):
        return None
    rule = " ".join(m.get("rules_primary", "").split())
    champion = pieces[0] == "KXNBA"
    if season == 2025:
        pattern = (
            r"If the (.+) basketball team wins the Pro Men's Basketball Championship, then the market resolves to Yes\."
            if champion
            else r"If the (.+) basketball team wins the Pro Basketball Men's (Eastern|Western) Conference Finals, then the market resolves to Yes\."
        )
    else:
        pattern = (
            rf"If (.+) wins? the {season} Pro Basketball Finals, then the market resolves to Yes\."
            if champion
            else rf"If (.+) wins? the {season} Pro Basketball (Eastern|Western) Conference Championship, then the market resolves to Yes\."
        )
    match = re.fullmatch(pattern, rule)
    if not match:
        return None
    if not champion and ((pieces[0] == "KXNBAEAST") != (match[2] == "Eastern")):
        return None
    if not champion and pieces[2] not in (EAST_CODES if match[2] == "Eastern" else WEST_CODES):
        return None
    return {
        "team": match[1].casefold(),
        "team_code": pieces[2],
        "season": season,
        "role": "league_winner" if champion else "conference_winner",
    }


def prepare(markets, events):
    groups = defaultdict(lambda: defaultdict(list))
    excluded = defaultdict(int)
    for ticker, m in sorted(markets.items()):
        parsed = parse(m, events)
        if parsed is None:
            excluded["unsupported_definition_or_season"] += 1
            continue
        if (
            m.get("market_type") != "binary"
            or m.get("result") not in ("yes", "no")
            or m.get("notional_value_dollars") != "1.0000"
        ):
            excluded["unresolved_or_nonbinary"] += 1
            continue
        groups[(parsed["season"], parsed["team"], parsed["team_code"])][parsed["role"]].append(
            ticker
        )
    relations = []
    for (season, team, code), roles in sorted(groups.items()):
        if len(roles["league_winner"]) != 1 or len(roles["conference_winner"]) != 1:
            excluded["missing_or_ambiguous_pair"] += 1
            continue
        winner, qualifier = roles["league_winner"][0], roles["conference_winner"][0]
        w, q = markets[winner], markets[qualifier]
        opened = max(timestamp(w["open_time"]), timestamp(q["open_time"]))
        closed = min(
            timestamp(w["close_time"]),
            timestamp(q["close_time"]),
            timestamp(w["settlement_ts"]),
            timestamp(q["settlement_ts"]),
        )
        if opened >= closed:
            excluded["no_shared_lifetime"] += 1
            continue
        relations.append(
            {
                "id": winner,
                "event": f"NBA-{season}",
                "season": season,
                "team": team,
                "team_code": code,
                "winner": winner,
                "qualifier": qualifier,
                "opened": opened,
                "closed": closed,
                "normal_minimum_payout": 1,
                "exception_stress_minimum_payout": 0,
                "observed_normal_relation_violation": w["result"] == "yes" and q["result"] == "no",
            }
        )
    return relations, dict(excluded)


def quotes(markets):
    result = defaultdict(dict)
    hashes = []
    excluded = defaultdict(int)
    for payload, meta in RawStore().iter_records(SOURCE):
        hashes.append(meta["sha256"])
        if meta.get("kind") != "candles":
            continue
        ticker = meta["ticker"]
        m = markets[ticker]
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
    terms = [
        meta
        for _, meta in RawStore().iter_records("kalshi_contract_terms_v1")
        if meta["url"] == "https://assets.kalshi.com/contract_terms/TITLE.pdf"
    ]
    if not terms:
        raise ValueError("Current TITLE risk-stress source has not been cached")
    markets, hashes = catalog()
    events = json.loads(
        Path("reports/kalshi/implication_catalog_v1/event_definitions.json").read_text()
    )
    relations, excluded = prepare(markets, events)
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"] or collection["relations"] != len(relations):
        raise ValueError("Incomplete collection")
    q, qhashes, quality = quotes(markets)
    orders = []
    checks = []
    for relation in relations:
        w, c = relation["winner"], relation["qualifier"]
        common = sorted(set(q[w]) & set(q[c]))
        for ts in common:
            if not relation["opened"] <= ts < relation["closed"]:
                continue
            legs = (
                Leg(c, "yes", q[c][ts][1], float(markets[c]["result"] == "yes")),
                Leg(w, "no", 1 - q[w][ts][0], float(markets[w]["result"] == "no")),
            )
            cost = sum(leg.price + fee(leg.price) for leg in legs)
            checks.append(
                {
                    "relation": relation["id"],
                    "entry": ts,
                    "normal_unit_cost": cost,
                    "buffered_cost": cost + 0.02,
                    "normal_minimum_payout": 1,
                    "exception_minimum_payout": 0,
                }
            )
            if cost + 0.02 < 1:
                orders.append(
                    Order(
                        "normal_playoff_conditional",
                        relation["event"],
                        ts,
                        max(timestamp(markets[t]["settlement_ts"]) for t in (w, c)),
                        legs,
                    )
                )
                break
    results = []
    trades = []
    for model, selected in [("strict_guarantee", []), ("normal_playoff_conditional", orders)]:
        for slip in spec["slippage_per_entry_leg"]:
            stats, rows = simulate(selected, slippage=slip)
            stats.update(model=model, split="diagnostic", slippage=slip)
            results.append(stats)
            if slip == 0:
                trades.extend(dict(row, split="diagnostic") for row in rows)
    manifest = {
        "original_ids": [11],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "current_terms_raw_sha256": terms[-1]["sha256"],
        "current_terms_fetched_at": terms[-1]["fetched_at"],
        "terms_scope": "Current retrieved terms used as exception stress; original historical applicability unverified",
        "relations": len(relations),
        "observed_normal_relation_violations": sum(
            r["observed_normal_relation_violation"] for r in relations
        ),
        "conditional_quote_checks": len(checks),
        "conditional_signals": len(orders),
        "strict_guarantee_signals": 0,
        "excluded": excluded,
        "quote_quality": quality,
        "input_raw_sha256": hashes + qhashes,
    }
    for name, data in [
        ("manifest", manifest),
        ("relations", relations),
        ("results", results),
        ("trades", trades),
        ("quote_checks", checks),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(
        json.dumps(
            {
                key: manifest[key]
                for key in (
                    "relations",
                    "conditional_quote_checks",
                    "conditional_signals",
                    "strict_guarantee_signals",
                    "excluded",
                )
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
