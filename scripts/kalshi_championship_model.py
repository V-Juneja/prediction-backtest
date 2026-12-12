"""Bracket propagation from opening seeds and only already available results."""

import json
from collections import defaultdict
from pathlib import Path

from scripts.kalshi_nba_series_model import distribution

BRACKETS = Path("data/derived/nba_championship_v1/brackets.json")
ORDER = [1, 8, 4, 5, 3, 6, 2, 7]


def propagate(teams, series_probability):
    """Integrate all possible paths instead of fixing later-round opponents."""
    if len(teams) == 1:
        return {teams[0]: 1.0}
    if not teams or len(teams) & (len(teams) - 1) or len(set(teams)) != len(teams):
        raise ValueError("Distinct power-of-two bracket required")
    half = len(teams) // 2
    left = propagate(teams[:half], series_probability)
    right = propagate(teams[half:], series_probability)
    result = defaultdict(float)
    for a, pa in left.items():
        for b, pb in right.items():
            if pa == 0 or pb == 0:
                continue
            p = series_probability(a, b)
            if not 0 <= p <= 1:
                raise ValueError("Invalid series probability")
            result[a] += pa * pb * p
            result[b] += pa * pb * (1 - p)
    return {team: result.get(team, 0.0) for team in teams}


def known_series(games, cutoff):
    """Neither future participants nor future scores appear in this state."""
    states = {}
    for g in games.sort_values(["available", "game_id"]).itertuples():
        if g.available.timestamp() > cutoff:
            continue
        if g.home_score == g.away_score:
            raise ValueError("Tied playoff result")
        pair = tuple(sorted([g.home_team, g.away_team]))
        state = states.setdefault(pair, {"wins": {t: 0 for t in pair}, "host": g.home_team})
        winner = g.home_team if g.home_score > g.away_score else g.away_team
        if max(state["wins"].values()) >= 4:
            raise ValueError("Game after series conclusion")
        state["wins"][winner] += 1
    return states


def championship_probabilities(bracket, ratings, states, elo, fair=False):
    conferences = bracket["conferences"]
    teams = [conferences[c][str(seed)] for c in ("East", "West") for seed in ORDER]
    seeds = {
        team: (conf, int(seed))
        for conf, values in conferences.items()
        for seed, team in values.items()
    }

    def series_probability(a, b):
        state = states.get(tuple(sorted([a, b])))
        wins = [state["wins"][a], state["wins"][b]] if state else [0, 0]
        if max(wins) == 4:
            return float(wins[0] == 4)
        if fair:
            terminal = distribution([0.5] * 7, *wins)
            return sum(p for (w, _), p in terminal.items() if w == 4)
        if state:
            hosts = [state["host"]]
        elif seeds[a][0] == seeds[b][0]:
            hosts = [a if seeds[a][1] < seeds[b][1] else b]
        else:
            # Deliberate simple model: average both home allocations before
            # an observed Finals game, rather than use future fixture hosts.
            hosts = [a, b]
        values = []
        for host in hosts:
            game_probs = []
            for index in range(7):
                a_home = (host == a) == (index in (0, 1, 4, 6))
                advantage = elo["home_advantage"] * (1 if a_home else -1)
                difference = ratings.get(a, elo["initial"]) - ratings.get(b, elo["initial"])
                game_probs.append(1 / (1 + 10 ** (-(difference + advantage) / elo["scale"])))
            terminal = distribution(game_probs, *wins)
            values.append(sum(p for (w, _), p in terminal.items() if w == 4))
        return sum(values) / len(values)

    result = propagate(teams, series_probability)
    if abs(sum(result.values()) - 1) > 1e-9:
        raise ValueError("Championship probability mass lost")
    return {t: result.get(t, 0.0) for t in teams}


def load_brackets():
    return json.loads(BRACKETS.read_text())
