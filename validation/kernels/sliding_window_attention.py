"""Pipeline-testable causal sliding-window GQA kernel."""

import tilelang.language as T
from tilelang.layout import make_zz_layout


def sliding_window_attention_prim(
    batch=1,
    q_heads=4,
    kv_heads=1,
    seq_len=256,
    dim=64,
    global_window=4,
    local_window=128,
    block_M=64,
    block_N=64,
    num_stages=0,
    *,
    pipelined=False,
):
    if q_heads % kv_heads != 0:
        raise ValueError("kv_heads must divide q_heads")
    if global_window > seq_len or global_window > block_N:
        raise ValueError("global_window must not exceed seq_len or block_N")

    scale = (1.0 / dim) ** 0.5 * 1.44269504
    groups = q_heads // kv_heads
    q_shape = [batch, seq_len, q_heads, dim]
    kv_shape = [batch, seq_len, kv_heads, dim]
    dtype = T.bfloat16
    accum_dtype = T.float32
    shard_policy = T.MeshShardingPolicy(y=0, x=2)

    q_layout = make_zz_layout(q_shape, [1, 3], (32, 32))
    kv_layout = make_zz_layout(kv_shape, [1, 3], (32, 32))

    @T.prim_func
    def main(
        Q: T.MeshTensor(q_shape, shard_policy, dtype, layout=q_layout),  # type: ignore
        K: T.MeshTensor(kv_shape, shard_policy, dtype, layout=kv_layout),  # type: ignore
        V: T.MeshTensor(kv_shape, shard_policy, dtype, layout=kv_layout),  # type: ignore
        Output: T.MeshTensor(q_shape, shard_policy, dtype, layout=q_layout),  # type: ignore
    ):
        with T.Kernel():
            q_shared = T.alloc_shared([block_M, dim], dtype)
            q_stage = T.alloc_shared([block_M, dim], dtype, scope="shared.rsram")
            k_shared = T.alloc_shared([block_N, dim], dtype)
            k_stage = T.alloc_shared([block_N, dim], dtype, scope="shared.rsram")
            v_shared = T.alloc_shared([block_N, dim], dtype)
            v_stage = T.alloc_shared([block_N, dim], dtype, scope="shared.rsram")
            output_shared = T.alloc_shared([block_M, dim], dtype)
            scores = T.alloc_shared([block_M, block_N], accum_dtype, scope="shared.rsram")
            probabilities_local = T.alloc_shared([block_M, block_N], dtype)
            probabilities = T.alloc_shared([block_M, block_N], dtype)
            accumulator = T.alloc_shared([block_M, dim], accum_dtype)
            scores_max = T.alloc_shared([block_M], accum_dtype)
            scores_max_prev = T.alloc_shared([block_M], accum_dtype)
            scores_scale = T.alloc_shared([block_M], accum_dtype)
            scores_sum = T.alloc_shared([block_M], accum_dtype)
            denominator = T.alloc_shared([block_M], accum_dtype)

            for batch_index in T.serial(Q.local_shape[0]):
                for head in T.serial(Q.local_shape[2]):
                    for query_block in T.serial(T.ceildiv(seq_len, block_M)):
                        T.copy(
                            Q[
                                batch_index,
                                query_block * block_M : (query_block + 1) * block_M,
                                head,
                                :,
                            ],
                            q_stage,
                        )
                        T.copy(q_stage, q_shared)
                        T.fill(accumulator, 0)
                        T.fill(denominator, 0)
                        T.fill(scores_max, -T.infinity(accum_dtype))

                        loop_range = T.min(
                            T.ceildiv(seq_len, block_N),
                            T.ceildiv((query_block + 1) * block_M, block_N),
                        )
                        for key_block in T.Pipelined(
                            loop_range,
                            num_stages=num_stages if pipelined else 0,
                        ):
                            T.copy(
                                K[
                                    batch_index,
                                    key_block * block_N : (key_block + 1) * block_N,
                                    head // groups,
                                    :,
                                ],
                                k_stage,
                            )
                            T.copy(k_stage, k_shared)
                            for i, j in T.Tiles([block_M, block_N]):
                                query_position = query_block * block_M + i
                                key_position = key_block * block_N + j
                                scores[i, j] = T.if_then_else(
                                    query_position >= key_position,
                                    T.if_then_else(
                                        key_position > query_position - local_window,
                                        0,
                                        -T.infinity(accum_dtype),
                                    ),
                                    -T.infinity(accum_dtype),
                                )
                            if global_window > 0:
                                for i, j in T.Tiles([block_M, block_N]):
                                    global_key_offset = (
                                        key_block * block_N
                                        + j
                                        + i
                                        + (1 - T.min(query_block, 1)) * block_N
                                    )
                                    scores[i, j] = T.if_then_else(
                                        global_key_offset < global_window + i,
                                        0,
                                        scores[i, j],
                                    )
                            T.gemm(q_shared, k_shared, scores, transpose_B=True)

                            T.copy(scores_max, scores_max_prev)
                            T.fill(scores_max, -T.infinity(accum_dtype))
                            T.reduce_max(scores, scores_max, dim=1, clear=False)
                            for i in T.Tiles([block_M]):
                                scores_max[i] = T.max(scores_max[i], scores_max_prev[i])
                                scores_scale[i] = T.exp2(
                                    scores_max_prev[i] * scale - scores_max[i] * scale
                                )
                            for i, j in T.Tiles([block_M, block_N]):
                                scores[i, j] = T.exp2(
                                    scores[i, j] * scale - scores_max[i] * scale
                                )
                            T.reduce_sum(scores, scores_sum, dim=1)
                            for i in T.Tiles([block_M]):
                                denominator[i] = (
                                    denominator[i] * scores_scale[i] + scores_sum[i]
                                )
                            for i, j in T.Tiles([block_M, block_N]):
                                probabilities_local[i, j] = scores[i, j]
                            T.copy(probabilities_local, probabilities)
                            for i, j in T.Tiles([block_M, dim]):
                                accumulator[i, j] *= scores_scale[i]

                            T.copy(
                                V[
                                    batch_index,
                                    key_block * block_N : (key_block + 1) * block_N,
                                    head // groups,
                                    :,
                                ],
                                v_stage,
                            )
                            T.copy(v_stage, v_shared)
                            T.gemm(probabilities, v_shared, accumulator)

                        for i, j in T.Tiles([block_M, dim]):
                            accumulator[i, j] /= denominator[i]
                        T.copy(accumulator, output_shared)
                        T.copy(
                            output_shared,
                            Output[
                                batch_index,
                                query_block * block_M : (query_block + 1) * block_M,
                                head,
                                :,
                            ],
                        )

    return main


__all__ = ["sliding_window_attention_prim"]
