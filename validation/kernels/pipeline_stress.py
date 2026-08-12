"""GEMM kernels that stress long pipelines and repeated accumulator updates."""

import tilelang.language as T
from tilelang.layout import make_zz_layout


def pipeline_stress_gemm_prim(
    block_M=32,
    block_K=32,
    block_N=32,
    dtype="bfloat16",
    accum_dtype="float32",
    *,
    pipelined=False,
    num_stages=2,
    mma_repeats=1,
):
    """Build a dynamic GEMM with repeated MMA updates in each K iteration."""
    M = T.dynamic("m")
    K = T.dynamic("k")
    N = T.dynamic("n")

    a_shape = (M, K)
    b_shape = (K, N)
    c_shape = (M, N)
    policy = T.MeshShardingPolicy()

    a_layout = make_zz_layout(a_shape, [0, 1], (32, 32))
    b_layout = make_zz_layout(b_shape, [0, 1], (32, 32))
    c_layout = make_zz_layout(c_shape, [0, 1], (32, 32))

    @T.prim_func
    def gemm_pipeline_stress(
        A: T.MeshTensor(a_shape, policy, dtype, layout=a_layout),  # type: ignore
        B: T.MeshTensor(b_shape, policy, dtype, layout=b_layout),  # type: ignore
        C: T.MeshTensor(c_shape, policy, accum_dtype, layout=c_layout),  # type: ignore
    ):
        with T.Kernel():
            sharded_M, sharded_K = A.local_shape
            _, sharded_N = B.local_shape

            a_shared = T.alloc_shared((block_M, block_K), dtype)
            b_shared = T.alloc_shared((block_K, block_N), dtype)
            accumulator = T.alloc_shared((block_M, block_N), accum_dtype)

            for bx in T.serial(T.ceildiv(sharded_M, block_M)):
                for by in T.serial(T.ceildiv(sharded_N, block_N)):
                    T.clear(accumulator)
                    if pipelined:
                        for bk in T.Pipelined(
                            T.ceildiv(sharded_K, block_K), num_stages=num_stages
                        ):
                            T.copy(A[bx * block_M, bk * block_K], a_shared)
                            T.copy(B[bk * block_K, by * block_N], b_shared)
                            T.gemm(a_shared, b_shared, accumulator)
                            if mma_repeats == 2:
                                T.gemm(a_shared, b_shared, accumulator)
                    else:
                        for bk in T.serial(T.ceildiv(sharded_K, block_K)):
                            T.copy(A[bx * block_M, bk * block_K], a_shared)
                            T.copy(B[bk * block_K, by * block_N], b_shared)
                            T.gemm(a_shared, b_shared, accumulator)
                            if mma_repeats == 2:
                                T.gemm(a_shared, b_shared, accumulator)

                    T.copy(accumulator, C[bx * block_M, by * block_N])

    return gemm_pipeline_stress
