"""Summarize correctness, cycles, speedup, and planning time for pipeline runs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def summarize(root: Path) -> list[dict]:
    rows = []
    for summary_path in sorted(root.glob("*/*/summary.json")):
        row = json.loads(summary_path.read_text())
        metrics = summary_path.with_name("planning_metrics.json")
        row["planning_seconds"] = (
            json.loads(metrics.read_text()).get("planning_seconds") if metrics.exists() else None
        )
        row["case_dir"] = str(summary_path.parent)
        rows.append(row)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "results" / "pipeline",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = summarize(args.root)
    output = args.output or args.root / "performance_summary.json"
    output.write_text(json.dumps(rows, indent=2) + "\n")
    print(output)


if __name__ == "__main__":
    main()
