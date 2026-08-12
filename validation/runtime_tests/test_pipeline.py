"""Independent serial/greedy/ILP runtime validation for all final-test kernels.

Select stages with ``FINAL_PIPELINE_STAGES=2,3,4``.  The default is stage 2 so
the suite remains usable while rank-3 NPU-IR multiversion support is validated.
"""

from __future__ import annotations

import json
import os

import ml_dtypes
import numpy as np
import pytest
import tilelang.language as T
import tilelang.transform as tl_transform
from tilelang.carver.arch import driver

from validation.kernels.attn_gemm import (
    attn_gemm_prim,
    padded_seq_len,
    ref_program as attn_gemm_reference,
)
from validation.kernels.asymmetric_pipeline import (
    asymmetric_pipeline_prim,
    ref_program as asymmetric_reference,
)
from validation.kernels.block_sparse_attn_var_block_dynamic import (
    block_sparse_attn_var_block_kernel,
    make_test_inputs,
    reference as sparse_reference,
)
from validation.kernels.flash_attention import flashattn_gqa_fwd_bhsd_prim
from validation.kernels.ffn_dynamic import (
    DEFAULT_HIDDEN,
    DEFAULT_INNER_DIM,
    _make_inputs as make_ffn_inputs,
    ffn_dynamic_prim,
    ref_program as ffn_reference,
)
from validation.kernels.fork_join_gemm import (
    fork_join_gemm_prim,
    ref_program as fork_join_reference,
)
from validation.kernels.gemm_dynamic import gemm_dynamic_prim, ref_program as gemm_reference
from validation.kernels.pipeline_stress import pipeline_stress_gemm_prim
from validation.kernels.qkv_gemm import (
    qkv_gemm_prim,
    qkv_summa_gemm_prim,
    ref_program as qkv_reference,
)
from validation.kernels.sliding_window_attention import sliding_window_attention_prim
from validation.pipeline_utils import (
    OUTPUT_ROOT,
    compile_kernel,
    capture_sunsim_run,
    dump_planning_artifacts,
    pass_configs,
    write_case_summary,
    write_runtime_report,
)


try:
    import sunsim
    from sunsim._paths import resolve_gem5_paths

    resolve_gem5_paths().validate()
    GEM5_AVAILABLE = True
except Exception:
    GEM5_AVAILABLE = False

requires_gem5 = pytest.mark.skipif(
    not GEM5_AVAILABLE,
    reason="gem5 is unavailable; source the Tilelang build environment first",
)


def _selected_stages() -> tuple[int, ...]:
    stages = tuple(int(value) for value in os.environ.get("FINAL_PIPELINE_STAGES", "2").split(","))
    if not stages or any(value < 2 for value in stages):
        raise ValueError("FINAL_PIPELINE_STAGES must contain comma-separated integers >= 2")
    return stages


PIPELINE_CASES = [(name, "serial", 0) for name in (
    "gemm_dynamic", "attn_gemm", "flash_attention", "block_sparse_attention", "ffn_dynamic"
)]
PIPELINE_CASES += [
    (name, mode, stages)
    for name in (
        "gemm_dynamic", "attn_gemm", "flash_attention", "block_sparse_attention", "ffn_dynamic",
    )
    for mode in ("greedy", "ilp")
    for stages in _selected_stages()
]
PIPELINE_CASES += [
    ("fork_join_gemm", mode, stages)
    for mode, stages in (("serial", 0), ("greedy", 2), ("ilp", 2))
]
PIPELINE_CASES += [
    ("asymmetric_pipeline", mode, stages)
    for mode, stages in (("serial", 0), ("greedy", 2), ("ilp", 2))
]
PIPELINE_CASES += [
    ("gemm_deep_k", mode, 0 if mode == "serial" else 2)
    for mode in ("serial", "greedy", "ilp")
]
PIPELINE_CASES += [
    ("gemm_dual_mma", mode, stages)
    for mode, stages in (("serial", 0), ("greedy", 2), ("ilp", 3))
]
PIPELINE_CASES += [
    ("sliding_window_attention", "serial", 0),
    *(
        ("sliding_window_attention", "ilp", stages)
        for stages in _selected_stages()
    ),
]
PIPELINE_CASES += [
    (name, mode, stages)
    for name in ("qkv_gemm", "qkv_summa_gemm")
    for mode, stages in (("serial", 0), ("greedy", 2), ("ilp", 2))
]


