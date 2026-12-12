"""Audit one fixed day's time-coded feeds; never infer publication from final data."""

import json
import argparse
from datetime import datetime, timezone
from pathlib import Path

from pp.data.store import RawStore

OUT = Path("reports/kalshi/mlb_pitcher_feasibility_v1")


def stamp(value):
    return datetime.strptime(value, "%Y%m%d_%H%M%S").replace(tzinfo=timezone.utc)


def pregame(feed, requested, scheduled):
    observed = stamp(feed["metaData"]["timeStamp"])
    if observed > stamp(requested) or stamp(requested) >= scheduled:
        return False
    if feed["gameData"]["status"]["codedGameState"] != "P":
        return False
    plays = feed.get("liveData", {}).get("plays", {}).get("allPlays", [])
    return not any(
        play.get("about", {}).get("isComplete")
        or any(event.get("isPitch") for event in play.get("playEvents", []))
        for play in plays
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--week", action="store_true")
    args = parser.parse_args()
    audit(args.week)


def audit(week=False):
    source = "mlb_pitcher_week_discovery_v1" if week else "mlb_pitcher_discovery_v1"
    out = OUT.with_name("mlb_pitcher_week_feasibility_v1") if week else OUT
    records = list(RawStore().iter_records(source))
    schedules = [(json.loads(p), m) for p, m in records if m["kind"] == "official_schedule"]
    expected = {f"2026-08-{day:02d}" for day in range(10, 17)} if week else {"2026-08-11"}
    if len(schedules) != len(expected) or {m["params"]["date"] for _, m in schedules} != expected:
        raise ValueError("Frozen discovery dates required")
    schedule = {"dates": [day for value, _ in schedules for day in value["dates"]]}
    times = {m["game_pk"]: json.loads(p) for p, m in records if m["kind"] == "official_feed_timestamps"}
    feeds = {(m["game_pk"], m["timecode"]): (json.loads(p), m) for p, m in records if m["kind"] == "official_feed_snapshot"}
    games = []
    for day in schedule["dates"]:
        for game in day["games"]:
            pk = game["gamePk"]
            start = datetime.fromisoformat(game["gameDate"].replace("Z", "+00:00"))
            requested = sorted(t for t in times[pk] if stamp(t) < start)
            states, excluded, missing = [], [], []
            for timecode in requested:
                if (pk, timecode) not in feeds:
                    missing.append(timecode)
                    continue
                feed, meta = feeds[pk, timecode]
                if feed["gamePk"] != pk:
                    raise ValueError("Game identity mismatch")
                if not pregame(feed, timecode, start):
                    excluded.append(timecode)
                    continue
                pitchers = feed["gameData"].get("probablePitchers", {})
                info = feed["gameData"].get("gameInfo", {})
                states.append({"requested": timecode, "observed": feed["metaData"]["timeStamp"], "pitchers": {side: pitchers.get(side, {}).get("id") for side in ("away", "home")}, "positive_game_duration": info.get("gameDurationMinutes", 0) > 0, "positive_attendance": info.get("attendance", 0) > 0, "source_sha256": meta["sha256"]})
            changes = []
            for before, after in zip(states, states[1:]):
                for side in ("away", "home"):
                    a, b = before["pitchers"][side], after["pitchers"][side]
                    if a is not None and b is not None and a != b:
                        changes.append({"side": side, "before": a, "after": b, "timecode": after["observed"]})
            earliest_lead = (start - stamp(min(times[pk]))).total_seconds() / 3600 if times[pk] else None
            games.append({"game_pk": pk, "scheduled_start": game["gameDate"], "earliest_archive_lead_hours": earliest_lead, "states": states, "excluded": excluded, "missing": missing, "probable_pitcher_changes": changes})
    result = {"complete": not any(g["missing"] for g in games), "games": games, "qualified_states": sum(len(g["states"]) for g in games), "observed_changes": sum(len(g["probable_pitcher_changes"]) for g in games), "profit_per_trade": None, "source_sha256": sorted({m["sha256"] for _, m in records})}
    result["pregame_status_states_with_positive_game_duration"] = sum(s["positive_game_duration"] for g in games for s in g["states"])
    result["whole_response_asof_certified"] = False
    out.mkdir(parents=True, exist_ok=True)
    (out / "audit.json").write_text(json.dumps(result, indent=2) + "\n")
    cohort = "August 10–16, 2026" if week else "August 11, 2026"
    leads = [g["earliest_archive_lead_hours"] for g in games if g["earliest_archive_lead_hours"] is not None]
    (out / "REPORT.md").write_text(
        "# MLB pitcher-change source feasibility (#60)\n\n"
        f"Fixed {cohort} discovery cohort: {len(games)} games, {result['qualified_states']} qualified pregame states, {result['observed_changes']} observed nonmissing probable-pitcher ID transitions. Collection complete: {result['complete']}. Requested pre-start archive versions are inventoried with explicit missing lists; final feeds are excluded.\n\n"
        "Historical time-coded responses preserve pregame states. Warmup can have abstract state Live while coded state remains P; incomplete advisory placeholders are allowed, actual pitches or completed plate appearances are excluded. Returned state time must not exceed requested time.\n\n"
        f"However, {result['pregame_status_states_with_positive_game_duration']} pregame-status responses already contain positive gameDurationMinutes in gameData.gameInfo. Therefore the complete response is not certified as an as-of historical snapshot. Status/play chronology alone does not validate the vintage of probablePitchers, weather, attendance, seasonStats or other embedded fields. The observed ID-transition count is an archive diagnostic, not a certified public-information signal count.\n\n"
        f"First retained archive versions occur {min(leads):.2f} to {max(leads):.2f} hours before the retrospective scheduled start. Changes before that archive boundary cannot be observed from these versions.\n\n"
        "This is source discovery, not a strategy backtest. Probable pitcher assignments do not certify an officially confirmed starter change. Earliest retained state can be only a few hours before the game. Original response receipt latency, later historical corrections, earlier assignments, prior-fitted pitcher/bullpen probabilities, exact Kalshi rules and executable entry quotes remain unverified. The schedule is a retrospective cohort locator, not an as-of signal. No profit or trade count is inferred. Strategy #60 remains unsupported.\n"
    )
    print(json.dumps({k: v for k, v in result.items() if k not in ("games", "source_sha256")}))


if __name__ == "__main__":
    main()
