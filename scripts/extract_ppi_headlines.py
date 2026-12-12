"""Supplement ambiguous printed indices with dated official BLS headline text."""

import hashlib
import json
import re
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from scripts.extract_ppi_vintages import DATA as BASE_DATA

ROOT = BASE_DATA.parent
DATA = Path("data/derived/ppi_model_v2/vintages.json")
VERBS = {
    "rose": 1,
    "increased": 1,
    "advanced": 1,
    "edged up": 1,
    "fell": -1,
    "decreased": -1,
    "declined": -1,
    "edged down": -1,
    "was unchanged": 0,
}


def parse(text, expected):
    clean = re.sub(r"(?m)^L\d+:\s*", "", text)
    clean = " ".join(clean.split())
    heading = re.search(r"PRODUCER PRICE INDEXES\s*-\s*([A-Z]+) (20\d{2})", clean)
    if (
        not heading
        or datetime.strptime(heading[1] + " " + heading[2], "%B %Y").strftime("%Y-%m")
        != expected["target"]
    ):
        raise ValueError("BLS target month mismatch")
    date = re.search(r"8:30 a\.m\. \(E[DS]?T\),? [A-Za-z]+, ([A-Za-z]+,? \d{1,2}, 20\d{2})", clean)
    if (
        not date
        or datetime.strptime(re.sub(r"([A-Za-z]+),", lambda match: match[1], date[1]), "%B %d, %Y")
        .date()
        .isoformat()
        != expected["vintage"]
    ):
        raise ValueError("BLS embargo date mismatch")
    match = re.search(
        r"The Producer Price Index for final demand (was unchanged|edged up|edged down|rose|increased|advanced|fell|decreased|declined) (?:(\d+(?:\.\d+)?) percent )?in ([A-Za-z]+), seasonally adjusted",
        clean,
    )
    if (
        not match
        or datetime.strptime(match[3] + " " + heading[2], "%B %Y").strftime("%Y-%m")
        != expected["target"]
    ):
        raise ValueError("Missing exact monthly headline statement")
    sign = VERBS[match[1]]
    if (sign == 0) != (match[2] is None):
        raise ValueError("Unexpected headline value")
    return str(Decimal(match[2] or "0.0") * sign)


def main():
    plan = json.loads(Path("reports/kalshi/ppi_model_v1/headline_retrieval_plan.json").read_text())
    expected = {r["url"]: r for r in plan}
    docs, files = {}, {}
    for path in sorted(ROOT.glob("bls_web_batch_*.txt")):
        text = path.read_text()
        files[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
        starts = list(
            re.finditer(
                r"(?m)^[^\n]+ \((https://www.bls.gov/news.release/archives/ppi_\d{8}\.htm)\)\n",
                text,
            )
        )
        for i, match in enumerate(starts):
            url = match[1]
            if url not in expected or url in docs:
                raise ValueError("Unexpected/duplicate BLS source")
            body = text[match.start() : starts[i + 1].start() if i + 1 < len(starts) else len(text)]
            docs[url] = {
                "headline": parse(body, expected[url]),
                "url": url,
                "tool_text_sha256": hashlib.sha256(body.encode()).hexdigest(),
                "batch_path": str(path),
            }
    if set(docs) != set(expected):
        raise ValueError("Missing BLS first-release source")
    data = json.loads(BASE_DATA.read_text())
    augmented = 0
    for release in data["first_releases"]["PPIFIS"]:
        if not release["change"] or release["change"]["headline"] is not None:
            continue
        row = next(r for r in plan if r["target"] == release["target"])
        source = docs[row["url"]]
        label = Decimal(source["headline"])
        low, high = Decimal(release["change"]["low"]), Decimal(release["change"]["high"])
        if label + Decimal(".05") < low or label - Decimal(".05") > high:
            raise ValueError("Official headline/index bounds conflict")
        release["change"]["headline"] = str(label)
        release["headline_source"] = source
        augmented += 1
    data["official_headline_supplement"] = {
        "records": augmented,
        "batch_sha256": files,
        "retrieval": "Web tool rendered publisher release excerpts, not original HTTP bytes; exact embargo date, target month and statement parsed; original next-midnight availability unchanged",
    }
    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps(data, indent=2) + "\n")
    print(
        json.dumps(
            {
                "augmented": augmented,
                "total_certified_headline_labels": sum(
                    r["change"] is not None and r["change"]["headline"] is not None
                    for r in data["first_releases"]["PPIFIS"]
                ),
            }
        )
    )


if __name__ == "__main__":
    main()
