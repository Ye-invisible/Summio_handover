"""Sample 04 - AttnGemm output projection on Sunmmio A4E (Tilelang JIT).

This ports the ByDance AttnGemm bf16 compute core into the sample layout used
by this repo:

    Y = X @ WOut.T

The production operator contract is W8/A8, but the current SunMMIO TileLang
path validates the regular bf16 GEMM core. Activation and weight scales are
expected to be folded or dequantized before entering this kernel.

    python attn_gemm.py --seq 128 --hidden 128 --in-dim 128
"""

import argparse

import ml_dtypes
import numpy as np

import tilelang
import tilelang.language as T
from tilelang.carver.arch import driver
from tilelang.layout import make_row_major, make_zz_layout

import sunsim


def _ceil_div(a: int, b: int) -> int:
    return (a + b - 1) // b


def _round_up(a: int, b: int) -> int:
    return _ceil_div(a, b) * b


def padded_seq_len(seq: int, block_seq: int = 32) -> int:
    nrows, _ = driver.get_sunmmio_device_mesh_config()
    return _round_up(seq, block_seq * nrows)


def default_weight_load_in(in_dim: int) -> int:
    """Use a wider K panel when row-major weight copies need 1024-byte rows."""
    _, ncols = driver.get_sunmmio_device_mesh_config()
    return 512 if in_dim % (512 * ncols) == 0 else 32


def ref_program(x: np.ndarray, w_out: np.ndarray, seq: int) -> np.ndarray:
    """Reference output projection rounded to bf16 like the kernel writeback."""
    y = x[:seq].astype(np.float32) @ w_out.astype(np.float32).T
    return y.astype(ml_dtypes.bfloat16)


def attn_gemm_prim(
    seq,
    hidden,
    in_dim,
    block_seq,
    block_hidden,
    block_in,
    dtype,
    accum_dtype,
    *,
    pipelined=False,
    num_stages=2,
):
    """JIT kernel factory for AttnGemm.

    Computes ``Y[padded_seq, hidden] = X[padded_seq, in_dim] @ WOut[hidden, in_dim].T``.
    ``seq`` may be smaller than ``padded_seq``; callers zero-fill padded X rows.
    """
    assert block_seq == 32
    assert block_hidden == 32
    assert block_in == 32
    assert hidden % block_hidden == 0
    assert in_dim % block_in == 0

    device_mesh_config = driver.get_sunmmio_device_mesh_config()
    nrows, ncols = device_mesh_config
    assert nrows == ncols, "The SUMMA-style transpose_B AttnGemm path assumes a square mesh."
    assert hidden % (block_hidden * ncols) == 0
    assert in_dim % (block_in * ncols) == 0

    padded_seq = _round_up(seq, block_seq * nrows)
    hidden_blocks = hidden // (block_hidden * ncols)
    weight_load_in = default_weight_load_in(in_dim)
    assert weight_load_in % block_in == 0
    assert in_dim % (weight_load_in * ncols) == 0
    in_load_blocks = in_dim // (weight_load_in * ncols)
    in_subblocks = weight_load_in // block_in
    dtype_name = str(dtype)

    x_shape = (padded_seq, in_dim)
    w_shape = (hidden, in_dim)
    y_shape = (padded_seq, hidden)

    activation_policy = T.MeshShardingPolicy(y=0, x=1)
    weight_policy = T.MeshShardingPolicy(y=1, x=0)

    x_layout = make_zz_layout(x_shape, [0, 1], (32, 32))
    w_layout = make_row_major(w_shape)
    y_layout = make_zz_layout(y_shape, [0, 1], (32, 32))
    w_load_layout = make_row_major((block_hidden, weight_load_in))

    @T.prim_func
    def main(
        X: T.MeshTensor(x_shape, activation_policy, device_mesh_config, dtype, layout=x_layout),  # type: ignore
        WOut: T.MeshTensor(w_shape, weight_policy, device_mesh_config, dtype, layout=w_layout),  # type: ignore
        Y: T.MeshTensor(y_shape, activation_policy, device_mesh_config, dtype, layout=y_layout),  # type: ignore
    ):
        with T.Kernel() as _cid:
            local_seq, _ = X.local_shape
            x_local = T.alloc_shared((block_seq, block_in), dtype, scope="shared.rsram")
            x_panel = T.alloc_shared((block_seq, block_in * ncols), dtype, scope="shared.rsram")
            w_load = T.alloc_shared((block_hidden, weight_load_in), dtype, scope="shared.rsram")
            w_local = T.alloc_shared((block_hidden, block_in), dtype, scope="shared.rsram")
            w_panel = T.alloc_shared((block_hidden, block_in * nrows), dtype, scope="shared.rsram")
            a_shared = T.alloc_shared((block_seq, block_in * ncols), dtype, scope="shared.asram")
            w_shared = T.alloc_shared((block_hidden, block_in * nrows), dtype, scope="shared.wsram")
            acc = T.alloc_shared((block_seq, block_hidden), accum_dtype, scope="shared.rsram")
            out_shared = T.alloc_shared((block_seq, block_hidden), dtype, scope="shared.rsram")
            T.annotate_layout({w_load: w_load_layout})

            for bm in T.serial(T.ceildiv(local_seq, block_seq)):
                for bh in T.serial(hidden_blocks):
                    T.clear(acc)

                    for bk in T.serial(in_load_blocks):
                        T.copy(WOut[bh * block_hidden, bk * weight_load_in], w_load)
                        for ki in T.Pipelined(
                            in_subblocks, num_stages=num_stages if pipelined else 0
                        ):
                            T.copy(X[bm * block_seq, bk * weight_load_in + ki * block_in], x_local)
                            T.comm.all_gather(x_local, x_panel, direction="horizontal", axis=-1)
                            T.copy(w_load[0:block_hidden, ki * block_in : (ki + 1) * block_in], w_local)
                            T.comm.all_gather(w_local, w_panel, direction="vertical", axis=-1)
                            T.copy(x_panel, a_shared)
                            T.copy(w_panel, w_shared)
                            T.gemm(a_shared, w_shared, acc, transpose_B=True)

                    for i, j in T.Tiles([block_seq, block_hidden], parallel=True):
                        out_shared[i, j] = T.Cast(dtype_name, acc[i, j])

                    T.copy(out_shared, Y[bm * block_seq : (bm + 1) * block_seq, bh * block_hidden : (bh + 1) * block_hidden])

    return main


