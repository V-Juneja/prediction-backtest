"""Bounded official-preview timing audit; no final-boxscore publication inference."""

import json
import re
from pathlib import Path

from pp.data.store import RawStore

OUT = Path("reports/kalshi/nhl_goalie_feasibility_v1")


def main():
    articles = []
    for payload, meta in RawStore().iter_records("nhl_goalie_discovery_v1"):
        body = payload.decode()
        values = {}
        for key in ("datePublished", "dateModified"):
            found = sorted(set(re.findall(r'"' + key + r'"\s*:\s*"([^"]+)"', body)))
            if len(found) != 1:
                raise ValueError("Ambiguous article publication metadata")
            values[key] = found[0]
        articles.append(dict(values, source_sha256=meta["sha256"], url=meta["url"], original_body_vintage_certified=False))
    if len(articles) != 2:
        raise ValueError("Fixed two-preview discovery sample required")
    result = {"scope": "Two official NHL projected-lineup previews; not a historical announcement panel", "articles": articles, "verified_before_after_change_sequences": 0, "profit_per_trade": None}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audit.json").write_text(json.dumps(result, indent=2) + "\n")
    (OUT / "REPORT.md").write_text(
        "# NHL goalie-change source feasibility (#61)\n\n"
        "Two official NHL projected-lineup articles were preserved with source hashes: [Seattle–Anaheim, December 4, 2026](https://www.nhl.com/news/seattle-kraken-anaheim-ducks-game-preview-december-4-2026) and [Dallas–Vancouver, December 5, 2026](https://www.nhl.com/news/dallas-stars-vancouver-canucks-game-preview-december-5-2026). Their embedded publication timestamps are 19:12 UTC and 19:40:53.611 UTC respectively. The first also has a later modification timestamp; neither provides the full prior body/version sequence.\n\n"
        "The pages mix projected or expected selections with declarative starter language. A goalie replacing another during an earlier completed game is not a pregame starter-change announcement for the next game. A final boxscore identifies participation, not when a changed assignment became public.\n\n"
        "No verified sequence of an earlier confirmed starter and a later confirmed replacement was established from these two pages. Publication metadata alone does not prove the current text existed at the original time. A version archive or contemporaneous receipts, named goalie identities, prior-fitted goalie/team strengths, exact game rules and delayed Kalshi quotes are still required. #61 remains unsupported. This bounded source check is not evidence that such historical data cannot exist elsewhere; profit is unavailable, not zero.\n"
    )
    print(json.dumps({"articles": len(articles), "verified_change_sequences": 0}))


if __name__ == "__main__":
    main()
