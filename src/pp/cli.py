"""Command-line entry point."""

import argparse

from pp.hardware import detect, write_markdown


def main() -> int:
    parser = argparse.ArgumentParser(prog="pp")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("hardware", help="Detect hardware and write docs/HARDWARE.md")
    fetch = commands.add_parser(
        "fetch", help="Fetch permitted public API data into immutable raw storage"
    )
    fetch.add_argument("--source", choices=("polymarket", "manifold", "kalshi"), required=True)
    fetch.add_argument("--max-pages", type=int, default=1)
    fetch.add_argument("--max-contracts", type=int, default=100, help="Contract limit (Kalshi: per market page)")
    fetch.add_argument("--series", default="KXNBAGAME", help="Kalshi series ticker")
    fetch.add_argument("--market-pages", type=int, default=1, help="Kalshi market pages to collect")
    fetch.add_argument("--candles-only", action="store_true", help="Skip Kalshi trade pages")
    fetch.add_argument("--kalshi-written-permission", action="store_true", help="Confirm permission for this research and data collection")
    build = commands.add_parser("build", help="Build canonical tables and as-of snapshots offline")
    source = build.add_mutually_exclusive_group(required=True)
    source.add_argument("--source", choices=("polymarket", "manifold"))
    source.add_argument("--synthetic", action="store_true")
    build.add_argument("--seed", type=int, default=0)
    build.add_argument("--n-contracts", type=int, default=2000)
    f3 = commands.add_parser("f3-score", help="Precompute optional local raw logit scores")
    f3.add_argument("--model", default="Qwen/Qwen2.5-0.5B-Instruct")
    f3.add_argument("--limit", type=int, default=100)
    f3.add_argument("--input", default="data/derived/snapshots.parquet")
    registration = commands.add_parser("register", help="Pre-register an immutable spec hash")
    registration.add_argument("spec", nargs="?")
    registration.add_argument("--all", action="store_true")
    run = commands.add_parser("run", help="Run a pre-registered development trial")
    run.add_argument("id")
    run.add_argument("--data", required=True)
    run.add_argument("--stage", choices=("screen", "full"), default="screen")
    run_all = commands.add_parser("run-all", help="Screen then run survivors in a process pool")
    run_all.add_argument("--data", required=True)
    run_all.add_argument("--workers", type=int)
    run_all.add_argument("--label", default=None)
    finalize = commands.add_parser("finalize", help="Combine survivors and adjust all full trials")
    finalize.add_argument("--data", required=True)
    finalize.add_argument("--round", required=True)
    finalize.add_argument("--label", default=None)
    report = commands.add_parser("report", help="Generate development reports from trial archives")
    report.add_argument("--data", required=True)
    export = commands.add_parser("export-preds", help="Export verified prediction archives")
    export.add_argument("--data", required=True)
    export.add_argument("--out")
    verify = commands.add_parser("verify", help="Verify metrics with an independent stdlib script")
    verify.add_argument("--data", required=True)
    commands.add_parser("backtest", help="not implemented yet")
    args = parser.parse_args()
    if args.command == "verify":
        import subprocess
        import sys
        from pathlib import Path

        script = Path(__file__).resolve().parents[2] / "scripts/verify_independent.py"
        return subprocess.run([sys.executable, "-I", str(script), "--data", args.data],
                              check=False).returncode
    if args.command == "export-preds":
        from pp.export import export_predictions
        print(export_predictions(args.data, args.out))
        return 0
    if args.command == "report":
        from pp.report import build_report
        print(build_report(args.data))
        return 0
    if args.command in {"register", "run", "run-all", "finalize"}:
        return _experiment_command(args)
    if args.command == "f3-score":
        from pp.forecasters.base import ForecasterUnavailable
        from pp.forecasters.f3_local import precompute
        try:
            scores = precompute(args.input, args.model, args.limit)
        except (ForecasterUnavailable, ValueError, OSError):
            print("f3-score: unavailable; see docs/MODELS.md and docs/BLOCKED.md")
            return 2
        print(f"Cached {len(scores)} local raw scores")
        return 0
    if args.command in {"fetch", "build"}:
        return _data_command(args)
    if args.command != "hardware":
        print(f"{args.command}: not implemented yet")
        return 2
    info = detect()
    write_markdown(info)
    ram = info["ram_bytes"]
    ram_text = f"{ram / 1024**3:.2f} GiB" if ram is not None else "unknown RAM"
    print(f"{info['cpu_brand']}; {info['physical_cores']} physical cores; {ram_text}")
    print(f"GPU: {info['gpu']}; wrote docs/HARDWARE.md")
    return 0


