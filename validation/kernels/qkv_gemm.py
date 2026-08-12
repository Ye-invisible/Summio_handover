"""BF16 fused QKV projection with an optional two-stage K pipeline."""

import tilelang.language as T
from tilelang.carver.arch import driver
from tilelang.layout import make_zz_layout


def qkv_gemm_prim(
    batch,
    seq,
    hidden,
    q_heads,
    kv_heads,
    head_dim,
    *,
    block_m=32,
    block_n=32,
    block_k=32,
    dtype=T.bfloat16,
    accum_dtype=T.float32,
    pipelined=True,
    num_stages=2,
):
    """Build ``x @ wqkv.T``; pipeline the reduction loop when requested."""
    mesh_rows, mesh_cols = driver.get_sunmmio_device_mesh_config()
    qkv_dim = (q_heads + 2 * kv_heads) * head_dim
    dimensions = (batch, seq, hidden, q_heads, kv_heads, head_dim)
    if min(dimensions) <= 0:
        raise ValueError("tensor and head dimensions must be positive")
    if mesh_rows != mesh_cols:
        raise ValueError(f"QKV GEMM requires a square mesh, got {mesh_rows}x{mesh_cols}")
    if any(block % 32 for block in (block_m, block_n, block_k)):
        raise ValueError("block sizes must be multiples of 32")
    if seq % block_m or hidden % block_k or qkv_dim % block_n:
        raise ValueError("seq, hidden, and qkv_dim must be divisible by their block sizes")
    if pipelined and num_stages != 2:
        raise ValueError("this final-test kernel intentionally uses num_stages=2")

    x_shape = (batch, seq, hidden)
    weight_shape = (qkv_dim, hidden)
    output_shape = (batch, seq, qkv_dim)
    x_policy = T.MeshShardingPolicy(x=0, y=0)

    @T.prim_func
    def main(
        x: T.MeshTensor(
            x_shape, x_policy, dtype=dtype, layout=make_zz_layout(x_shape, [1, 2], (32, 32))
        ),  # type: ignore
        wqkv: T.MeshTensor(
            weight_shape,
            T.MeshShardingPolicy(),
            dtype=dtype,
            layout=make_zz_layout(weight_shape, [0, 1], (32, 32)),
        ),  # type: ignore
        qkv: T.MeshTensor(
            output_shape,
            x_policy,
            dtype=accum_dtype,
            layout=make_zz_layout(output_shape, [1, 2], (32, 32)),
        ),  # type: ignore
    ):
        with T.Kernel():
            local_batch, local_seq, local_hidden = x.local_shape
            local_qkv = wqkv.local_shape[0]
            x_shared = T.alloc_shared((block_m, block_k), dtype)
            w_shared = T.alloc_shared((block_n, block_k), dtype)
            qkv_shared = T.alloc_shared((block_m, block_n), accum_dtype)

            for b in T.serial(local_batch):
                for bm in T.serial(T.ceildiv(local_seq, block_m)):
                    for bn in T.serial(T.ceildiv(local_qkv, block_n)):
                        T.clear(qkv_shared)
                        if pipelined:
                            for bk in T.Pipelined(
                                T.ceildiv(local_hidden, block_k), num_stages=2
                            ):
                                T.copy(x[b, bm * block_m, bk * block_k], x_shared)
                                T.copy(wqkv[bn * block_n, bk * block_k], w_shared)
                                T.gemm(x_shared, w_shared, qkv_shared, transpose_B=True)
                        else:
                            for bk in T.serial(T.ceildiv(local_hidden, block_k)):
                                T.copy(x[b, bm * block_m, bk * block_k], x_shared)
                                T.copy(wqkv[bn * block_n, bk * block_k], w_shared)
                                T.gemm(x_shared, w_shared, qkv_shared, transpose_B=True)
                        T.copy(qkv_shared, qkv[b, bm * block_m, bn * block_n])

    return main


def ref_program(x, wqkv):
    return x.astype("float32") @ wqkv.astype("float32").T