def _case_name(mode: str, stages: int) -> str:
    return "serial" if mode == "serial" else f"{mode}_stage{stages}"


def _cycles(result) -> int:
    value = getattr(getattr(result, "stats", None), "cycles", None)
    assert value is not None and value > 0, "gem5 did not report positive cycles"
    return int(value)


def _matrix_tiles(shape, block_m, block_n):
    for row in range(0, shape[0], block_m):
        for col in range(0, shape[1], block_n):
            yield f"m{row // block_m}_n{col // block_n}", (
                slice(row, min(row + block_m, shape[0])),
                slice(col, min(col + block_n, shape[1])),
            )


def _flash_reference(q, k, v, groups, block_n):
    qf, kf, vf = (array.astype(np.float32) for array in (q, k, v))
    batch, seq_len, heads, dim = q.shape
    output = np.empty_like(qf)
    scale = np.float32(1.0 / np.sqrt(dim))
    query_index = np.arange(seq_len)[:, None]
    for batch_index in range(batch):
        for head in range(heads):
            kv_head = head // groups
            acc = np.zeros((seq_len, dim), dtype=np.float32)
            denominator = np.zeros(seq_len, dtype=np.float32)
            maximum = np.full(seq_len, -np.inf, dtype=np.float32)
            for start in range(0, seq_len, block_n):
                stop = min(start + block_n, seq_len)
                scores = qf[batch_index, :, head] @ kf[batch_index, start:stop, kv_head].T
                scores = np.where(query_index >= np.arange(start, stop)[None, :], scores, -np.inf)
                previous = maximum
                maximum = np.maximum(maximum, np.max(scores, axis=1))
                correction = np.exp((previous - maximum) * scale)
                probabilities = np.exp((scores - maximum[:, None]) * scale)
                acc *= correction[:, None]
                acc += probabilities.astype(ml_dtypes.bfloat16).astype(np.float32) @ vf[
                    batch_index, start:stop, kv_head
                ]
                denominator = denominator * correction + probabilities.sum(axis=1)
            output[batch_index, :, head] = acc / denominator[:, None]
    return output.astype(ml_dtypes.bfloat16).astype(np.float32)


def _gemm_case(mode, stages):
    # Eight K tiles exercise multiple complete steady-state pipeline windows.
    config = {"M": 128, "K": 256, "N": 128, "block_M": 32, "block_K": 32, "block_N": 32}
    kwargs = {
        "block_M": 32,
        "block_K": 32,
        "block_N": 32,
        "pipelined": mode != "serial",
        "num_stages": stages or 2,
    }
    rng = np.random.default_rng(0)
    a = rng.standard_normal((config["M"], config["K"])).astype(np.float32).astype(ml_dtypes.bfloat16)
    b = rng.standard_normal((config["K"], config["N"])).astype(np.float32).astype(ml_dtypes.bfloat16)
    expected = gemm_reference(a, b)

    def run(kernel):
        layout = sunsim.Layout.zz(block_dims=(0, 1))
        output = sunsim.Output((config["M"], config["N"]), np.float32, layout=layout)
        result = kernel(
            sunsim.Input(a, layout=layout),
            sunsim.Input(b, layout=layout),
            output,
            mesh=driver.get_sunmmio_device_mesh_config(),
            timeout=600.0,
        )
        return output.data, expected, _cycles(result), _matrix_tiles(output.data.shape, 32, 32), 2**-5, 2**-5

    return gemm_dynamic_prim, kwargs, config, run


