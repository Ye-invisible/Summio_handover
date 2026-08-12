"""Sample 06 - general GELU/SwiGLU FFN on Sunmmio A4E.

The kernel implements the common transformer FFN path for both prefill and
decode. ``seq`` is dynamic, while the model dimensions and FFN structure are
compile-time specializations:

    GELU:    Y = gelu_tanh(X @ WIn) @ WDown
    SwiGLU:  Y = (silu(Gate) * Up) @ WDown

For SwiGLU, ``WIn`` contains gate/up rows in 32-channel tile-interleaved order,
so one projection GEMM produces a local gate/up pair without cross-mesh
redistribution. Use :func:`pack_swiglu_weights` to build that representation.

The activated intermediate is explicitly quantized to bf16 and materialized as
a mesh-sharded workspace. This keeps the dynamic-sequence boundary legal in the
current Sunmmio compilation pipeline and makes the two GEMM stages reusable.
"""

import argparse

import ml_dtypes
import numpy as np
import torch

import tilelang
import tilelang.language as T
from tilelang.carver.arch import driver
from tilelang.layout import make_zz_layout

import sunsim


DEFAULT_HIDDEN = 3584
DEFAULT_INNER_DIM = 1280
DEFAULT_MAX_SEQ = 512
SUPPORTED_STRUCTURES = ("gelu", "swiglu")


def gelu_tanh_reference(x: np.ndarray) -> np.ndarray:
    """Independent host definition of the standard tanh GELU approximation."""
    x = np.asarray(x, dtype=np.float32)
    scale = np.float32(np.sqrt(np.float32(2.0) / np.float32(np.pi)))
    cubic = x * x * x
    return (
        np.float32(0.5)
        * x
        * (np.float32(1.0) + np.tanh(scale * (x + np.float32(0.044715) * cubic)))
    ).astype(np.float32)


def gelu_exact_reference(x: np.ndarray) -> np.ndarray:
    """Host-only exact GELU used to bound approximation error."""
    tensor = torch.from_numpy(np.asarray(x, dtype=np.float32))
    return torch.nn.functional.gelu(tensor, approximate="none").numpy()


