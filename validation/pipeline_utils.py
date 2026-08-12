"""Shared compilation, artifact, and runtime-report helpers for pipeline tests."""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import tilelang
import tilelang.transform as tl_transform
from testing.python.sunmmio.common.compile_pipeline import LowerAndLegalize_sunmmio_test
from tilelang import tvm
from tilelang.utils.target import determine_target


OUTPUT_ROOT = Path(
    os.environ.get(
        "FINAL_PIPELINE_OUTPUT_ROOT",
        Path(__file__).resolve().parents[1] / "results" / "pipeline",
    )
)
REPO_ROOT = Path(__file__).resolve().parents[2]
RUN_RE = re.compile(r"sunsim_run_\d+")


def pass_configs(mode: str) -> dict:
    if mode == "serial":
        return {}
    configs = {
        tl_transform.PassConfigKey.TL_SUNMMIO_PIPELINE_MODE: mode,
        tl_transform.PassConfigKey.TL_SUNMMIO_FASTER: 10 if mode == "greedy" else -1,
        tl_transform.PassConfigKey.TL_SUNMMIO_ILP_STAGE_SHRINK: False,
        tl_transform.PassConfigKey.TL_SUNMMIO_ILP_MULTIVERSION_LIFETIME_PRUNING: True,
    }
    if mode == "ilp" and "FINAL_ILP_MODEL_TC_BLOCKING_ISSUE" in os.environ:
        value = os.environ["FINAL_ILP_MODEL_TC_BLOCKING_ISSUE"].strip().lower()
        if value not in {"0", "1", "false", "true"}:
            raise ValueError(
                "FINAL_ILP_MODEL_TC_BLOCKING_ISSUE must be 0, 1, false, or true"
            )
        configs[tl_transform.PassConfigKey.TL_SUNMMIO_ILP_MODEL_TC_BLOCKING_ISSUE] = (
            value in {"1", "true"}
        )
    return configs


def _sunsim_run_snapshot(build_root: Path) -> dict[Path, int]:
    snapshot = {}
    if not build_root.exists():
        return snapshot
    for run_dir in build_root.glob("sunsim_run_*"):
        if not RUN_RE.fullmatch(run_dir.name):
            continue
        stats = run_dir / "gem5/m5out/stats.txt"
        if stats.exists():
            snapshot[run_dir.resolve()] = stats.stat().st_mtime_ns
    return snapshot


@contextmanager
def capture_sunsim_run(case_dir: Path, kernel: str, mode: str, stages: int):
    """Record the unique gem5 run created or updated by one test case."""
    # Output roots are intentionally relocatable (for example results/<run-id>).
    # Sunsim runs always live under the repository build tree unless explicitly
    # overridden, so deriving this path from OUTPUT_ROOT is incorrect.
    default_root = REPO_ROOT / "build"
    build_root = Path(os.environ.get("SUNSIM_RUN_ROOT", default_root)).resolve()
    before = _sunsim_run_snapshot(build_root)
    yield
    after = _sunsim_run_snapshot(build_root)
    changed = sorted(
        run_dir
        for run_dir, mtime in after.items()
        if run_dir not in before or before[run_dir] != mtime
    )
    if len(changed) != 1:
        raise RuntimeError(
            f"expected exactly one sunsim run for {kernel} {mode}, found {changed}"
        )
    fallback_path = case_dir / "pipeline_compile_fallback.json"
    fallback = (
        json.loads(fallback_path.read_text(encoding="utf-8"))
        if fallback_path.exists()
        else None
    )
    payload = {
        "case_id": f"{kernel}__{'serial' if mode == 'serial' else f'{mode}_stage{stages}'}",
        "kernel": kernel,
        "requested_mode": mode,
        "effective_mode": "serial" if mode == "serial" or fallback else mode,
        "num_stages": stages if mode != "serial" else 0,
        "pipeline_applied": mode != "serial" and fallback is None,
        "case_dir": str(case_dir.resolve()),
        "run_dir": str(changed[0]),
        "stats": str(changed[0] / "gem5/m5out/stats.txt"),
    }
    (case_dir / "run_manifest.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )


def write_ir(path: Path, mod) -> None:
    path.write_text(mod.script(show_meta=True).strip() + "\n", encoding="utf-8")


def _jsonable(value):
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, tvm.tir.Buffer):
        return {"name": value.name, "shape": [str(item) for item in value.shape]}
    if hasattr(value, "value"):
        return int(value.value)
    if hasattr(value, "items"):
        return {getattr(key, "name", str(key)): _jsonable(item) for key, item in value.items()}
    if hasattr(value, "__iter__"):
        return [_jsonable(item) for item in value]
    return str(value)