def _pipeline_stress_gemm_case(mode, stages, *, dual_mma):
    short = os.environ.get("FINAL_PIPELINE_SHORT", "0") == "1"
    config = {
        "M": 64,
        "K": 64 if short else (2048 if not dual_mma else 768),
        "N": 64,
        "block_M": 32,
        "block_K": 32,
        "block_N": 32,
        "mma_repeats": 2 if dual_mma else 1,
    }
    kwargs = {
        "block_M": config["block_M"],
        "block_K": config["block_K"],
        "block_N": config["block_N"],
        "pipelined": mode != "serial",
        "num_stages": stages or 2,
        "mma_repeats": config["mma_repeats"],
    }
    rng = np.random.default_rng(7 if dual_mma else 6)
    a = rng.standard_normal((config["M"], config["K"])).astype(np.float32).astype(
        ml_dtypes.bfloat16
    )
    b = rng.standard_normal((config["K"], config["N"])).astype(np.float32).astype(
        ml_dtypes.bfloat16
    )
    expected = gemm_reference(a, b) * np.float32(config["mma_repeats"])

    def run(kernel):
        layout = sunsim.Layout.zz(block_dims=(0, 1))
        output = sunsim.Output((config["M"], config["N"]), np.float32, layout=layout)
        result = kernel(
            sunsim.Input(a, layout=layout),
            sunsim.Input(b, layout=layout),
            output,
            mesh=driver.get_sunmmio_device_mesh_config(),
            timeout=600.0,
        )
        return (
            output.data,
            expected,
            _cycles(result),
            _matrix_tiles(output.data.shape, 32, 32),
            2**-5,
            2**-5,
        )

    return pipeline_stress_gemm_prim, kwargs, config, run


def _fork_join_case(mode, stages):
    short = os.environ.get("FINAL_PIPELINE_SHORT", "0") == "1"
    config = {
        "M": 64,
        "K": 64 if short else 512,
        "N": 64,
        "block_M": 32,
        "block_K": 32,
        "block_N": 32,
    }
    kwargs = {
        "block_m": config["block_M"],
        "block_k": config["block_K"],
        "block_n": config["block_N"],
        "pipelined": mode != "serial",
        "num_stages": stages or 2,
    }
    rng = np.random.default_rng(9)
    arrays = [
        rng.standard_normal(shape).astype(np.float32).astype(ml_dtypes.bfloat16)
        for shape in (
            (config["M"], config["K"]),
            (config["K"], config["N"]),
            (config["K"], config["N"]),
        )
    ]
    expected = fork_join_reference(*arrays)

    def run(kernel):
        layout = sunsim.Layout.zz(block_dims=(0, 1))
        output = sunsim.Output((config["M"], config["N"]), np.float32, layout=layout)
        result = kernel(
            *(sunsim.Input(array, layout=layout) for array in arrays),
            output,
            mesh=driver.get_sunmmio_device_mesh_config(),
            timeout=900.0,
        )
        return (
            output.data,
            expected,
            _cycles(result),
            _matrix_tiles(output.data.shape, 32, 32),
            2**-5,
            2**-5,
        )

    return fork_join_gemm_prim, kwargs, config, run


def _gemm_deep_k_case(mode, stages):
    return _pipeline_stress_gemm_case(mode, stages, dual_mma=False)


def _asymmetric_pipeline_case(mode, stages):
    short = os.environ.get("FINAL_PIPELINE_SHORT", "0") == "1"
    config = {
        "K": 64 if short else 128,
        "block_m": 32,
        "block_k": 32,
        "block_n": 32,
    }
    kwargs = {
        "k": config["K"],
        "block_m": config["block_m"],
        "block_k": config["block_k"],
        "block_n": config["block_n"],
        "pipelined": mode != "serial",
        "num_stages": stages or 2,
    }
    rng = np.random.default_rng(11)
    a = rng.standard_normal((32, config["K"])).astype(np.float32).astype(ml_dtypes.bfloat16)
    b0 = rng.standard_normal((config["K"], 32)).astype(np.float32).astype(ml_dtypes.bfloat16)
    b1 = rng.standard_normal((32, 32)).astype(np.float32).astype(ml_dtypes.bfloat16)
    expected = asymmetric_reference(a, b0, b1, block_k=config["block_k"])

    def run(kernel):
        replicated = [sunsim.R(), sunsim.R()]
        layout = sunsim.Layout.zz(block_dims=(0, 1))
        output = sunsim.Output(
            expected.shape,
            np.float32,
            placement=replicated,
            layout=layout,
        )
        result = kernel(
            sunsim.Input(a, placement=replicated, layout=layout),
            sunsim.Input(b0, placement=replicated, layout=layout),
            sunsim.Input(b1, placement=replicated, layout=layout),
            output,
            mesh=driver.get_sunmmio_device_mesh_config(),
            timeout=900.0,
        )
        return (
            output.data.astype(np.float32),
            expected,
            _cycles(result),
            _matrix_tiles(expected.shape, 32, 32),
            5e-2,
            5e-2,
        )

    return asymmetric_pipeline_prim, kwargs, config, run


