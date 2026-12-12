"""Exact best-of-seven payoff probabilities and strict NBA contract mapping."""

import json
import math
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import pandas as pd

from pp.data.store import RawStore

SOURCE = "kalshi_nba_series_catalog_v1"
OUT = Path("reports/kalshi/nba_series_v1")
NAMES = {
    "Atlanta": "ATL",
    "Boston": "BOS",
    "Cleveland": "CLE",
    "Denver": "DEN",
    "Detroit": "DET",
    "Golden State": "GS",
    "Houston": "HOU",
    "Indiana": "IND",
    "Los Angeles C": "LAC",
    "Los Angeles L": "LAL",
    "Memphis": "MEM",
    "Miami": "MIA",
    "Milwaukee": "MIL",
    "Minnesota": "MIN",
    "New York": "NY",
    "Oklahoma City": "OKC",
    "Orlando": "ORL",
    "Philadelphia": "PHI",
    "Phoenix": "PHX",
    "Portland": "POR",
    "San Antonio": "SA",
    "Toronto": "TOR",
}
NAME = "(?:" + "|".join(map(re.escape, sorted(NAMES, key=len, reverse=True))) + ")"


def distribution(probabilities, wins_a=0, wins_b=0):
    """Terminal scores from fixed as-of game probabilities; no sampled future."""
    if len(probabilities) != 7 or any(
        not math.isfinite(p) or not 0 <= p <= 1 for p in probabilities
    ):
        raise ValueError("Seven finite game probabilities required")
    if not all(
        isinstance(w, int) and not isinstance(w, bool) and 0 <= w <= 4 for w in (wins_a, wins_b)
    ) or (wins_a == wins_b == 4):
        raise ValueError("Invalid series state")

    @lru_cache(None)
    def visit(a, b):
        if a == 4 or b == 4:
            return {(a, b): 1.0}
        p = probabilities[a + b]
        result = defaultdict(float)
        for score, value in visit(a + 1, b).items():
            result[score] += p * value
        for score, value in visit(a, b + 1).items():
            result[score] += (1 - p) * value
        return dict(result)

    return visit(wins_a, wins_b)


def parse(m):
    rule = " ".join(m.get("rules_primary", "").split())
    pair = re.search(r"(" + NAME + r") vs (" + NAME + r")(?=[ ,])", rule)
    year = re.search(
        r"in the (20\d{2}) (?:professional basketball playoffs|Pro Basketball [Pp]layoffs)", rule
    )
    if not pair or not year:
        return None
    teams = [NAMES[pair[1]], NAMES[pair[2]]]
    family = m["ticker"].split("-")[0]
    out = {"teams": teams, "season": int(year[1]), "ticker": m["ticker"]}
    if family == "KXNBASERIES":
        match = re.match(r"If (" + NAME + r") wins the ", rule)
        if not match or NAMES[match[1]] not in teams:
            return None
        out.update(kind="winner", team=NAMES[match[1]])
    elif family == "KXNBASERIESSCORE":
        match = re.match(r"If the series score is (" + NAME + r") wins (4)-([0-3]) in the ", rule)
        if not match or NAMES[match[1]] not in teams:
            return None
        out.update(kind="score", team=NAMES[match[1]], losing_wins=int(match[3]))
    elif family == "KXNBASERIESGAMES":
        match = re.match(r"If above ([4-6]\.5) games are played in the ", rule)
        if not match:
            return None
        out.update(kind="games", threshold=float(match[1]))
    elif family == "KXNBASERIESSPREAD":
        match = re.match(r"If (" + NAME + r") wins by more than ([0-3]\.5) games in the ", rule)
        if not match or NAMES[match[1]] not in teams:
            return None
        out.update(kind="spread", team=NAMES[match[1]], threshold=float(match[2]))
    else:
        return None
    return out


def payoff(contract, score):
    a, b = score
    own, other = (a, b) if contract.get("team") == contract["teams"][0] else (b, a)
    kind = contract["kind"]
    if kind == "winner":
        return int(own == 4)
    if kind == "score":
        return int(own == 4 and other == contract["losing_wins"])
    if kind == "games":
        return int(a + b > contract["threshold"])
    if kind == "spread":
        return int(own - other > contract["threshold"])
    raise ValueError("Unknown payoff")


def catalog():
    markets = {}
    for payload, meta in RawStore().iter_records(SOURCE):
        if meta.get("kind") == "markets":
            markets.update((m["ticker"], m) for m in json.loads(payload)["markets"])
    return markets


def audit():
    markets = catalog()
    games = pd.read_csv(
        "data/derived/nba_research_v2/pregame_with_playoffs.csv", dtype={"game_id": str}
    )
    games = games[games.phase.eq("playoffs")].sort_values(["date", "game_id"])
    admitted, excluded = [], []
    for ticker, m in markets.items():
        c = parse(m)
        if c is None:
            excluded.append({"ticker": ticker, "reason": "unsupported_rule"})
            continue
        a, b = c["teams"]
        series = games[
            (games.season == c["season"])
            & games.home_team.isin([a, b])
            & games.away_team.isin([a, b])
        ]
        wins_a = sum(
            (r.home_score > r.away_score) == (r.home_team == a) for r in series.itertuples()
        )
        wins_b = len(series) - wins_a
        if len(series) not in range(4, 8) or max(wins_a, wins_b) != 4 or min(wins_a, wins_b) >= 4:
            excluded.append({"ticker": ticker, "reason": "incomplete_or_invalid_series_games"})
            continue
        if m.get("result") not in ("yes", "no") or payoff(c, (wins_a, wins_b)) != int(
            m["result"] == "yes"
        ):
            excluded.append({"ticker": ticker, "reason": "source_games_payoff_conflict"})
            continue
        c.update(game_ids=series.game_id.tolist(), final_score=[int(wins_a), int(wins_b)])
        admitted.append(c)
    out = {
        "contracts": len(markets),
        "admitted": admitted,
        "excluded": excluded,
        "scope": "Mapping and observed normal-completion payoff audit only; no price test, cancellation or historical rule-version proof",
    }
    (OUT / "contract_audit.json").write_text(json.dumps(out, indent=2) + "\n")
    print(
        json.dumps(
            {
                "contracts": len(markets),
                "admitted": len(admitted),
                "excluded": len(excluded),
                "reasons": dict(
                    pd.Series([e["reason"] for e in excluded], dtype=str).value_counts()
                ),
            },
            default=int,
        )
    )


if __name__ == "__main__":
    audit()
