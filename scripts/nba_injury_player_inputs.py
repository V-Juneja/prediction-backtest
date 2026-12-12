"""Local historical player boxes: explicit identities, times and unknown minutes."""

import io
import json
import re
import unicodedata
from collections import Counter

import pandas as pd

from pp.data.store import RawStore
from scripts.extract_nba_injury_reports import OUT

ALIASES = {"GS": "GSW", "NO": "NOP", "NY": "NYK", "SA": "SAS", "UTAH": "UTA", "WSH": "WAS"}
CLUBS = dict(zip(
    ["AtlantaHawks", "BostonCeltics", "BrooklynNets", "CharlotteHornets", "ChicagoBulls", "ClevelandCavaliers", "DallasMavericks", "DenverNuggets", "DetroitPistons", "GoldenStateWarriors", "HoustonRockets", "IndianaPacers", "LAClippers", "LosAngelesLakers", "MemphisGrizzlies", "MiamiHeat", "MilwaukeeBucks", "MinnesotaTimberwolves", "NewOrleansPelicans", "NewYorkKnicks", "OklahomaCityThunder", "OrlandoMagic", "Philadelphia76ers", "PhoenixSuns", "PortlandTrailBlazers", "SacramentoKings", "SanAntonioSpurs", "TorontoRaptors", "UtahJazz", "WashingtonWizards"],
    ["ATL", "BOS", "BKN", "CHA", "CHI", "CLE", "DAL", "DEN", "DET", "GSW", "HOU", "IND", "LAC", "LAL", "MEM", "MIA", "MIL", "MIN", "NOP", "NYK", "OKC", "ORL", "PHI", "PHX", "POR", "SAC", "SAS", "TOR", "UTA", "WAS"]
))


def name_key(name, surname_first=False):
    if surname_first:
        last, first = name.split(",", 1)
        name = first + last
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower())


def boxes():
    frames, hashes = [], []
    for payload, meta in RawStore().iter_records("local_nba_injury_inputs_v1"):
        if meta["kind"] != "local_player_box_csv_export":
            continue
        frame = pd.read_csv(io.BytesIO(payload))
        frame = frame[(frame.season_type == 2) & frame.team_abbreviation.map(lambda x: ALIASES.get(x, x)).isin(CLUBS.values())].copy()
        frame = frame[frame.athlete_id.notna()].copy()
        frame["athlete_id"] = frame.athlete_id.map(lambda x: str(int(x)))
        frame["game_id"] = frame.game_id.map(str)
        frame["team"] = frame.team_abbreviation.map(lambda x: ALIASES.get(x, x))
        frame["opponent"] = frame.opponent_team_abbreviation.map(lambda x: ALIASES.get(x, x))
        frame["start"] = pd.to_datetime(frame.game_date_time, utc=True)
        frame["known"] = frame.start + pd.Timedelta(hours=48)
        frame["name_key"] = frame.athlete_display_name.map(name_key)
        # Unknown minutes with a false DNP flag remain unknown, never fabricated zero.
        frame["minutes"] = frame.minutes.where(~(frame.minutes.isna() & frame.did_not_play.eq(True)), 0)
        frames.append(frame)
        hashes.append(meta["sha256"])
    result = pd.concat(frames, ignore_index=True)
    if result.duplicated(["game_id", "athlete_id"]).any():
        raise ValueError("Duplicate player-game source rows")
    return result, hashes


def game_table(frame):
    games = []
    for game_id, group in frame.groupby("game_id", sort=False):
        home = group[group.home_away == "home"]
        away = group[group.home_away == "away"]
        if home.empty or away.empty or group.start.nunique() != 1 or home.team.nunique() != 1 or away.team.nunique() != 1:
            raise ValueError("Unqualified game/team timing")
        start = group.start.iloc[0]
        games.append({"game_id": game_id, "start": start.isoformat(), "game_date": start.tz_convert("America/New_York").date().isoformat(), "matchup": away.team.iloc[0] + "@" + home.team.iloc[0], "home": home.team.iloc[0], "away": away.team.iloc[0], "home_team_id": int(home.team_id.iloc[0]), "away_team_id": int(away.team_id.iloc[0])})
    return games


def main():
    source = json.loads((OUT / "report_inputs.json").read_text())
    frame, hashes = boxes()
    games = game_table(frame)
    lookup = {}
    for game in games:
        key = game["game_date"], game["matchup"]
        if key in lookup:
            raise ValueError("Ambiguous same-date game")
        lookup[key] = game
    admitted, excluded = [], Counter()
    for change in source["candidate_out_transitions"]:
        game = lookup.get((change["game_date"], change["matchup"]))
        if game is None:
            excluded["no_exact_game"] += 1
            continue
        club = CLUBS[change["team"]]
        if club not in (game["home"], game["away"]):
            raise ValueError("Report team is not in matched game")
        start, decision = pd.Timestamp(game["start"]), pd.Timestamp(change["assumed_available"])
        if start.tz_convert("America/New_York").strftime("%I:%M") != change["game_time_text"].replace("(ET)", ""):
            excluded["printed_game_clock_conflicts"] += 1
            continue
        if decision + pd.Timedelta(hours=1) >= start:
            excluded["no_delayed_pregame_interval"] += 1
            continue
        past = frame[(frame.known < decision) & (frame.name_key == name_key(change["name"], surname_first=True))]
        ids = past.athlete_id.unique()
        if len(ids) != 1:
            excluded["no_unique_prior_player_identity"] += 1
            continue
        admitted.append(dict(change, **game, player_id=ids[0], club=club, identity_latest_known=past.known.max().isoformat()))
    result = {"source_transitions": len(source["candidate_out_transitions"]), "matched_transitions": admitted, "matched_games": len({r["game_id"] for r in admitted}), "excluded": dict(excluded), "box_source_sha256": hashes, "unknown_minutes_rows": int(frame.minutes.isna().sum()), "scope": "Matched source candidates only; no strength model, contracts, quotes or profit result."}
    (OUT / "player_input_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ("matched_transitions", "box_source_sha256")}))


if __name__ == "__main__":
    main()
