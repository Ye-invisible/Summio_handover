"""Sample 07 - dynamic-shape GEMM without in-kernel broadcast on Sunmmio A4E.

This sample computes:

    C = A @ B       A: (M, K)      B: (K, N)      C: (M, N)

The kernel itself does not call ``T.comm.broadcast``. This is a local GEMM
sanity sample: A, B and C are replicated on the mesh, so every core runs the
same tiled copy + T.gemm program on the full matrix.

This intentionally avoids distributed K-panel movement. It is useful as a
control case for separating basic GEMM correctness from SUMMA communication.

    python gemm_dynamic.py --m 64 --k 64 --n 64
"""

import argparse

import ml_dtypes
import numpy as np

import tilelang
import tilelang.language as T
from tilelang.carver.arch import driver
from tilelang.layout import make_zz_layout

import sunsim


def ref_program(x, y):
    """Reference: standard GEMM with fp32 accumulation."""
    return np.matmul(x.astype(np.float32), y.astype(np.float32))


def gemm_dynamic_prim(
    block_M=32,
    block_K=32,
    block_N=32,
    dtype="bfloat16",
    accum_dtype="float32",
    *,
    pipelined=False,
    num_stages=2,
):
    M = T.dynamic("m")
    K = T.dynamic("k")
    N = T.dynamic("n")

    A_shape = (M, K)
    B_shape = (K, N)
    C_shape = (M, N)

    replicate_policy = T.MeshShardingPolicy()

    A_layout = make_zz_layout(A_shape, [0, 1], (32, 32))
    B_layout = make_zz_layout(B_shape, [0, 1], (32, 32))
    C_layout = make_zz_layout(C_shape, [0, 1], (32, 32))

    @T.prim_func
    def gemm(
        A: T.MeshTensor(A_shape, replicate_policy, dtype, layout=A_layout),  # type: ignore
        B: T.MeshTensor(B_shape, replicate_policy, dtype, layout=B_layout),  # type: ignore
        C: T.MeshTensor(C_shape, replicate_policy, accum_dtype, layout=C_layout),  # type: ignore
    ):
        with T.Kernel():
            sharded_M, sharded_K = A.local_shape
            _, sharded_N = B.local_shape

            A_shared = T.alloc_shared((block_M, block_K), dtype)
            B_shared = T.alloc_shared((block_K, block_N), dtype)
            C_shared = T.alloc_shared((block_M, block_N), accum_dtype)

            for bx in T.serial(T.ceildiv(sharded_M, block_M)):
                for by in T.serial(T.ceildiv(sharded_N, block_N)):
                    T.clear(C_shared)
                    if pipelined:
                        for bk in T.Pipelined(
                            T.ceildiv(sharded_K, block_K), num_stages=num_stages
                        ):
                            T.copy(A[bx * block_M, bk * block_K], A_shared)
                            T.copy(B[bk * block_K, by * block_N], B_shared)
                            T.gemm(A_shared, B_shared, C_shared)
                    else:
                        for bk in T.serial(T.ceildiv(sharded_K, block_K)):
                            T.copy(A[bx * block_M, bk * block_K], A_shared)
                            T.copy(B[bk * block_K, by * block_N], B_shared)
                            T.gemm(A_shared, B_shared, C_shared)

                    T.copy(C_shared, C[bx * block_M, by * block_N])

    return gemm


@tilelang.jit(target="sunmmio", execution_backend="sunmmio_sunsim")
def gemm_dynamic(
    block_M=32,
    block_K=32,
    block_N=32,
    dtype="bfloat16",
    accum_dtype="float32",
):
    """Compile the original serial implementation."""
    return gemm_dynamic_prim(
        block_M=block_M,
        block_K=block_K,
        block_N=block_N,
        dtype=dtype,
        accum_dtype=accum_dtype,
        pipelined=False,
    )


def run_and_verify(
    M,
    K,
    N,
    *,
    block_M=32,
    block_K=32,
    block_N=32,
    dtype="bfloat16",
    accum_dtype="float32",
    timeout=240.0,
    rtol=2**-5,
    atol=2**-5,
    seed=0,
):
    rng = np.random.default_rng(seed)
    a = rng.standard_normal((M, K)).astype(np.float32).astype(ml_dtypes.bfloat16)
    b = rng.standard_normal((K, N)).astype(np.float32).astype(ml_dtypes.bfloat16)

    kernel = gemm_dynamic(
        block_M=block_M,
        block_K=block_K,
        block_N=block_N,
        dtype=dtype,
        accum_dtype=accum_dtype,
    )

    layout = sunsim.Layout.zz(block_dims=(0, 1))
    c = sunsim.Output((M, N), np.float32, layout=layout)
    result = kernel(
        sunsim.Input(a, layout=layout),
        sunsim.Input(b, layout=layout),
        c,
        mesh=driver.get_sunmmio_device_mesh_config(),
        timeout=timeout,
    )

    expected = ref_program(a, b)
    np.testing.assert_allclose(c.data, expected, rtol=rtol, atol=atol)
    max_abs = float(np.abs(c.data.astype(np.float32) - expected).max())
    return result, max_abs


def main(M=64, K=64, N=64, dtype="bfloat16"):
    _result, max_abs = run_and_verify(M, K, N, dtype=dtype)
    print(f"PASS - gemm M={M} K={K} N={N} dtype={dtype} matched numpy (max |diff|={max_abs:.4g}).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--m", type=int, default=64)
    parser.add_argument("--k", type=int, default=64)
    parser.add_argument("--n", type=int, default=64)
    parser.add_argument("--dtype", default="bfloat16", choices=["bfloat16"])
    args, _ = parser.parse_known_args()
    main(args.m, args.k, args.n, args.dtype)
