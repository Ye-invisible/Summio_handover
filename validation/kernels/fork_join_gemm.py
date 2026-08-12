"""Fork/join GEMM used to stress multi-consumer pipeline scheduling."""

import tilelang.language as T
from tilelang.layout import make_zz_layout


def fork_join_gemm_prim(
    block_m=32,
    block_k=32,
    block_n=32,
    dtype="bfloat16",
    accum_dtype="float32",
    *,
    pipelined=False,
    num_stages=2,
):
    """Compute ``A @ B0 + A @ B1`` with one shared producer and two MMA consumers."""
    m = T.dynamic("m")
    k = T.dynamic("k")
    n = T.dynamic("n")
    a_shape = (m, k)
    b_shape = (k, n)
    c_shape = (m, n)
    policy = T.MeshShardingPolicy()

    @T.prim_func
    def main(
        A: T.MeshTensor(a_shape, policy, dtype, layout=make_zz_layout(a_shape)),  # type: ignore
        B0: T.MeshTensor(b_shape, policy, dtype, layout=make_zz_layout(b_shape)),  # type: ignore
        B1: T.MeshTensor(b_shape, policy, dtype, layout=make_zz_layout(b_shape)),  # type: ignore
        C: T.MeshTensor(c_shape, policy, accum_dtype, layout=make_zz_layout(c_shape)),  # type: ignore
    ):
        with T.Kernel():
            local_m, local_k = A.local_shape
            _, local_n = B0.local_shape
            fj_lhs_tile = T.alloc_shared((block_m, block_k), dtype)
            fj_rhs0_tile = T.alloc_shared((block_k, block_n), dtype)
            fj_rhs1_tile = T.alloc_shared((block_k, block_n), dtype)
            acc0 = T.alloc_shared((block_m, block_n), accum_dtype)
            acc1 = T.alloc_shared((block_m, block_n), accum_dtype)

            for bm in T.serial(T.ceildiv(local_m, block_m)):
                for bn in T.serial(T.ceildiv(local_n, block_n)):
                    T.clear(acc0)
                    T.clear(acc1)
                    if pipelined:
                        for bk in T.Pipelined(T.ceildiv(local_k, block_k), num_stages=num_stages):
                            T.copy(A[bm * block_m, bk * block_k], fj_lhs_tile)
                            T.copy(B0[bk * block_k, bn * block_n], fj_rhs0_tile)
                            T.copy(B1[bk * block_k, bn * block_n], fj_rhs1_tile)
                            T.gemm(fj_lhs_tile, fj_rhs0_tile, acc0)
                            T.gemm(fj_lhs_tile, fj_rhs1_tile, acc1)
                    else:
                        for bk in T.serial(T.ceildiv(local_k, block_k)):
                            T.copy(A[bm * block_m, bk * block_k], fj_lhs_tile)
                            T.copy(B0[bk * block_k, bn * block_n], fj_rhs0_tile)
                            T.copy(B1[bk * block_k, bn * block_n], fj_rhs1_tile)
                            T.gemm(fj_lhs_tile, fj_rhs0_tile, acc0)
                            T.gemm(fj_lhs_tile, fj_rhs1_tile, acc1)

                    for i, j in T.Tiles([block_m, block_n], parallel=True):
                        acc0[i, j] = acc0[i, j] + acc1[i, j]
                    T.copy(acc0, C[bm * block_m, bn * block_n])

    return main


def ref_program(a, b0, b1):
    a = a.astype("float32")
    return a @ b0.astype("float32") + a @ b1.astype("float32")


__all__ = ["fork_join_gemm_prim", "ref_program"]