def _gemm_dual_mma_case(mode, stages):
    return _pipeline_stress_gemm_case(mode, stages, dual_mma=True)


def _attn_gemm_case(mode, stages):
    # 4096 creates two outer K panels; 2048 creates only one and cannot overlap.
    config = {"seq": 128, "hidden": 128, "in_dim": 4096, "block_seq": 32, "block_hidden": 32, "block_in": 32}
    kwargs = {
        **config,
        "dtype": T.bfloat16,
        "accum_dtype": T.float32,
        "pipelined": mode != "serial",
        "num_stages": stages or 2,
    }
    rng = np.random.default_rng(0)
    padded_seq = padded_seq_len(config["seq"], config["block_seq"])
    x = np.zeros((padded_seq, config["in_dim"]), dtype=ml_dtypes.bfloat16)
    x[: config["seq"]] = rng.uniform(-0.5, 0.5, (config["seq"], config["in_dim"])).astype(
        np.float32
    ).astype(ml_dtypes.bfloat16)
    weight = rng.uniform(-0.5, 0.5, (config["hidden"], config["in_dim"])).astype(np.float32).astype(
        ml_dtypes.bfloat16
    )
    expected = attn_gemm_reference(x, weight, config["seq"]).astype(np.float32)

    def run(kernel):
        placement = [sunsim.S(0), sunsim.S(1)]
        weight_placement = [sunsim.S(1), sunsim.S(0)]
        layout = sunsim.Layout.zz(block_dims=(0, 1))
        output = sunsim.Output(
            (padded_seq, config["hidden"]),
            ml_dtypes.bfloat16,
            placement=placement,
            layout=layout,
        )
        result = kernel(
            sunsim.Input(x, placement=placement, layout=layout),
            sunsim.Input(weight, placement=weight_placement, layout=sunsim.Layout.nd()),
            output,
            mesh=driver.get_sunmmio_device_mesh_config(),
            timeout=1200.0,
        )
        actual = output.data[: config["seq"]].astype(np.float32)
        return actual, expected, _cycles(result), _matrix_tiles(actual.shape, 32, 32), 2**-7, 2**-7

    return attn_gemm_prim, kwargs, config, run


def _flash_case(mode, stages):
    # Four K blocks expose causal loop extents 1, 2, 3, and 4 in one run.
    config = {"batch": 4, "heads": 4, "seq_len": 256, "dim": 64, "groups": 1, "block_M": 64, "block_N": 64}
    kwargs = {**config, "num_stages": stages or 2, "pipelined": mode != "serial"}
    rng = np.random.default_rng(0)
    shape = (
        config["batch"],
        config["seq_len"],
        config["heads"],
        config["dim"],
    )
    q = rng.uniform(-1, 1, shape).astype(np.float32).astype(ml_dtypes.bfloat16)
    k = rng.uniform(-1, 1, shape).astype(np.float32).astype(ml_dtypes.bfloat16)
    v = rng.uniform(-1, 1, shape).astype(np.float32).astype(ml_dtypes.bfloat16)
    expected = _flash_reference(q, k, v, config["groups"], config["block_N"])

    def run(kernel):
        placement = [sunsim.S(0), sunsim.S(2)]
        layout = sunsim.Layout.zz(block_dims=(1, 3))
        output = sunsim.Output(q.shape, ml_dtypes.bfloat16, placement=placement, layout=layout)
        result = kernel(
            sunsim.Input(q, placement=placement, layout=layout),
            sunsim.Input(k, placement=placement, layout=layout),
            sunsim.Input(v, placement=placement, layout=layout),
            output,
            mesh=driver.get_sunmmio_device_mesh_config(),
            timeout=1800.0,
        )
        tiles = (
            (
                f"b{b}_h{h}_q{q0 // config['block_M']}",
                (
                    b,
                    slice(q0, q0 + config["block_M"]),
                    h,
                    slice(None),
                ),
            )
            for b in range(config["batch"])
            for h in range(config["heads"])
            for q0 in range(0, config["seq_len"], config["block_M"])
        )
        return output.data.astype(np.float32), expected, _cycles(result), tiles, 8e-2, 8e-2

    return flashattn_gqa_fwd_bhsd_prim, kwargs, config, run