def qkv_summa_gemm_prim(
    batch,
    seq,
    hidden,
    q_heads,
    kv_heads,
    head_dim,
    *,
    block_m=32,
    block_n=32,
    block_k=32,
    dtype=T.bfloat16,
    accum_dtype=T.float32,
    pipelined=True,
    num_stages=2,
):
    """Build the mesh-sharded QKV projection from sample 10."""
    mesh_rows, mesh_cols = driver.get_sunmmio_device_mesh_config()
    qkv_dim = (q_heads + 2 * kv_heads) * head_dim
    if seq % (block_m * mesh_rows):
        raise ValueError("seq must be divisible by block_m * mesh_rows")
    if hidden % (block_k * mesh_cols):
        raise ValueError("hidden must be divisible by block_k * mesh_cols")
    if qkv_dim % (block_n * mesh_rows):
        raise ValueError("qkv_dim must be divisible by block_n * mesh_rows")
    if pipelined and num_stages != 2:
        raise ValueError("this final-test kernel intentionally uses num_stages=2")

    x_shape = (batch, seq, hidden)
    weight_shape = (qkv_dim, hidden)
    output_shape = (batch, seq, qkv_dim)
    x_policy = T.MeshShardingPolicy(y=1, x=2)
    weight_policy = T.MeshShardingPolicy(y=1, x=0)

    @T.prim_func
    def main(
        x: T.MeshTensor(x_shape, x_policy, dtype=dtype, layout=make_zz_layout(x_shape, [1, 2], (32, 32))),  # type: ignore
        wqkv: T.MeshTensor(weight_shape, weight_policy, dtype=dtype, layout=make_zz_layout(weight_shape, [0, 1], (32, 32))),  # type: ignore
        qkv: T.MeshTensor(output_shape, x_policy, dtype=accum_dtype, layout=make_zz_layout(output_shape, [1, 2], (32, 32))),  # type: ignore
    ):
        with T.Kernel():
            local_batch, local_m, local_k = x.local_shape
            local_n = wqkv.local_shape[0]
            x_local = T.alloc_shared((block_m, block_k), dtype)
            x_shared = T.alloc_shared((block_m, block_k * T.mesh_ncols()), dtype)
            w_shared = T.alloc_shared((block_n, block_k * T.mesh_nrows()), dtype)
            qkv_shared = T.alloc_shared((block_m, block_n), accum_dtype)

            for b in T.serial(local_batch):
                for bm in T.serial(T.ceildiv(local_m, block_m)):
                    for bn in T.serial(T.ceildiv(local_n, block_n)):
                        T.clear(qkv_shared)
                        if pipelined:
                            for bk in T.Pipelined(T.ceildiv(local_k, block_k), num_stages=2):
                                T.copy(
                                    x[
                                        b,
                                        bm * block_m : (bm + 1) * block_m,
                                        bk * block_k : (bk + 1) * block_k,
                                    ],
                                    x_local,
                                )
                                T.comm.all_gather(x_local, x_shared, direction="horizontal", axis=-1)
                                T.comm.all_gather(
                                    wqkv[
                                        bn * block_n : (bn + 1) * block_n,
                                        bk * block_k : (bk + 1) * block_k,
                                    ],
                                    w_shared,
                                    direction="vertical",
                                    axis=-1,
                                )
                                T.gemm(x_shared, w_shared, qkv_shared, transpose_B=True)
                        else:
                            for bk in T.serial(T.ceildiv(local_k, block_k)):
                                T.copy(
                                    x[
                                        b,
                                        bm * block_m : (bm + 1) * block_m,
                                        bk * block_k : (bk + 1) * block_k,
                                    ],
                                    x_local,
                                )
                                T.comm.all_gather(x_local, x_shared, direction="horizontal", axis=-1)
                                T.comm.all_gather(
                                    wqkv[
                                        bn * block_n : (bn + 1) * block_n,
                                        bk * block_k : (bk + 1) * block_k,
                                    ],
                                    w_shared,
                                    direction="vertical",
                                    axis=-1,
                                )
                                T.gemm(x_shared, w_shared, qkv_shared, transpose_B=True)
                        T.copy(qkv_shared, qkv[b, bm * block_m, bn * block_n])

    return main


__all__ = ["qkv_gemm_prim", "qkv_summa_gemm_prim", "ref_program"]
