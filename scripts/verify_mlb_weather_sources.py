"""Independent raw membership, weather units, delayed labels and query windows."""

import csv
import io
import json
import math
from collections import defaultdict

from pp.data.store import RawStore
from scripts.extract_mlb_weather_inputs import OUT, utc


def main():
    inputs = json.loads((OUT / "source_inputs.json").read_text())
    audit = json.loads((OUT / "contract_audit.json").read_text())
    games, forecast = defaultdict(list), {}
    for payload, meta in RawStore().iter_records("mlb_weather_inputs_v1"):
        if meta["kind"] == "official_season_schedule":
            for day in json.loads(payload)["dates"]:
                for game in day["games"]:
                    games[meta["sha256"], game["gamePk"]].append(game)
        elif meta["kind"] == "issued_mos_month":
            for row in csv.DictReader(io.StringIO(payload.decode())):
                forecast[meta["sha256"], utc(row["runtime"]), utc(row["ftime"])] = row
    for row in inputs["elo_label_candidates"]:
        originals = games[row["source_schedule_sha256"], row["game_pk"]]
        matched = [g for g in originals if utc(g["gameDate"]) == utc(row["start"]) and g["status"]["abstractGameState"] == "Final"]
        assert matched
        for game in matched:
            assert row["home_team"] == game["teams"]["home"]["team"]["id"]
            assert row["away_team"] == game["teams"]["away"]["team"]["id"]
            assert row["home_win"] == int(game["teams"]["home"]["score"] > game["teams"]["away"]["score"])
        anchor = max(utc(v).timestamp() for g in originals for k, v in g.items() if k in ("gameDate", "resumeDate", "rescheduleDate") and v)
        assert utc(row["label_available"]).timestamp() == anchor + 172800
    for row in inputs["weather_rows"]:
        runtime, valid = utc(row["runtime"]), utc(row["forecast_valid"])
        original = forecast[row["source_forecast_sha256"], runtime, valid]
        assert original["station"] == "KMDW" and original["model"] == "GFS"
        decision = utc(row["decision"]).timestamp()
        assert runtime.timestamp() == 43200 * math.floor((decision - 21600) / 43200)
        assert valid.timestamp() == 10800 * math.ceil(utc(row["start"]).timestamp() / 10800)
        speed, direction = float(original["wsp"]) / 10, float(original["wdr"]) * math.pi / 180
        expected = [(float(original["tmp"]) - 70) / 10, (float(original["dpt"]) - 50) / 10, -speed * math.cos(direction), -speed * math.sin(direction)]
        assert all(abs(a - b) < 1e-12 for a, b in zip(expected, row["weather"]))
    windows = {}
    for _, meta in RawStore().iter_records("kalshi_mlb_weather_candles_v1"):
        if meta.get("kind") == "candles":
            windows[meta["ticker"]] = meta["params"]
    for row in audit["admitted"]:
        assert windows[row["ticker"]] == {"period_interval": 60, "start_ts": int(utc(row["decision"]).timestamp()) + 3600, "end_ts": int(utc(row["start"]).timestamp()) - 1}
    result = {"status": "passed", "raw_label_memberships": len(inputs["elo_label_candidates"]), "raw_forecast_memberships": len(inputs["weather_rows"]), "fixed_quote_windows": len(audit["admitted"]), "limitations": "Verifies preserved bytes and arithmetic, not original forecast delivery or historical schedule publication times."}
    (OUT / "source_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