def _sliding_window_case(mode, stages):
    # Four key blocks exercise steady state; local/global masks differ from FlashAttention.
    config = {
        "batch": 1,
        "q_heads": 8,
        "kv_heads": 4,
        "seq_len": 256,
        "dim": 64,
        "global_window": 4,
        "local_window": 128,
        "block_M": 64,
        "block_N": 64,
    }
    kwargs = {**config, "num_stages": stages or 2, "pipelined": mode != "serial"}
    rng = np.random.default_rng(0)
    q_shape = (config["batch"], config["seq_len"], config["q_heads"], config["dim"])
    kv_shape = (config["batch"], config["seq_len"], config["kv_heads"], config["dim"])
    q = rng.uniform(-1, 1, q_shape).astype(np.float32).astype(ml_dtypes.bfloat16)
    k = rng.uniform(-1, 1, kv_shape).astype(np.float32).astype(ml_dtypes.bfloat16)
    v = rng.uniform(-1, 1, kv_shape).astype(np.float32).astype(ml_dtypes.bfloat16)
    groups = config["q_heads"] // config["kv_heads"]
    qf, kf, vf = (array.astype(np.float32) for array in (q, k, v))
    expected = np.empty(q_shape, dtype=np.float32)
    scale = np.float32(1.0 / np.sqrt(config["dim"]))
    query_index = np.arange(config["seq_len"])[:, None]
    key_index = np.arange(config["seq_len"])[None, :]
    query_block = query_index // config["block_M"]
    for batch_index in range(config["batch"]):
        for head in range(config["q_heads"]):
            kv_head = head // groups
            scores = qf[batch_index, :, head] @ kf[batch_index, :, kv_head].T
            local_mask = (query_index >= key_index) & (
                key_index > query_index - config["local_window"]
            )
            global_mask = (query_block > 0) & (key_index < config["global_window"])
            scores = np.where(local_mask | global_mask, scores, -np.inf)
            maximum = np.max(scores, axis=1)
            probabilities = np.exp((scores - maximum[:, None]) * scale)
            probabilities /= probabilities.sum(axis=1, keepdims=True)
            expected[batch_index, :, head] = (
                probabilities.astype(ml_dtypes.bfloat16).astype(np.float32)
                @ vf[batch_index, :, kv_head]
            )
    expected = expected.astype(ml_dtypes.bfloat16).astype(np.float32)

    def run(kernel):
        placement = [sunsim.S(0), sunsim.S(2)]
        layout = sunsim.Layout.zz(block_dims=(1, 3))
        output = sunsim.Output(q_shape, ml_dtypes.bfloat16, placement=placement, layout=layout)
        result = kernel(
            sunsim.Input(q, placement=placement, layout=layout),
            sunsim.Input(k, placement=placement, layout=layout),
            sunsim.Input(v, placement=placement, layout=layout),
            output,
            mesh=driver.get_sunmmio_device_mesh_config(),
            timeout=1800.0,
        )
        tiles = (
            (
                f"b{b}_h{h}_q{q0 // config['block_M']}",
                (b, slice(q0, q0 + config["block_M"]), h, slice(None)),
            )
            for b in range(config["batch"])
            for h in range(config["q_heads"])
            for q0 in range(0, config["seq_len"], config["block_M"])
        )
        return output.data.astype(np.float32), expected, _cycles(result), tiles, 8e-2, 8e-2

    return sliding_window_attention_prim, kwargs, config, run


