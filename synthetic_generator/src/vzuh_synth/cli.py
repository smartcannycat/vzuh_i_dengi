"""CLI entrypoint for Vzhuh-Market synthetic data generator."""

from __future__ import annotations

import argparse
from pathlib import Path

from vzuh_synth.config import CONFIGS_DIR, WEATHER_PARQUET_PATH
from vzuh_synth.pipeline import run_scenario
from vzuh_synth.validator import validate_all
from vzuh_synth.weather import fetch_and_cache_weather


def main() -> None:
    parser = argparse.ArgumentParser(description="Vzhuh-Market 3-year synthetic dataset pipeline.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("fetch-weather", help="Fetch and cache Open-Meteo Vladivostok 2024-2026 weather.")
    gen_p = sub.add_parser("generate", help="Generate synthetic datasets.")
    gen_p.add_argument("--config", type=Path, default=None, help="Single YAML config path (default: all 3).")
    sub.add_parser("validate", help="Run 6-gate fidelity validation on base, weak, strong.")
    sub.add_parser("all", help="Fetch weather (if missing), generate all 3 scenarios, and validate.")

    args = parser.parse_args()

    if args.cmd == "fetch-weather":
        df = fetch_and_cache_weather()
        print(f"Cached {df.height} weather rows.")
    elif args.cmd == "generate":
        configs = (
            [args.config]
            if args.config
            else [CONFIGS_DIR / f"dgp_{s}.yaml" for s in ("base", "weak", "strong")]
        )
        for cfg_path in configs:
            run_scenario(cfg_path)
    elif args.cmd == "validate":
        if not validate_all():
            raise SystemExit(1)
    elif args.cmd == "all":
        if not WEATHER_PARQUET_PATH.exists():
            df = fetch_and_cache_weather()
            print(f"Cached {df.height} weather rows.")
        for s in ("base", "weak", "strong"):
            run_scenario(CONFIGS_DIR / f"dgp_{s}.yaml")
        if not validate_all():
            raise SystemExit(1)


if __name__ == "__main__":
    main()