@tilelang.jit(target="sunmmio", execution_backend="sunmmio_sunsim")
def attn_gemm(
    seq,
    hidden,
    in_dim,
    block_seq,
    block_hidden,
    block_in,
    dtype,
    accum_dtype,
):
    """Compile the original serial implementation."""
    return attn_gemm_prim(
        seq,
        hidden,
        in_dim,
        block_seq,
        block_hidden,
        block_in,
        dtype,
        accum_dtype,
        pipelined=False,
    )


@tilelang.jit(target="sunmmio", execution_backend="sunmmio_sunsim")
def attn_gemm_pipeline(
    seq,
    hidden,
    in_dim,
    block_seq,
    block_hidden,
    block_in,
    dtype,
    accum_dtype,
    num_stages,
):
    """Compile the original kernel with its outer K-panel loop pipelined."""
    return attn_gemm_prim(
        seq,
        hidden,
        in_dim,
        block_seq,
        block_hidden,
        block_in,
        dtype,
        accum_dtype,
        pipelined=True,
        num_stages=num_stages,
    )


def build_kernel(
    seq,
    hidden,
    in_dim,
    *,
    block_seq=32,
    block_hidden=32,
    block_in=32,
    dtype=T.bfloat16,
    accum_dtype=T.float32,
    pipelined=False,
    num_stages=2,
):
    if not pipelined:
        return attn_gemm(
            seq=seq,
            hidden=hidden,
            in_dim=in_dim,
            block_seq=block_seq,
            block_hidden=block_hidden,
            block_in=block_in,
            dtype=dtype,
            accum_dtype=accum_dtype,
        )
    return attn_gemm_pipeline(
        seq=seq,
        hidden=hidden,
        in_dim=in_dim,
        block_seq=block_seq,
        block_hidden=block_hidden,
        block_in=block_in,
        dtype=dtype,
        accum_dtype=accum_dtype,
        num_stages=num_stages,
    )


def run_and_verify(
    seq,
    hidden,
    in_dim,
    *,
    block_seq=32,
    block_hidden=32,
    block_in=32,
    dtype=T.bfloat16,
    accum_dtype=T.float32,
    timeout=300.0,
    rtol=2**-7,
    atol=2**-7,
    seed=0,
    pipelined=False,
    num_stages=2,
):
    """Build + run AttnGemm on gem5 via sunsim, verify vs numpy."""
    _, ncols = driver.get_sunmmio_device_mesh_config()
    assert hidden % (block_hidden * ncols) == 0
    assert in_dim % (block_in * ncols) == 0

    padded_seq = padded_seq_len(seq, block_seq)
    rng = np.random.default_rng(seed)
    x = np.zeros((padded_seq, in_dim), dtype=ml_dtypes.bfloat16)
    x[:seq] = (
        rng.uniform(-0.5, 0.5, size=(seq, in_dim))
        .astype(np.float32)
        .astype(ml_dtypes.bfloat16)
    )
    w_out = (
        rng.uniform(-0.5, 0.5, size=(hidden, in_dim))
        .astype(np.float32)
        .astype(ml_dtypes.bfloat16)
    )

    kernel = build_kernel(
        seq, 
        hidden, 
        in_dim, 
        block_seq=block_seq, 
        block_hidden=block_hidden, 
        block_in=block_in, 
        dtype=dtype, 
        accum_dtype=accum_dtype,
        pipelined=pipelined,
        num_stages=num_stages,
    )

    activation_placement = [sunsim.S(0), sunsim.S(1)]
    weight_placement = [sunsim.S(1), sunsim.S(0)]
    layout = sunsim.Layout.zz(block_dims=(0, 1))
    weight_layout = sunsim.Layout.nd()
    out = sunsim.Output(
        (padded_seq, hidden),
        ml_dtypes.bfloat16,
        placement=activation_placement,
        layout=layout,
    )
    result = kernel(
        sunsim.Input(x, placement=activation_placement, layout=layout),
        sunsim.Input(w_out, placement=weight_placement, layout=weight_layout),
        out,
        mesh=driver.get_sunmmio_device_mesh_config(),
        timeout=timeout,
    )

    expected = ref_program(x, w_out, seq)
    actual = out.data[:seq]
    np.testing.assert_allclose(
        actual.astype(np.float32),
        expected.astype(np.float32),
        rtol=rtol,
        atol=atol,
    )
    max_abs = float(np.abs(actual.astype(np.float32) - expected.astype(np.float32)).max())
    return result, max_abs


def main(seq=128, hidden=128, in_dim=128):
    _result, max_abs = run_and_verify(seq, hidden, in_dim)
    print(
        "PASS - attn_gemm "
        f"seq={seq} hidden={hidden} in_dim={in_dim} matched numpy "
        f"(max |diff|={max_abs:.4g})."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seq", type=int, default=128)
    parser.add_argument("--hidden", type=int, default=128)
    parser.add_argument("--in-dim", type=int, default=128)
    args, _ = parser.parse_known_args()
    main(args.seq, args.hidden, args.in_dim)
