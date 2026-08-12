"""Asymmetric resource chain for pipeline-planner stress testing."""

import numpy as np
import ml_dtypes
import tilelang.language as T
from tilelang.language.mesh_tensor import MeshReplicationType
from tilelang.layout import make_row_major, make_zz_layout


def asymmetric_pipeline_prim(
    k=256,
    *,
    block_m=32,
    block_k=32,
    block_n=32,
    dtype=T.bfloat16,
    accum_dtype=T.float32,
    pipelined=False,
    num_stages=2,
):
    """Build transform -> GEMM -> VC reduce -> broadcast -> GEMM.

    The second GEMM weight is loaded once into WSRAM and consumed by every K
    iteration. The activation follows the runtime-versioned pipeline path.
    """
    if k % block_k:
        raise ValueError("k must be divisible by block_k")
    if (block_m, block_k, block_n) != (32, 32, 32):
        raise ValueError("the stress case intentionally uses 32x32 tiles")

    a_shape = (block_m, k)
    b0_shape = (k, block_n)
    b1_shape = (block_n, block_n)
    out_shape = (block_m, block_n)
    policy = T.MeshShardingPolicy(replicate=MeshReplicationType.ALL)

    @T.prim_func
    def main(
        A: T.MeshTensor(a_shape, policy, dtype, layout=make_zz_layout(a_shape)),  # type: ignore
        B0: T.MeshTensor(b0_shape, policy, dtype, layout=make_zz_layout(b0_shape)),  # type: ignore
        B1: T.MeshTensor(b1_shape, policy, dtype, layout=make_zz_layout(b1_shape)),  # type: ignore
        C: T.MeshTensor(out_shape, policy, accum_dtype, layout=make_zz_layout(out_shape)),  # type: ignore
    ):
        with T.Kernel():
            a_row = T.alloc_shared((block_m, block_k), dtype, scope="shared.rsram")
            a_mma = T.alloc_shared((block_m, block_k), dtype, scope="shared.asram")
            b0_mma = T.alloc_shared((block_k, block_n), dtype, scope="shared.wsram")
            resident_b1 = T.alloc_shared((block_n, block_n), dtype, scope="shared.wsram")
            first_gemm = T.alloc_shared((block_m, block_n), accum_dtype, scope="shared.rsram")
            row_reduce = T.alloc_shared((block_m,), accum_dtype, scope="shared.rsram")
            vc_tile = T.alloc_shared((block_m, block_n), dtype, scope="shared.rsram")
            broadcast_tile = T.alloc_shared((block_m, block_n), dtype, scope="shared.rsram")
            second_lhs = T.alloc_shared((block_m, block_n), dtype, scope="shared.asram")
            output_accum = T.alloc_shared((block_m, block_n), accum_dtype, scope="shared.rsram")

            T.annotate_layout({a_row: make_row_major((block_m, block_k))})
            T.annotate_layout({a_mma: make_zz_layout((block_m, block_k))})

            # Resident weight: one WSRAM fill, consumed by every pipeline iteration.
            T.copy(B1, resident_b1)
            T.clear(output_accum)
            for bk in T.Pipelined(
                k // block_k,
                num_stages=num_stages if pipelined else 0,
            ):
                # The ZZ -> row-major copy lowers to a layout transform. The
                # following row-major -> ASRAM copy exercises the second DMA path.
                T.copy(A[:, bk * block_k : (bk + 1) * block_k], a_row)
                T.copy(a_row, a_mma)
                T.copy(B0[bk * block_k : (bk + 1) * block_k, :], b0_mma)

                T.clear(first_gemm)
                T.gemm(a_mma, b0_mma, first_gemm)
                T.reduce_sum(first_gemm, row_reduce, dim=1)
                for i, j in T.Tiles((block_m, block_n), parallel=True):
                    vc_tile[i, j] = T.Cast(
                        dtype,
                        first_gemm[i, j]
                        + row_reduce[i] / T.float32(block_n),
                    )

                T.comm.broadcast(vc_tile, broadcast_tile, 0, direction="all")
                T.copy(broadcast_tile, second_lhs)
                T.gemm(second_lhs, resident_b1, output_accum)

            T.copy(output_accum, C)

    return main


def ref_program(a: np.ndarray, b0: np.ndarray, b1: np.ndarray, *, block_k=32):
    """FP32 host reference with the kernel's explicit bf16 VC boundary."""
    output = np.zeros((a.shape[0], b1.shape[1]), dtype=np.float32)
    for start in range(0, a.shape[1], block_k):
        first = (
            a[:, start : start + block_k].astype(np.float32)
            @ b0[start : start + block_k].astype(np.float32)
        )
        vc = first + first.sum(axis=1, keepdims=True) / np.float32(first.shape[1])
        vc = vc.astype(ml_dtypes.bfloat16).astype(np.float32)
        output += vc @ b1.astype(np.float32)
    return output


__all__ = ["asymmetric_pipeline_prim", "ref_program"]