def _experiment_command(args):
    import json
    from pathlib import Path

    from pp.experiments import ExperimentRunner

    runner = ExperimentRunner(trial_label=getattr(args, "label", None))
    try:
        if args.command == "register":
            if args.all == bool(args.spec):
                raise ValueError("provide one spec path or --all")
            paths = sorted(runner.specs_dir.glob("*.toml")) if args.all else [Path(args.spec)]
            results = [runner.register(path) for path in paths]
            print(f"Registered {len(results)} specs")
            return 0
        if args.command == "run":
            results = [runner.run(args.id, args.data, args.stage)]
        elif args.command == "run-all":
            results = runner.run_all(args.data, args.workers)
        else:
            results = runner.finalize(args.data, args.round)
        for result in results:
            print(json.dumps({k: result[k] for k in ("id", "stage", "status", "metrics",
                                                     "verdict") if k in result}, sort_keys=True))
        return int(any(r["status"] == "error" for r in results))
    except (ValueError, KeyError, OSError) as exc:
        print(f"{args.command}: {exc}")
        return 2


def _data_command(args):
    import json

    import pandas as pd
    import requests

    from pp.config import load_config
    from pp.data.build import build_snapshots, write_derived
    from pp.data.schema import price_frame
    from pp.data.sources import kalshi, manifold, polymarket
    from pp.data.store import RawStore
    from pp.data.synthetic import make_synthetic

    store = RawStore()
    try:
        if args.command == "fetch":
            if args.max_pages < 1 or args.max_contracts < 1:
                raise ValueError("page/contract limits must be positive")
            if args.source == "polymarket":
                polymarket.fetch_markets(store, args.max_pages)
            elif args.source == "kalshi":
                if not args.kalshi_written_permission:
                    raise ValueError("Kalshi collection requires confirmed written permission or licensed export")
                result = kalshi.fetch_sample(store, series=args.series, market_limit=args.max_contracts, trade_pages=args.max_pages, market_pages=args.market_pages, candles_only=args.candles_only)
                print(json.dumps(result, indent=2))
            else:
                markets = manifold.fetch_markets(store, args.max_pages, args.max_contracts)
                retained = manifold.parse_markets([markets])
                for cid in retained.contract_id:
                    manifold.fetch_bets(store, cid.split(":", 1)[1], args.max_pages)
                print(
                    f"Fetched {len(markets)} markets; requested bets for {len(retained)} resolutions"
                )
            return 0
        hashes = []
        if args.synthetic:
            params = {
                "source": "synthetic",
                "seed": args.seed,
                "n_contracts": args.n_contracts,
                "flb_slope": 0.7,
                "noise": 0.3,
                "n_categories": 4,
                "start": "2024-01-01",
                "months": 24,
            }
            markets, prices = make_synthetic(n_contracts=args.n_contracts, seed=args.seed)
        else:
            records = list(store.iter_records(args.source))
            hashes = [meta["sha256"] for _, meta in records]
            if not records:
                raise ValueError("no raw records available for source")
            params = {"source": args.source}
            if args.source == "manifold":
                markets = manifold.parse_markets(
                    [payload for payload, meta in records if meta["url"].endswith("/markets")]
                )
                prices = manifold.parse_prices(
                    [payload for payload, meta in records if meta["url"].endswith("/bets")]
                )
            else:
                markets = polymarket.parse_markets(
                    [payload for payload, meta in records if meta["url"].endswith("/markets")]
                )
                parts = [
                    polymarket.parse_prices(json.loads(payload), meta["contract_id"])
                    for payload, meta in records
                    if "/prices-history" in meta["url"]
                ]
                prices = pd.concat(parts, ignore_index=True) if parts else price_frame([])
            markets = markets.sort_values("contract_id").reset_index(drop=True)
            prices = (
                prices.sort_values(["contract_id", "ts"])
                .drop_duplicates(["contract_id", "ts"], keep="last")
                .reset_index(drop=True)
            )
        snapshot_params = load_config()["snapshots"]
        params.update(snapshot_params)
        snapshots = build_snapshots(
            markets,
            prices,
            horizons_hours=snapshot_params["horizons_hours"],
            max_staleness_hours=snapshot_params["max_staleness_hours"],
        )
        for name, table in (("markets", markets), ("prices", prices), ("snapshots", snapshots)):
            entry = write_derived(table, name, hashes, build_params=params)
            print(f"{name}: {len(table)} rows; sha256={entry['sha256']}")
        return 0
    except (ValueError, PermissionError, RuntimeError, requests.RequestException) as exc:
        print(f"{args.command}: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
