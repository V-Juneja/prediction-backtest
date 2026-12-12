"""Read pre-election captured economic forecasts and earlier ex ante forecasts."""

import hashlib
import html
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from pp.data.store import RawStore

ROOT = Path("data/derived/poll_fundamentals_v1")


def captured_rows(payload, capture):
    text = html.unescape(re.sub(r"<[^>]+>", " ", payload.decode("utf-8-sig")))
    parts = text.split("Biden Not Running")
    if len(parts) != 2:
        raise ValueError("Ambiguous captured non-incumbent table")
    table = parts[1].split("VP is", 1)[0]
    pattern = r"([A-Z][a-z]+ \d{1,2}, 20\d{2})\s+(-?\d+\.\d+)\s+(\d+\.\d+)\s+(\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)"
    rows = []
    captured = datetime.strptime(capture, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    for day, growth, inflation, good, share, house in re.findall(pattern, table):
        published = datetime.strptime(day, "%B %d, %Y").date()
        if published > captured.date() or not 0 < float(share) < 100:
            raise ValueError("Future or invalid captured forecast")
        rows.append(
            {
                "prediction_date": published.isoformat(),
                "growth": float(growth),
                "inflation": float(inflation),
                "good_quarters": int(good),
                "democratic_two_party_share": float(share),
                "house_share": float(house),
                "capture": capture,
                "available": int(captured.timestamp()) + 3600,
            }
        )
    if not rows or len({r["prediction_date"] for r in rows}) != len(rows):
        raise ValueError("Missing or duplicate captured predictions")
    return rows


def ex_ante_rows(text):
    table = text.split("Ex Ante and Ex Post Predictions", 1)[1].split("On-Term House Equation", 1)[
        0
    ]
    pattern = r"(?m)^(19\d{2}|20\d{2})\s+(\d+\.\d+)\s+(\d+\.\d+)\s+(-?\d+\.\d+)\s+(\d+\.\d+)\s+(-?\d+\.\d+)\s+[^\n]+$"
    rows = []
    for year, actual, prediction, error, post, post_error in re.findall(pattern, table):
        if abs(float(prediction) - float(actual) - float(error)) > 0.11:
            raise ValueError("Ex ante source error identity conflict")
        rows.append(
            {
                "cycle": int(year),
                "actual_share_rounded": float(actual),
                "forecast_share": float(prediction),
                "error_forecast_minus_actual": float(error),
            }
        )
    if [r["cycle"] for r in rows] != list(range(1980, 2021, 4)):
        raise ValueError("Incomplete prior ex ante presidential forecast table")
    return rows


def main():
    captures, pdfs = [], []
    for payload, meta in RawStore().iter_records("fair_election_fundamentals_v1"):
        if meta.get("kind") == "archived_publisher_forecast":
            rows = captured_rows(payload, meta["capture"])
            captures.append({"rows": rows, "raw_sha256": meta["sha256"], "url": meta["url"]})
        if meta.get("dataset") == "model2022":
            pdfs.append(meta["sha256"])
    bridge = json.loads((ROOT / "fair2022_text.json").read_text())
    if pdfs != [bridge["pdf_sha256"]] or len(captures) != 2:
        raise ValueError("Source bridge/capture membership mismatch")
    result = {
        "captures": captures,
        "historical_ex_ante": ex_ante_rows(bridge["text"]),
        "historical_pdf_sha256": bridge["pdf_sha256"],
        "text_bridge_sha256": hashlib.sha256(
            (ROOT / "fair2022_text.json").read_bytes()
        ).hexdigest(),
        "scope": "Historical final ex ante forecasts reported in 2022; 2024 availability conservatively begins at archived capture plus one hour, not claimed earlier page dates",
    }
    (ROOT / "fundamentals.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {"captures": len(captures), "prior_elections": len(result["historical_ex_ante"])}
        )
    )


if __name__ == "__main__":
    main()