def pipeline_annotations(stmt):
    found = None

    def visit(node):
        nonlocal found
        if found is not None or node is None:
            return
        if isinstance(node, tvm.tir.For):
            if "prologue_orders" in node.annotations:
                found = node.annotations
            else:
                visit(node.body)
        elif isinstance(node, tvm.tir.BlockRealize):
            visit(node.block.body)
        elif isinstance(node, tvm.tir.Block):
            visit(node.body)
        elif isinstance(node, tvm.tir.SeqStmt):
            for child in node.seq:
                visit(child)
        elif isinstance(node, tvm.tir.IfThenElse):
            visit(node.then_case)
            visit(node.else_case)
        elif isinstance(node, (tvm.tir.LetStmt, tvm.tir.AttrStmt)):
            visit(node.body)

    visit(stmt)
    return found


@contextmanager
def _ilp_artifact_environment(case_dir: Path, mode: str):
    names = ("TL_SUNMMIO_ILP_PROBLEM_JSON", "TL_SUNMMIO_ILP_SOLUTION_JSON")
    old = {name: os.environ.get(name) for name in names}
    if mode == "ilp":
        os.environ[names[0]] = str(case_dir / "ilp_problem.json")
        os.environ[names[1]] = str(case_dir / "ilp_solution.json")
    try:
        yield
    finally:
        for name, value in old.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


@contextmanager
def _working_directory(path: Path):
    previous = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(previous)


