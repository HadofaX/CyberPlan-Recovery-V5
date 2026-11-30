"""Command-line entry point for the offline experiment grids."""

import argparse
from pathlib import Path

from .export import export_bundle
from .runner import run_all


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run HadofaX Sentinel offline experiments")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("results") / "phase06_07",
        help="output directory for manifest, traces, and CSV files",
    )
    args = parser.parse_args(argv)
    bundle = run_all()
    paths = export_bundle(bundle, args.output)
    print(f"primary_runs={len(bundle.primary)}")
    print(f"ablation_runs={len(bundle.ablations)}")
    print(f"comparison_runs={len(bundle.comparisons)}")
    for name, path in paths.items():
        print(f"{name}={path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
