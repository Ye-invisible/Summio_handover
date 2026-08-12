"""Planning/injection-only regression coverage for final-test kernels."""

from __future__ import annotations

import json
import sys
import types

import pytest

try:
    import sunsim  # noqa: F401
except ImportError:
    sys.modules["sunsim"] = types.ModuleType("sunsim")

from validation.pipeline_utils import (
    OUTPUT_ROOT,
    dump_planning_artifacts,
    pass_configs,
)
from validation.runtime_tests.test_pipeline import CASE_BUILDERS


PASS_CASES = [
    (kernel_name, mode, 2)
    for kernel_name in (
        "gemm_dynamic",
        "attn_gemm",
        "flash_attention",
        "block_sparse_attention",
        "ffn_dynamic",
    )
    for mode in ("greedy", "ilp")
] + [("asymmetric_pipeline", "greedy", 2)]


@pytest.mark.parametrize(
    "kernel_name,mode,num_stages",
    PASS_CASES,
    ids=[f"{kernel_name}__{mode}_stage{stages}" for kernel_name, mode, stages in PASS_CASES],
)
def test_pipeline_planning_and_injection(kernel_name, mode, num_stages):
    builder, kwargs, _config, _run = CASE_BUILDERS[kernel_name](mode, num_stages)
    case_dir = OUTPUT_ROOT.with_name("out_pipeline_pass") / kernel_name / f"{mode}_stage{num_stages}"
    prim_func = builder(**kwargs)
    was_pipelined = dump_planning_artifacts(
        case_dir, prim_func, mode, pass_configs(mode)
    )

    assert (case_dir / "02_final_injected_ir.py").is_file()
    if kernel_name in (
        "attn_gemm",
        "gemm_dynamic",
        "flash_attention",
        "ffn_dynamic",
        "asymmetric_pipeline",
    ):
        assert was_pipelined
        annotations_path = case_dir / "01a_pipeline_annotations.json"
        assert annotations_path.is_file()
        annotations = json.loads(annotations_path.read_text())
        versioned = {buffer["name"] for buffer in annotations["versioned_buffers"]}
        if kernel_name == "asymmetric_pipeline":
            assert "resident_b1" not in versioned
        if kernel_name == "flash_attention":
            assert versioned.isdisjoint(
                {"scores_max", "scores_max_prev", "logsum", "acc_o"}
            )
    else:
        assert not was_pipelined
        assert (case_dir / "pipeline_skipped.json").is_file()
