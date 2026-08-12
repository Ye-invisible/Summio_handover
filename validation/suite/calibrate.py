"""Derive cost-model evidence and an ILP scaling factor from gem5 traces."""

from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

from validation.visual.gem5_trace import parse_trace


def calibrate(trace: Path, output: Path, *, clock_ticks: int = 1000) -> dict:
    parsed = parse_trace(trace, core=0, clock_ticks=clock_ticks)
    groups = defaultdict(list)
    for event in parsed.get("engine_events", []):
        duration = float(event.get("duration_cycles", 0))
        if duration > 0:
            resource = str(
                event.get("resource")
                or event.get("kind")
                or event.get("fu_name", "unknown")
            )
            transfer_bytes = event.get("trans_len")
            signature = (
                f"{resource}:bytes={int(transfer_bytes)}"
                if transfer_bytes not in (None, "")
                else resource
            )
            groups[signature].append(duration)
    if not groups:
        raise RuntimeError(f"no completed engine events in {trace}")

    commands = {}
    for name, durations in sorted(groups.items()):
        commands[name] = {
            "count": len(durations),
            "min_cycles": min(durations),
            "median_cycles": statistics.median(durations),
            "max_cycles": max(durations),
        }
    longest = max(item["median_cycles"] for item in commands.values())
    payload = {
        "schema_version": 2,
        "trace": str(trace.resolve()),
        "commands": commands,
        "longest_median_cost": longest,
        "recommended_ilp_faster": "auto",
        "rule": (
            "Preserve per-resource measured costs and use the compiler's "
            "resource-aware auto scaling."
        ),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--clock-ticks", type=int, default=1000)
    args = parser.parse_args()
    payload = calibrate(args.trace, args.output, clock_ticks=args.clock_ticks)
    print(payload["recommended_ilp_faster"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