def _stable_sigmoid_reference(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    exp_neg_abs = np.exp(-np.abs(x)).astype(np.float32)
    denominator = np.float32(1.0) + exp_neg_abs
    return np.where(
        x >= np.float32(0.0),
        np.float32(1.0) / denominator,
        exp_neg_abs / denominator,
    ).astype(np.float32)


def pack_swiglu_weights(
    gate_weight: np.ndarray,
    up_weight: np.ndarray,
    *,
    block_inner: int = 32,
) -> np.ndarray:
    """Pack ``[hidden, inner]`` gate/up weights by 32-channel output tiles.

    The packed order is ``gate[0:32], up[0:32], gate[32:64], up[32:64], ...``.
    Keeping both halves of each activation tile together ensures that a mesh
    column owns matching gate/up values after the packed projection GEMM.
    """
    gate_weight = np.asarray(gate_weight)
    up_weight = np.asarray(up_weight)
    if gate_weight.ndim != 2 or up_weight.ndim != 2:
        raise ValueError("gate_weight and up_weight must be rank-2")
    if gate_weight.shape != up_weight.shape:
        raise ValueError(
            f"gate_weight and up_weight must have the same shape, got "
            f"{gate_weight.shape} and {up_weight.shape}"
        )
    hidden, inner_dim = gate_weight.shape
    if inner_dim % block_inner != 0:
        raise ValueError(f"inner_dim={inner_dim} must be divisible by block_inner={block_inner}")

    gate_blocks = gate_weight.reshape(hidden, inner_dim // block_inner, block_inner)
    up_blocks = up_weight.reshape(hidden, inner_dim // block_inner, block_inner)
    packed = np.stack((gate_blocks, up_blocks), axis=2)
    return np.ascontiguousarray(packed.reshape(hidden, 2 * inner_dim))


def unpack_swiglu_weights(
    packed_weight: np.ndarray,
    *,
    inner_dim: int,
    block_inner: int = 32,
) -> tuple[np.ndarray, np.ndarray]:
    """Inverse of :func:`pack_swiglu_weights`, primarily for validation."""
    packed_weight = np.asarray(packed_weight)
    if packed_weight.ndim != 2:
        raise ValueError("packed_weight must be rank-2")
    if packed_weight.shape[1] != 2 * inner_dim:
        raise ValueError(
            f"expected packed_weight second dimension {2 * inner_dim}, got {packed_weight.shape[1]}"
        )
    if inner_dim % block_inner != 0:
        raise ValueError(f"inner_dim={inner_dim} must be divisible by block_inner={block_inner}")

    hidden = packed_weight.shape[0]
    blocks = packed_weight.reshape(hidden, inner_dim // block_inner, 2, block_inner)
    gate_weight = np.ascontiguousarray(blocks[:, :, 0].reshape(hidden, inner_dim))
    up_weight = np.ascontiguousarray(blocks[:, :, 1].reshape(hidden, inner_dim))
    return gate_weight, up_weight


def ref_program(
    x: np.ndarray,
    input_weight: np.ndarray,
    down_weight: np.ndarray,
    *,
    structure: str,
    inner_dim: int,
    block_inner: int = 32,
) -> tuple[np.ndarray, np.ndarray]:
    """Reference FFN with fp32 accumulation and explicit bf16 activation staging."""
    x = np.asarray(x)
    input_weight = np.asarray(input_weight)
    down_weight = np.asarray(down_weight)
    if x.ndim != 2 or input_weight.ndim != 2 or down_weight.ndim != 2:
        raise ValueError("x and weights must be rank-2")

    seq, hidden = x.shape
    projection_dim = inner_dim * (2 if structure == "swiglu" else 1)
    if input_weight.shape != (hidden, projection_dim):
        raise ValueError(
            f"expected input_weight shape {(hidden, projection_dim)}, got {input_weight.shape}"
        )
    if down_weight.shape != (inner_dim, hidden):
        raise ValueError(f"expected down_weight shape {(inner_dim, hidden)}, got {down_weight.shape}")

    projection = x.astype(np.float32) @ input_weight.astype(np.float32)
    if structure == "swiglu":
        if inner_dim % block_inner != 0:
            raise ValueError(f"inner_dim={inner_dim} must be divisible by block_inner={block_inner}")
        blocked = projection.reshape(seq, inner_dim // block_inner, 2, block_inner)
        gate = blocked[:, :, 0, :].reshape(seq, inner_dim)
        up = blocked[:, :, 1, :].reshape(seq, inner_dim)
        activation = gate * _stable_sigmoid_reference(gate) * up
    else:
        activation = gelu_tanh_reference(projection)

    activation_quantized = activation.astype(ml_dtypes.bfloat16)
    output = activation_quantized.astype(np.float32) @ down_weight.astype(np.float32)
    output = output.astype(np.float32)
    return activation_quantized, output


def ffn_dynamic_prim(
    hidden=DEFAULT_HIDDEN,
    inner_dim=DEFAULT_INNER_DIM,
    *,
    structure="swiglu",
    block_seq=32,
    block_hidden=32,
    block_inner=32,
    pipelined=False,
    num_stages=2,
):
    """Build a dynamic-sequence GELU or packed-SwiGLU FFN kernel."""
    hidden = int(hidden)
    inner_dim = int(inner_dim)
    projection_factor = 2 if structure == "swiglu" else 1
    block_projection = block_inner * projection_factor

    seq = T.dynamic("seq")
    projection_dim = projection_factor * inner_dim
    x_shape = (seq, hidden)
    input_weight_shape = (hidden, projection_dim)
    down_weight_shape = (inner_dim, hidden)
    mid_shape = (seq, inner_dim)
    y_shape = (seq, hidden)

    activation_policy = T.MeshShardingPolicy(y=0, x=1)
    weight_policy = T.MeshShardingPolicy(y=0, x=1)

    x_layout = make_zz_layout(x_shape)
    input_weight_layout = make_zz_layout(input_weight_shape)
    down_weight_layout = make_zz_layout(down_weight_shape)
    mid_layout = make_zz_layout(mid_shape)
    y_layout = make_zz_layout(y_shape)

    @T.prim_func
    def main(
        X: T.MeshTensor(x_shape, activation_policy, T.bfloat16, layout=x_layout),
        WIn: T.MeshTensor(input_weight_shape, weight_policy, T.bfloat16, layout=input_weight_layout),
        WDown: T.MeshTensor(down_weight_shape, weight_policy, T.bfloat16, layout=down_weight_layout),
        Mid: T.MeshTensor(mid_shape, activation_policy, T.bfloat16, layout=mid_layout),
        Y: T.MeshTensor(y_shape, activation_policy, T.float32, layout=y_layout),
    ):
        with T.Kernel(T.mesh_ncores()):
            x_local = T.alloc_shared((block_seq, block_hidden), T.bfloat16, scope="shared.rsram")
            input_weight_local = T.alloc_shared((block_hidden, block_projection), T.bfloat16, scope="shared.rsram")
            x_shared = T.alloc_shared((block_seq, block_hidden * T.mesh_ncols()), T.bfloat16)
            input_weight_shared = T.alloc_shared((block_hidden * T.mesh_nrows(), block_projection), T.bfloat16)
            projection_result = T.alloc_shared((block_seq, block_projection), T.float32, scope="shared.rsram")
            activation_result = T.alloc_shared((block_seq, block_inner), T.float32, scope="shared.rsram")
            activation_tile = T.alloc_shared((block_seq, block_inner), T.bfloat16, scope="shared.rsram")
            activation_local = T.alloc_shared((block_seq, block_inner), T.bfloat16, scope="shared.rsram")
            down_weight_local = T.alloc_shared((block_inner, block_hidden), T.bfloat16, scope="shared.rsram")
            activation_shared = T.alloc_shared((block_seq, block_inner * T.mesh_ncols()), T.bfloat16)
            down_weight_shared = T.alloc_shared((block_inner * T.mesh_nrows(), block_hidden), T.bfloat16)
            output_result = T.alloc_shared((block_seq, block_hidden), T.float32, scope="shared.rsram")

            local_seq = X.local_shape[0]
            hidden_blocks = T.ceildiv(X.local_shape[1], block_hidden)
            inner_blocks = T.ceildiv(Mid.local_shape[1], block_inner)
            for bm in T.serial(T.ceildiv(local_seq, block_seq)):
                for bn in T.serial(inner_blocks):
                    T.clear(projection_result)
                    for bk in T.Pipelined(
                        hidden_blocks, num_stages=num_stages if pipelined else 0
                    ):
                        T.copy(X[bm * block_seq : (bm + 1) * block_seq, bk * block_hidden : (bk + 1) * block_hidden], x_local)
                        T.copy(WIn[bk * block_hidden : (bk + 1) * block_hidden, bn * block_projection : (bn + 1) * block_projection], input_weight_local)
                        T.comm.all_gather(x_local, x_shared, direction="horizontal", axis=-1)
                        T.comm.all_gather(input_weight_local, input_weight_shared, direction="vertical", axis=0)
                        T.gemm(x_shared, input_weight_shared, projection_result)

                    if structure == "swiglu":
                        for i, j in T.Tiles([block_seq, block_inner], parallel=True):
                            gate = projection_result[i, j]
                            up = projection_result[i, j + block_inner]
                            sigmoid = T.float32(1.0) / (T.float32(1.0) + T.exp(-gate))
                            activation_result[i, j] = gate * sigmoid * up
                    else:
                        for i, j in T.Tiles([block_seq, block_inner], parallel=True):
                            value = projection_result[i, j]
                            q = T.float32(1.5957691216057308) * (value + T.float32(0.044715) * value * value * value)
                            sigmoid_input = T.min(T.max(q, T.float32(-20.0)), T.float32(20.0))
                            sigmoid = T.float32(1.0) / (T.float32(1.0) + T.exp(-sigmoid_input))
                            activation_result[i, j] = value * sigmoid

                    for i, j in T.Tiles([block_seq, block_inner], parallel=True):
                        activation_tile[i, j] = T.Cast(T.bfloat16, activation_result[i, j])

                    T.copy(activation_tile, Mid[bm * block_seq : (bm + 1) * block_seq, bn * block_inner : (bn + 1) * block_inner])

                for bh in T.serial(hidden_blocks):
                    T.clear(output_result)
                    for bn in T.Pipelined(
                        inner_blocks, num_stages=num_stages if pipelined else 0
                    ):
                        T.copy(Mid[bm * block_seq : (bm + 1) * block_seq, bn * block_inner : (bn + 1) * block_inner], activation_local)
                        T.copy(WDown[bn * block_inner : (bn + 1) * block_inner, bh * block_hidden : (bh + 1) * block_hidden], down_weight_local)
                        T.comm.all_gather(activation_local, activation_shared, direction="horizontal", axis=-1)
                        T.comm.all_gather(down_weight_local, down_weight_shared, direction="vertical", axis=0)
                        T.gemm(activation_shared, down_weight_shared, output_result)

                    T.copy(output_result, Y[bm * block_seq : (bm + 1) * block_seq, bh * block_hidden : (bh + 1) * block_hidden])

    return main


@tilelang.jit(target="sunmmio", execution_backend="sunmmio_sunsim")
def ffn_dynamic(
    hidden=DEFAULT_HIDDEN,
    inner_dim=DEFAULT_INNER_DIM,
    *,
    structure="swiglu",
    block_seq=32,
    block_hidden=32,
    block_inner=32,
):
    """Compile the original serial FFN implementation."""
    return ffn_dynamic_prim(
        hidden=hidden,
        inner_dim=inner_dim,
        structure=structure,
        block_seq=block_seq,
        block_hidden=block_hidden,
        block_inner=block_inner,
        pipelined=False,
    )


def _make_inputs(seq: int, hidden: int, inner_dim: int, structure: str, seed: int):
    rng = np.random.default_rng(seed)
    x = rng.standard_normal((seq, hidden)).astype(np.float32).astype(ml_dtypes.bfloat16)
    input_scale = np.sqrt(np.float32(hidden))
    down_scale = np.sqrt(np.float32(inner_dim))

    if structure == "swiglu":
        gate_weight = (
            rng.standard_normal((hidden, inner_dim)).astype(np.float32) / input_scale
        ).astype(ml_dtypes.bfloat16)
        up_weight = (
            rng.standard_normal((hidden, inner_dim)).astype(np.float32) / input_scale
        ).astype(ml_dtypes.bfloat16)
        input_weight = pack_swiglu_weights(gate_weight, up_weight)
    else:
        input_weight = (
            rng.standard_normal((hidden, inner_dim)).astype(np.float32) / input_scale
        ).astype(ml_dtypes.bfloat16)

    down_weight = (
        rng.standard_normal((inner_dim, hidden)).astype(np.float32) / down_scale
    ).astype(ml_dtypes.bfloat16)
    return x, input_weight, down_weight


def run_and_verify(
    seq: int,
    *,
    hidden: int = DEFAULT_HIDDEN,
    inner_dim: int = DEFAULT_INNER_DIM,
    structure: str = "swiglu",
    max_seq: int = DEFAULT_MAX_SEQ,
    block_seq: int = 32,
    block_hidden: int = 32,
    block_inner: int = 32,
    timeout: float = 1200.0,
    rtol: float = 2e-2,
    atol: float = 2e-2,
    seed: int = 0,
):
    """Build, run and verify one production-shaped FFN case via sunsim."""
    if seq <= 0 or seq > max_seq:
        raise ValueError(f"seq must be in [1, {max_seq}], got {seq}")

    x, input_weight, down_weight = _make_inputs(seq, hidden, inner_dim, structure, seed)
    kernel = ffn_dynamic(
        hidden=hidden,
        inner_dim=inner_dim,
        structure=structure,
        block_seq=block_seq,
        block_hidden=block_hidden,
        block_inner=block_inner,
    )

    activation_placement = [sunsim.S(0), sunsim.S(1)]
    weight_placement = [sunsim.S(0), sunsim.S(1)]
    layout = sunsim.Layout.zz(block_dims=(0, 1))
    mid = sunsim.Output(
        (seq, inner_dim),
        ml_dtypes.bfloat16,
        placement=activation_placement,
        layout=layout,
    )
    output = sunsim.Output(
        (seq, hidden),
        np.float32,
        placement=activation_placement,
        layout=layout,
    )
    result = kernel(
        sunsim.Input(x, placement=activation_placement, layout=layout),
        sunsim.Input(input_weight, placement=weight_placement, layout=layout),
        sunsim.Input(down_weight, placement=weight_placement, layout=layout),
        mid,
        output,
        mesh=driver.get_sunmmio_device_mesh_config(),
        timeout=timeout,
    )

    expected_activation, expected = ref_program(
        x,
        input_weight,
        down_weight,
        structure=structure,
        inner_dim=inner_dim,
        block_inner=block_inner,
    )
    np.testing.assert_allclose(
        mid.data.astype(np.float32),
        expected_activation.astype(np.float32),
        rtol=rtol,
        atol=atol,
    )
    actual_f32 = output.data.astype(np.float32)
    expected_f32 = expected.astype(np.float32)
    np.testing.assert_allclose(actual_f32, expected_f32, rtol=rtol, atol=atol)

    return result


def main(
    seq=8,
    hidden=DEFAULT_HIDDEN,
    inner_dim=DEFAULT_INNER_DIM,
    structure="swiglu",
    max_seq=DEFAULT_MAX_SEQ,
    timeout=1200.0,
):
    run_and_verify(
        seq,
        hidden=hidden,
        inner_dim=inner_dim,
        structure=structure,
        max_seq=max_seq,
        timeout=timeout,
    )
    print(
        "PASS - general FFN "
        f"structure={structure} seq={seq} hidden={hidden} inner_dim={inner_dim}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seq", type=int, default=8, choices=[8, 512])
    parser.add_argument("--hidden", type=int, default=DEFAULT_HIDDEN)
    parser.add_argument("--inner-dim", type=int, default=DEFAULT_INNER_DIM)
    parser.add_argument("--structure", choices=SUPPORTED_STRUCTURES, default="swiglu")
    parser.add_argument("--max-seq", type=int, default=DEFAULT_MAX_SEQ)
    parser.add_argument("--timeout", type=float, default=1200.0)
    args, _ = parser.parse_known_args()
    main(
        seq=args.seq,
        hidden=args.hidden,
        inner_dim=args.inner_dim,
        structure=args.structure,
        max_seq=args.max_seq,
        timeout=args.timeout,
    )