def _sparse_case(mode, stages):
    config = {
        "heads": 1,
        "num_blocks": 193,
        "block_capacity": 256,
        "logical_block": 16,
        "compute_block": 32,
        "tile_block": 32,
        "dim": 128,
    }
    kwargs = {**config, "num_stages": stages if mode != "serial" else 0}
    sizes = [0] * config["num_blocks"]
    for block, size in ((0, 5), (1, 7), (64, 11), (128, 13), (192, 3)):
        sizes[block] = size
    edges = ((0, 0, 0), (0, 0, 64), (0, 0, 128), (0, 0, 192), (0, 1, 192))
    q, k, v, mask, block_sizes = make_test_inputs(
        heads=config["heads"],
        block_sizes=tuple(sizes),
        sparse_edges=edges,
        num_blocks=config["num_blocks"],
        block_capacity=config["block_capacity"],
        logical_block=config["logical_block"],
        compute_block=config["compute_block"],
        dim=config["dim"],
        seed=0,
    )
    expected = sparse_reference(q, k, v, mask, block_sizes, num_blocks=config["num_blocks"])

    def run(kernel):
        qkv_layout = sunsim.Layout.zz(block_dims=(2, 3))
        output = sunsim.Output(
            q.shape,
            ml_dtypes.bfloat16,
            placement=[sunsim.S(1), sunsim.S(3)],
            layout=qkv_layout,
        )
        result = kernel(
            sunsim.Input(q, placement=[sunsim.S(1), sunsim.R()], layout=qkv_layout),
            sunsim.Input(k, placement=[sunsim.R(), sunsim.S(1)], layout=qkv_layout),
            sunsim.Input(v, placement=[sunsim.R(), sunsim.S(1)], layout=qkv_layout),
            output,
            sunsim.Input(mask, placement=[sunsim.S(1), sunsim.R()], layout=sunsim.Layout.nd()),
            sunsim.Input(block_sizes, placement=[sunsim.R(), sunsim.R()], layout=sunsim.Layout.nd()),
            mesh=driver.get_sunmmio_device_mesh_config(),
            timeout=1800.0,
        )
        tiles = (
            (f"h{head}_qb{query}", (head, query, slice(None), slice(None)))
            for head in range(config["heads"])
            for query in range(config["num_blocks"])
        )
        return output.data.astype(np.float32), expected, _cycles(result), tiles, 1e-2, 2e-3

    return block_sparse_attn_var_block_kernel, kwargs, config, run


def _ffn_case(mode, stages):
    config = {
        "seq": 8,
        "hidden": DEFAULT_HIDDEN,
        "inner_dim": DEFAULT_INNER_DIM,
        "structure": "swiglu",
        "block_seq": 32,
        "block_hidden": 32,
        "block_inner": 32,
    }
    kwargs = {
        key: config[key]
        for key in ("hidden", "inner_dim", "structure", "block_seq", "block_hidden", "block_inner")
    }
    kwargs.update(pipelined=mode != "serial", num_stages=stages or 2)
    x, input_weight, down_weight = make_ffn_inputs(
        config["seq"], config["hidden"], config["inner_dim"], config["structure"], 0
    )
    expected_mid, expected = ffn_reference(
        x,
        input_weight,
        down_weight,
        structure=config["structure"],
        inner_dim=config["inner_dim"],
        block_inner=config["block_inner"],
    )

    def run(kernel):
        placement = [sunsim.S(0), sunsim.S(1)]
        layout = sunsim.Layout.zz(block_dims=(0, 1))
        mid = sunsim.Output(
            (config["seq"], config["inner_dim"]),
            ml_dtypes.bfloat16,
            placement=placement,
            layout=layout,
        )
        output = sunsim.Output(
            (config["seq"], config["hidden"]),
            np.float32,
            placement=placement,
            layout=layout,
        )
        result = kernel(
            sunsim.Input(x, placement=placement, layout=layout),
            sunsim.Input(input_weight, placement=placement, layout=layout),
            sunsim.Input(down_weight, placement=placement, layout=layout),
            mid,
            output,
            mesh=driver.get_sunmmio_device_mesh_config(),
            timeout=1800.0,
        )
        np.testing.assert_allclose(
            mid.data.astype(np.float32), expected_mid.astype(np.float32), rtol=2e-2, atol=2e-2
        )
        actual = output.data.astype(np.float32)
        return actual, expected.astype(np.float32), _cycles(result), _matrix_tiles(actual.shape, 32, 32), 2e-2, 2e-2

    return ffn_dynamic_prim, kwargs, config, run


