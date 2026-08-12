"""Run short trace calibration, then the full serial/greedy/ILP matrix."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from .calibrate import calibrate


ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
DEFAULT_CASES = ROOT / "suite/cases.json"


def _run(command: list[str], env: dict[str, str], log: Path, *, check: bool = True) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w", encoding="utf-8") as stream:
        subprocess.run(command, cwd=REPO, env=env, stdout=stream, stderr=subprocess.STDOUT, check=check)


def _node(case: str, mode: str) -> str:
    return (
        "validation/runtime_tests/test_pipeline.py::test_pipeline_case["
        f"{case}__{mode}]"
    )


def _trace_short_case(case: str, root: Path, env: dict[str, str]) -> dict:
    short_root = root / "calibration" / case
    run_env = {**env, "FINAL_PIPELINE_SHORT": "1", "FINAL_PIPELINE_OUTPUT_ROOT": str(short_root)}
    _run([sys.executable, "-m", "pytest", _node(case, "serial"), "-q"], run_env, short_root / "pytest.log")
    case_dir = short_root / case / "serial"
    manifest = json.loads((case_dir / "run_manifest.json").read_text(encoding="utf-8"))
    trace_dir = case_dir / "trace"
    _run(
        [
            sys.executable,
            "-m",
            "validation.visual.analyze",
            "--case-dir",
            str(case_dir),
            "--run-dir",
            manifest["run_dir"],
            "--trace-if-missing",
            "--output-dir",
            str(case_dir / "measured"),
        ],
        run_env,
        case_dir / "trace.log",
    )
    trace = case_dir / "measured/trace/m5out/operation_trace.log"
    return calibrate(trace, case_dir / "cost_calibration.json")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--case", action="append", dest="selected")
    parser.add_argument("--run-id", default=datetime.now().strftime("%Y%m%d-%H%M%S"))
    parser.add_argument("--output-root", type=Path, default=ROOT / "results")
    parser.add_argument("--calibrate-only", action="store_true")
    parser.add_argument("--skip-calibration", action="store_true")
    parser.add_argument("--faster", type=int)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    config = json.loads(args.cases.read_text(encoding="utf-8"))
    case_specs = {item["name"]: item for item in config["cases"]}
    known = list(case_specs)
    selected = args.selected or known
    unknown = sorted(set(selected) - set(known))
    if unknown:
        raise ValueError(f"unknown cases: {unknown}")

    run_root = args.output_root.resolve() / args.run_id
    run_root.mkdir(parents=True, exist_ok=args.resume)
    env = os.environ.copy()
    calibrations = {}
    existing_manifest = run_root / "manifest.json"
    if args.resume and existing_manifest.exists():
        previous = json.loads(existing_manifest.read_text(encoding="utf-8"))
        calibrations = previous.get("calibrations", {})
    elif not args.skip_calibration:
        # One compute-heavy and one mixed-resource trace are sufficient for a short first pass.
        calibration_cases = [
            case
            for case in ("fork_join_gemm", "asymmetric_pipeline")
            if case in selected and "serial" in case_specs[case]["modes"]
        ]
        if not calibration_cases:
            calibration_cases = [
                case for case in selected if "serial" in case_specs[case]["modes"]
            ][:1]
        if not calibration_cases:
            raise ValueError(
                "calibration requires a selected case with serial mode; "
                "use --skip-calibration for planner-stress-only runs"
            )
        for case in calibration_cases:
            calibrations[case] = _trace_short_case(case, run_root, env)

    recommended = "auto"
    complexity_floor = max(int(case_specs[case].get("minimum_faster", 1)) for case in selected)
    if args.faster is not None:
        faster = args.faster
    elif args.resume and existing_manifest.exists():
        faster = previous.get("selected_ilp_faster", "auto")
    else:
        faster = "auto"
    manifest = {
        "schema_version": 1,
        "run_id": args.run_id,
        "cases": selected,
        "calibrations": calibrations,
        "recommended_ilp_faster": recommended,
        "solver_complexity_floor": complexity_floor,
        "selected_ilp_faster": faster,
    }
    (run_root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    if args.calibrate_only:
        return 0

    full_root = run_root / "full"
    run_env = {
        **env,
        "FINAL_PIPELINE_OUTPUT_ROOT": str(full_root),
        "FINAL_PIPELINE_ALLOW_FALLBACK": "0",
    }
    if faster != "auto":
        run_env["FINAL_ILP_FASTER"] = str(faster)
    else:
        run_env.pop("FINAL_ILP_FASTER", None)
    for case in selected:
        for mode in case_specs[case]["modes"]:
            case_dir = full_root / case / mode
            if args.resume and (case_dir / "summary.json").exists():
                continue
            _run(
                [sys.executable, "-m", "pytest", _node(case, mode), "-q"],
                run_env,
                full_root / case / mode / "pytest.log",
            )
            solution = case_dir / "ilp_solution.json"
            if solution.exists():
                _run(
                    [
                        sys.executable,
                        "-m",
                        "validation.visual.ilp",
                        str(solution),
                        "--output-dir",
                        str(case_dir / "planned"),
                        "--iterations",
                        "4",
                    ],
                    run_env,
                    case_dir / "planned_visual.log",
                    check=False,
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
