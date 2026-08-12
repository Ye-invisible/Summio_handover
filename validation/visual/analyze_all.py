"""Generate measured gem5 visuals for every final-test mode."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

RUN_RE = re.compile(r"sunsim_run_\d+")


def _stats_cycles(path: Path) -> int | None:
    values = {}
    for line in path.read_text(errors="replace").splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[0] in {"simTicks", "system.clk_domain.clock"}:
            values[fields[0]] = int(fields[1])
    if len(values) != 2 or values["simTicks"] % values["system.clk_domain.clock"]:
        return None
    return values["simTicks"] // values["system.clk_domain.clock"]

def discover_cases(
    pipeline_root: Path, build_root: Path, excluded_kernels: set[str] | None = None
) -> list[tuple[str, str, Path, Path]]:
    excluded_kernels = excluded_kernels or set()
    discovered = []
    for manifest_path in pipeline_root.glob("*/*/run_manifest.json"):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest["kernel"] in excluded_kernels:
            continue
        case_dir = manifest_path.parent
        run_dir = Path(manifest["run_dir"])
        if not run_dir.is_absolute():
            run_dir = (build_root / run_dir).resolve()
        stats = run_dir / "gem5/m5out/stats.txt"
        if not stats.exists():
            raise RuntimeError(f"manifest run is incomplete: {manifest_path}: {stats}")
        discovered.append(
            (manifest["kernel"], manifest["requested_mode"], case_dir, run_dir)
        )
    if discovered:
        return sorted(discovered, key=lambda item: (item[0], item[1]))

    runs_by_cycles: dict[int, list[Path]] = {}
    for run_dir in build_root.glob("sunsim_run_*"):
        if not RUN_RE.fullmatch(run_dir.name):
            continue
        stats = run_dir / "gem5/m5out/stats.txt"
        cycles = _stats_cycles(stats) if stats.exists() else None
        if cycles is not None:
            runs_by_cycles.setdefault(cycles, []).append(run_dir)
    for runs in runs_by_cycles.values():
        runs.sort(key=lambda run: (run / "gem5/m5out/stats.txt").stat().st_mtime)

    for summary_path in pipeline_root.glob("*/*/summary.json"):
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        if summary["kernel"] in excluded_kernels:
            continue
        candidates = runs_by_cycles.get(int(summary["cycles"]), [])
        if not candidates:
            raise RuntimeError(
                f"No completed run matches {summary_path} cycles={summary['cycles']}"
            )
        discovered.append(
            (summary["kernel"], summary["mode"], summary_path.parent, candidates[-1])
        )
    return sorted(discovered, key=lambda item: (item[0], item[1]))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pipeline-root", type=Path, required=True)
    parser.add_argument("--build-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--max-operations", type=int, default=30)
    parser.add_argument("--num-iterations", type=int, default=4)
    parser.add_argument("--exclude-kernel", action="append", default=[])
    args = parser.parse_args()

    pipeline_root = args.pipeline_root.resolve()
    build_root = args.build_root.resolve()
    output_root = args.output_root.resolve()
    excluded_kernels = set(args.exclude_kernel)
    cases = discover_cases(pipeline_root, build_root, excluded_kernels)
    expected = 12 - 3 * len(excluded_kernels)
    if len(cases) != expected:
        raise RuntimeError(f"Expected {expected} final-test cases, discovered {len(cases)}")
    for index, (kernel, mode, case_dir, run_dir) in enumerate(cases, 1):
        output_dir = output_root / f"{kernel}_{mode}"
        print(f"[{index}/{len(cases)}] {kernel} {mode} ({run_dir.name})", flush=True)
        subprocess.run(
            [
                sys.executable, "-m", "validation.visual.analyze",
                "--case-dir", str(case_dir),
                "--run-dir", str(run_dir),
                "--trace-if-missing",
                "--max-operations", str(args.max_operations),
                "--num-iterations", str(args.num_iterations),
                "--output-dir", str(output_dir),
            ],
            check=True,
        )
    print(f"All measured visuals: {output_root}")


if __name__ == "__main__":
    main()