def _qkv_case(mode, stages):
    config = {
        "batch": 16,
        "seq": 128,
        "hidden": 256,
        "q_heads": 2,
        "kv_heads": 1,
        "head_dim": 32,
        "block_m": 32,
        "block_n": 32,
        "block_k": 32,
    }
    kwargs = {**config, "pipelined": mode != "serial", "num_stages": 2}
    rng = np.random.default_rng(0)
    qkv_dim = (config["q_heads"] + 2 * config["kv_heads"]) * config["head_dim"]
    x = rng.uniform(-0.5, 0.5, (config["batch"], config["seq"], config["hidden"]))
    weight = rng.uniform(-0.5, 0.5, (qkv_dim, config["hidden"]))
    x = x.astype(np.float32).astype(ml_dtypes.bfloat16)
    weight = weight.astype(np.float32).astype(ml_dtypes.bfloat16)
    expected = qkv_reference(x, weight)

    def run(kernel):
        placement = [sunsim.S(0), sunsim.S(0)]
        layout = sunsim.Layout.zz(block_dims=(1, 2))
        output = sunsim.Output(
            (config["batch"], config["seq"], qkv_dim),
            np.float32,
            placement=placement,
            layout=layout,
        )
        result = kernel(
            sunsim.Input(x, placement=placement, layout=layout),
            sunsim.Input(weight, placement=[sunsim.R(), sunsim.R()], layout=sunsim.Layout.zz(block_dims=(0, 1))),
            output,
            mesh=driver.get_sunmmio_device_mesh_config(),
            timeout=1200.0,
        )
        tiles = (
            (f"b{b}_m{m // 32}_n{n // 32}", (b, slice(m, m + 32), slice(n, n + 32)))
            for b in range(config["batch"])
            for m in range(0, config["seq"], 32)
            for n in range(0, qkv_dim, 32)
        )
        return output.data, expected, _cycles(result), tiles, 1e-2, 1e-1

    return qkv_gemm_prim, kwargs, config, run


def _qkv_summa_case(mode, stages):
    hidden = int(os.environ.get("FINAL_SUMMA_HIDDEN", "512"))
    config = {
        "batch": 1,
        "seq": 128,
        "hidden": hidden,
        "q_heads": 2,
        "kv_heads": 1,
        "head_dim": 32,
        "block_m": 32,
        "block_n": 32,
        "block_k": 32,
    }
    kwargs = {**config, "pipelined": mode != "serial", "num_stages": 2}
    rng = np.random.default_rng(0)
    qkv_dim = (config["q_heads"] + 2 * config["kv_heads"]) * config["head_dim"]
    x = rng.uniform(-0.5, 0.5, (config["batch"], config["seq"], config["hidden"]))
    weight = rng.uniform(-0.5, 0.5, (qkv_dim, config["hidden"]))
    x = x.astype(np.float32).astype(ml_dtypes.bfloat16)
    weight = weight.astype(np.float32).astype(ml_dtypes.bfloat16)
    expected = qkv_reference(x, weight)

    def run(kernel):
        placement = [sunsim.S(1), sunsim.S(2)]
        layout = sunsim.Layout.zz(block_dims=(1, 2))
        output = sunsim.Output(expected.shape, np.float32, placement=placement, layout=layout)
        result = kernel(
            sunsim.Input(x, placement=placement, layout=layout),
            sunsim.Input(
                weight,
                placement=[sunsim.S(1), sunsim.S(0)],
                layout=sunsim.Layout.zz(block_dims=(0, 1)),
            ),
            output,
            mesh=driver.get_sunmmio_device_mesh_config(),
            timeout=1200.0,
        )
        tiles = (
            (f"b{b}_m{m // 32}_n{n // 32}", (b, slice(m, m + 32), slice(n, n + 32)))
            for b in range(config["batch"])
            for m in range(0, config["seq"], 32)
            for n in range(0, qkv_dim, 32)
        )
        return output.data, expected, _cycles(result), tiles, 1e-2, 1e-1

    return qkv_summa_gemm_prim, kwargs, config, run


CASE_BUILDERS = {
    "asymmetric_pipeline": _asymmetric_pipeline_case,
    "fork_join_gemm": _fork_join_case,
    "gemm_dynamic": _gemm_case,
    "gemm_deep_k": _gemm_deep_k_case,
    "gemm_dual_mma": _gemm_dual_mma_case,
    "attn_gemm": _attn_gemm_case,
    "flash_attention": _flash_case,
    "sliding_window_attention": _sliding_window_case,
    "block_sparse_attention": _sparse_case,
    "ffn_dynamic": _ffn_case,
    "qkv_gemm": _qkv_case,
    "qkv_summa_gemm": _qkv_summa_case,
}


@pytest.mark.parametrize(
    "kernel_name,mode,num_stages",
    PIPELINE_CASES,
    ids=[f"{name}__{_case_name(mode, stages)}" for name, mode, stages in PIPELINE_CASES],
)
@requires_gem5
def test_pipeline_case(kernel_name, mode, num_stages):
    """Build and run exactly one kernel/mode/stage combination."""
    builder, kwargs, config, run = CASE_BUILDERS[kernel_name](mode, num_stages)
    case_dir = OUTPUT_ROOT / kernel_name / _case_name(mode, num_stages)
    case_dir.mkdir(parents=True, exist_ok=True)
    (case_dir / "config.json").write_text(
        json.dumps({**config, "mode": mode, "num_stages": num_stages}, indent=2) + "\n",
        encoding="utf-8",
    )

    prim_func = builder(**kwargs)
    configs = pass_configs(mode)
    if (
        kernel_name == "qkv_summa_gemm"
        and os.environ.get("FINAL_SUMMA_DISABLE_BROADCAST_LAUNCH_BARRIER") == "1"
    ):
        configs["tl.sunmmio_disable_broadcast_launch_barrier"] = True
    if mode == "ilp":
        default_faster = (
            "200"
            if kernel_name in {"flash_attention", "sliding_window_attention"}
            else "-1"
        )
        env_name = f"FINAL_{kernel_name.upper()}_ILP_FASTER"
        configs[tl_transform.PassConfigKey.TL_SUNMMIO_FASTER] = int(
            os.environ.get(env_name, os.environ.get("FINAL_ILP_FASTER", default_faster))
        )
    dump_planning_artifacts(case_dir, prim_func, mode, configs)
    kernel = compile_kernel(case_dir, builder, kwargs, mode, configs)
    with capture_sunsim_run(case_dir, kernel_name, mode, num_stages):
        actual, expected, cycles, tiles, rtol, atol = run(kernel)
    report = write_runtime_report(
        case_dir, actual, expected, cycles, tiles, rtol=rtol, atol=atol
    )
    write_case_summary(case_dir, kernel_name, mode, num_stages, report)

    serial_outputs = OUTPUT_ROOT / kernel_name / "serial" / "runtime_outputs.npz"
    if mode != "serial" and serial_outputs.exists():
        serial = np.load(serial_outputs)["actual"]
        np.testing.assert_allclose(
            actual,
            serial,
            rtol=rtol,
            atol=atol,
            err_msg=f"pipeline differs from serial; see {case_dir}",
        )
    np.testing.assert_allclose(
        actual,
        expected,
        rtol=rtol,
        atol=atol,
        err_msg=f"see {case_dir / 'runtime_tile_report.json'}",
    )