def dump_planning_artifacts(case_dir: Path, prim_func, mode: str, configs: dict) -> bool:
    case_dir = case_dir.resolve()
    case_dir.mkdir(parents=True, exist_ok=True)
    for stale_name in (
        "01a_pipeline_annotations.json",
        "ilp_problem.json",
        "ilp_solution.json",
        "pipeline_skipped.json",
    ):
        (case_dir / stale_name).unlink(missing_ok=True)
    target = determine_target("Sunmmio", return_object=True)
    prim_func = prim_func.with_attr("global_symbol", "main")
    with tvm.target.Target(target):
        mod = LowerAndLegalize_sunmmio_test(tvm.IRModule.from_expr(prim_func), target)
        mod = tilelang.transform.IfStmtBinding()(mod)
        write_ir(case_dir / "00_before_pipeline_ir.py", mod)
        if mode == "serial":
            write_ir(case_dir / "02_final_injected_ir.py", mod)
            return False

        planning_start = time.perf_counter()
        with _ilp_artifact_environment(case_dir, mode):
            with tvm.transform.PassContext(opt_level=3, config=configs):
                if mode == "greedy":
                    for log_name in ("prologue.log", "body.log", "epilogue.log", "body_graph.log"):
                        (case_dir / log_name).unlink(missing_ok=True)
                    with _working_directory(case_dir):
                        planned = tilelang.transform.SunmmioPipelinePlanning(debug=True)(mod)
                    injected = tilelang.transform.InjectSunmmioPipeline()(planned)
                else:
                    planned = tilelang.transform.SunmmioPipelinePlanningILP(debug=False)(mod)
                    injected = tilelang.transform.InjectSunmmioPipelineILP()(planned)
        planning_seconds = time.perf_counter() - planning_start
        (case_dir / "planning_metrics.json").write_text(
            json.dumps({"mode": mode, "planning_seconds": planning_seconds}, indent=2) + "\n",
            encoding="utf-8",
        )

        write_ir(case_dir / "01_after_pipeline_planning_ir.py", planned)
        annotations = pipeline_annotations(planned["main"].body)
        if annotations is None:
            write_ir(case_dir / "02_final_injected_ir.py", injected)
            (case_dir / "pipeline_skipped.json").write_text(
                json.dumps(
                    {
                        "mode": mode,
                        "reason": "planner left the unsupported or dynamic loop sequential",
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            return False
        (case_dir / "01a_pipeline_annotations.json").write_text(
            json.dumps(_jsonable(annotations), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        write_ir(case_dir / "02_final_injected_ir.py", injected)
        return True


def validate_pipeline_artifacts(case_dir: Path) -> dict:
    """Validate command coverage and the exported ILP schedule contract."""
    case_dir = Path(case_dir)
    annotations = json.loads((case_dir / "01a_pipeline_annotations.json").read_text())
    order_keys = ("prologue_orders", "body_orders", "epilogue_orders")
    orders = [item for key in order_keys for item in annotations.get(key, [])]
    parsed = [tuple(int(value) for value in item.split("-", 1)) for item in orders]
    errors = []
    if len(parsed) != len(set(parsed)):
        errors.append("duplicate iteration-command order")

    result = {"ok": not errors, "errors": errors, "order_count": len(parsed)}
    problem_path = case_dir / "ilp_problem.json"
    solution_path = case_dir / "ilp_solution.json"
    if problem_path.exists() and solution_path.exists():
        problem = json.loads(problem_path.read_text())
        solution = json.loads(solution_path.read_text())
        command_ids = set(range(int(problem["N"])))
        covered_ids = {command for _iteration, command in parsed}
        if covered_ids != command_ids:
            errors.append(
                f"command coverage mismatch: expected={sorted(command_ids)} got={sorted(covered_ids)}"
            )
        node_ids = {int(node) for node in solution.get("nodes", {})}
        if node_ids != command_ids:
            errors.append("ILP solution node coverage mismatch")
        verify = solution.get("verify", {})
        if not verify.get("ok", False):
            errors.extend(verify.get("errors", ["ILP verifier rejected solution"]))
        flows_by_buffer = {}
        for flow in problem.get("flows", []):
            flows_by_buffer.setdefault(flow.get("buffer_name"), []).append(flow)
        result["multi_flow_buffers"] = sorted(
            name for name, flows in flows_by_buffer.items() if name and len(flows) >= 2
        )
        result["solution_verify"] = verify
    result["errors"] = errors
    result["ok"] = not errors
    (case_dir / "artifact_validation.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    return result


def compile_kernel(
    case_dir: Path,
    builder,
    builder_kwargs: dict,
    mode: str,
    pass_config: dict | None = None,
):
    """Compile one builder and preserve the exact NPU-IR inputs and outputs."""
    from tilelang.jit.adapter.sunmmio.libgen import SunmmioLibraryGenerator

    fallback_path = case_dir / "pipeline_compile_fallback.json"
    fallback_path.unlink(missing_ok=True)

    def build(pass_config):
        @tilelang.jit(
            target="sunmmio",
            execution_backend="sunmmio_sunsim",
            pass_configs=pass_config,
        )
        def factory():
            return builder(**builder_kwargs)

        return factory()

    original_dump_mlir = SunmmioLibraryGenerator._dump_mlir
    original_dump_tir = SunmmioLibraryGenerator._dump_device_tir

    active_mode = mode

    def dump_mlir(generator, path):
        original_dump_mlir(generator, path)
        filename = (
            "03_pre_npuir.mlir"
            if active_mode == "serial"
            else "03_failed_pipeline_pre_npuir.mlir"
        )
        (case_dir / filename).write_text(generator.mlir_source, encoding="utf-8")

    def dump_tir(generator, path):
        result = original_dump_tir(generator, path)
        if generator.device_tir_source.strip():
            (case_dir / "02b_pre_npuir_device.tir").write_text(
                generator.device_tir_source, encoding="utf-8"
            )
        return result

    SunmmioLibraryGenerator._dump_mlir = dump_mlir
    SunmmioLibraryGenerator._dump_device_tir = dump_tir
    try:
        with _ilp_artifact_environment(case_dir, mode):
            try:
                kernel = build(pass_config if pass_config is not None else pass_configs(mode))
                if mode != "serial":
                    pipeline_mlir = case_dir / "03_failed_pipeline_pre_npuir.mlir"
                    if pipeline_mlir.exists():
                        shutil.copy2(pipeline_mlir, case_dir / "03_pre_npuir.mlir")
            except Exception as error:
                if mode == "serial":
                    raise
                allow_fallback = os.environ.get(
                    "FINAL_PIPELINE_ALLOW_FALLBACK", "1"
                ).strip().lower() in {"1", "true"}
                if not allow_fallback:
                    raise RuntimeError(
                        f"{mode} backend compile failed and fallback is disabled"
                    ) from error
                fallback_path.write_text(
                    json.dumps(
                        {
                            "pipeline_applied": False,
                            "requested_mode": mode,
                            "fallback_mode": "serial",
                            "stage": "backend_compile",
                            "reason": "pipeline_compile_failed",
                            "detail": str(error),
                            "failed_mlir": "03_failed_pipeline_pre_npuir.mlir",
                        },
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )
                active_mode = "serial"
                kernel = build({})
    finally:
        SunmmioLibraryGenerator._dump_mlir = original_dump_mlir
        SunmmioLibraryGenerator._dump_device_tir = original_dump_tir

    artifact = kernel.adapter.lib_generator.artifact
    shutil.copy2(artifact.mlir_path, case_dir / "03_final_npuir.mlir")
    shutil.copy2(artifact.llvm_ir_path, case_dir / "04_final_npuir_llvm.ll")
    return kernel


def write_runtime_report(
    case_dir: Path,
    actual: np.ndarray,
    expected: np.ndarray,
    cycles: int,
    tile_slices,
    *,
    rtol: float,
    atol: float,
) -> dict:
    actual_f32 = actual.astype(np.float32)
    expected_f32 = expected.astype(np.float32)
    tiles = []
    for label, slices in tile_slices:
        actual_tile = actual_f32[slices]
        expected_tile = expected_f32[slices]
        diff = np.abs(actual_tile - expected_tile)
        tiles.append(
            {
                "tile": label,
                "max_abs": float(diff.max(initial=0.0)),
                "mean_abs": float(diff.mean()) if diff.size else 0.0,
                "mismatched": int(
                    np.count_nonzero(~np.isclose(actual_tile, expected_tile, rtol=rtol, atol=atol))
                ),
            }
        )
    diff = np.abs(actual_f32 - expected_f32)
    report = {
        "cycles": int(cycles),
        "max_abs": float(diff.max(initial=0.0)),
        "mean_abs": float(diff.mean()) if diff.size else 0.0,
        "mismatched": int(
            np.count_nonzero(~np.isclose(actual_f32, expected_f32, rtol=rtol, atol=atol))
        ),
        "tiles": tiles,
    }
    (case_dir / "runtime_tile_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    np.savez_compressed(case_dir / "runtime_outputs.npz", actual=actual, expected=expected)
    return report


def write_case_summary(case_dir: Path, kernel_name: str, mode: str, stages: int, report: dict) -> None:
    baseline_path = OUTPUT_ROOT / kernel_name / "serial" / "runtime_tile_report.json"
    baseline_cycles = None
    if baseline_path.exists() and mode != "serial":
        baseline_cycles = json.loads(baseline_path.read_text(encoding="utf-8"))["cycles"]
    fallback_path = case_dir / "pipeline_compile_fallback.json"
    fallback = json.loads(fallback_path.read_text(encoding="utf-8")) if fallback_path.exists() else None
    payload = {
        "kernel": kernel_name,
        "mode": mode,
        "num_stages": stages if mode != "serial" else 0,
        "pipeline_applied": mode != "serial" and fallback is None,
        "effective_mode": "serial" if mode == "serial" or fallback is not None else mode,
        "fallback": fallback,
        "cycles": report["cycles"],
        "serial_cycles": baseline_cycles,
        "speedup_vs_serial": (
            baseline_cycles / report["cycles"] if baseline_cycles is not None else None
        ),
        "max_abs": report["max_abs"],
        "mismatched": report["mismatched"],
    }
    (case_dir / "summary.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )
