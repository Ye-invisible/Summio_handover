"""Variable-block sparse attention for the Sunmmio A4E mesh.

Q, K, V, and Output use the physical shape
``(heads, block_capacity, compute_block, dim)``. ``block_sizes[b]`` gives the
valid row count of physical block ``b``; all remaining rows and capacity-only
blocks are padding. The sparse mask selects whole query/key block pairs.

Mesh rows shard query blocks and mesh columns shard key blocks. Each column
computes an online-softmax partial over its key shard, then the four columns
merge their maxima, denominators, and value numerators horizontally.
"""

from dataclasses import dataclass

import ml_dtypes
import numpy as np

import tilelang
import tilelang.language as T
from tilelang.carver.arch import driver
from tilelang.layout import make_aligned_row_major, make_zz_layout

from testing.python.sunmmio.common.compile_pipeline import target

import sunsim


MESH_ROWS = 4
MESH_COLS = 4
SIDE_DATA_ALIGN_BYTES = 1024


@dataclass(frozen=True)
class Metrics:
    max_abs: float
    max_rel: float
    bitwise_equal: bool
    mismatched_elements: int
    out_of_tolerance_elements: int


@dataclass(frozen=True)
class AutotuneResult:
    tile_block: int
    cycles: int | None
    instructions: int | None
    metrics: Metrics | None
    error: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.error is None


@target("Sunmmio")
def block_sparse_attn_var_block_kernel(
    heads=2,
    num_blocks=500,
    block_capacity=512,
    logical_block=100,
    compute_block=128,
    tile_block=32,
    dim=128,
    num_stages=0,
    dtype=T.bfloat16,
    accum_dtype=T.float32,
    index_dtype=T.int32,
    mask_dtype=T.int32,
    _conditional_key_loop_extent=False,
):
    """Build block-sparse attention with runtime block lengths and mask."""
    assert heads > 0
    assert 0 < num_blocks <= block_capacity
    assert 0 < logical_block <= compute_block
    assert compute_block % 32 == 0
    assert tile_block % 32 == 0
    assert compute_block % tile_block == 0
    assert dim % 32 == 0
    assert block_capacity % MESH_ROWS == 0
    assert block_capacity % MESH_COLS == 0
    assert block_capacity % (MESH_ROWS * 32) == 0
    # One int32 mask row must form complete 1024-byte DRAM segments.
    assert block_capacity % (SIDE_DATA_ALIGN_BYTES // 4) == 0
    assert dim % MESH_COLS == 0

    # exp2(x * log2(e)) computes exp(x).
    scale = (1.0 / dim) ** 0.5 * 1.4426950408889634
    query_blocks_per_row = block_capacity // MESH_ROWS
    key_blocks_per_col = block_capacity // MESH_COLS
    dim_per_col = dim // MESH_COLS
    # Horizontal mcast into RSRAM requires a 1024-byte contiguous transfer.
    # Online-softmax state is FP32, so pad its communication width to 256.
    comm_vector_width = max(
        tile_block, SIDE_DATA_ALIGN_BYTES // 4
    )

    qkv_shape = (heads, block_capacity, compute_block, dim)
    mask_shape = (heads, block_capacity, block_capacity)
    block_sizes_shape = (block_capacity,)

    q_policy = T.MeshShardingPolicy(
        y=1, replicate=T.MeshReplicationType.ROW
    )
    kv_policy = T.MeshShardingPolicy(
        x=1, replicate=T.MeshReplicationType.COLUMN
    )
    mask_policy = T.MeshShardingPolicy(
        y=1, replicate=T.MeshReplicationType.ROW
    )
    output_policy = T.MeshShardingPolicy(y=1, x=3)
    side_policy = T.MeshShardingPolicy()

    qkv_layout = make_zz_layout(qkv_shape, [2, 3], (32, 32))
    mask_layout = make_aligned_row_major(
        mask_shape,
        mask_dtype,
        align_bytes=SIDE_DATA_ALIGN_BYTES,
    )
    block_sizes_layout = make_aligned_row_major(
        block_sizes_shape,
        index_dtype,
        align_bytes=SIDE_DATA_ALIGN_BYTES,
    )
    mask_row_layout = make_aligned_row_major(
        (block_capacity,),
        mask_dtype,
        align_bytes=SIDE_DATA_ALIGN_BYTES,
    )
    output_block_layout = make_zz_layout(
        (compute_block, dim_per_col), [0, 1], (32, 32)
    )

    def key_loop_extent(q_valid_value, local_key_blocks_value):
        if _conditional_key_loop_extent:
            return T.if_then_else(
                q_valid_value > 0, local_key_blocks_value, 0
            )
        return local_key_blocks_value

    @T.prim_func
    def main(
        Q: T.MeshTensor(qkv_shape, q_policy, dtype, layout=qkv_layout),  # type: ignore
        K: T.MeshTensor(qkv_shape, kv_policy, dtype, layout=qkv_layout),  # type: ignore
        V: T.MeshTensor(qkv_shape, kv_policy, dtype, layout=qkv_layout),  # type: ignore
        Output: T.MeshTensor(  # type: ignore
            qkv_shape, output_policy, dtype, layout=qkv_layout
        ),
        block_sparse_mask: T.MeshTensor(  # type: ignore
            mask_shape, mask_policy, mask_dtype, layout=mask_layout
        ),
        variable_block_sizes: T.MeshTensor(  # type: ignore
            block_sizes_shape,
            side_policy,
            index_dtype,
            layout=block_sizes_layout,
        ),
    ):
        with T.Kernel() as cid:
            local_heads, local_query_blocks, _, _ = Q.local_shape
            _, local_key_blocks, _, _ = K.local_shape
            core_row = cid // T.mesh_ncols()
            core_col = cid % T.mesh_ncols()

            block_sizes_shared = T.alloc_shared(
                block_sizes_shape, index_dtype, scope="shared.rsram"
            )
            mask_row_shared = T.alloc_shared(
                (block_capacity,),
                mask_dtype,
                scope="shared.rsram",
            )
            T.annotate_layout(
                {
                    block_sizes_shared: block_sizes_layout,
                    mask_row_shared: mask_row_layout,
                }
            )
            T.copy(variable_block_sizes, block_sizes_shared)

            q_tile = T.alloc_shared(
                (tile_block, dim), dtype, scope="shared.rsram"
            )
            q_gemm = T.alloc_shared((tile_block, dim), dtype)
            k_tile = T.alloc_shared(
                (tile_block, dim), dtype, scope="shared.rsram"
            )
            k_gemm = T.alloc_shared((tile_block, dim), dtype)
            v_tile = T.alloc_shared(
                (tile_block, dim), dtype, scope="shared.rsram"
            )
            v_gemm = T.alloc_shared((tile_block, dim), dtype)

            acc_s = T.alloc_shared(
                (tile_block, tile_block),
                accum_dtype,
                scope="shared.rsram",
            )
            prob_cast_local = T.alloc_shared(
                (tile_block, tile_block),
                dtype,
                scope="shared.rsram",
            )
            prob_cast = T.alloc_shared(
                (tile_block, tile_block), dtype
            )
            acc_o = T.alloc_shared(
                (tile_block, dim), accum_dtype, scope="shared.rsram"
            )

            scores_max = T.alloc_shared(
                (comm_vector_width,),
                accum_dtype,
                scope="shared.rsram",
            )
            scores_max_prev = T.alloc_shared(
                (comm_vector_width,),
                accum_dtype,
                scope="shared.rsram",
            )
            scores_scale = T.alloc_shared(
                (tile_block,), accum_dtype, scope="shared.rsram"
            )
            scores_sum = T.alloc_shared(
                (tile_block,), accum_dtype, scope="shared.rsram"
            )
            logsum = T.alloc_shared(
                (comm_vector_width,),
                accum_dtype,
                scope="shared.rsram",
            )

            max_dist = T.alloc_shared(
                (MESH_COLS, comm_vector_width),
                accum_dtype,
                scope="shared.rsram",
            )
            max_global = T.alloc_shared(
                (comm_vector_width,),
                accum_dtype,
                scope="shared.rsram",
            )
            logsum_dist = T.alloc_shared(
                (MESH_COLS, comm_vector_width),
                accum_dtype,
                scope="shared.rsram",
            )
            local_output_scale = T.alloc_shared(
                (tile_block,), accum_dtype, scope="shared.rsram"
            )
            denom_global = T.alloc_shared(
                (comm_vector_width,),
                accum_dtype,
                scope="shared.rsram",
            )
            o_dist = T.alloc_shared(
                (MESH_COLS, tile_block, dim_per_col),
                accum_dtype,
                scope="shared.rsram",
            )
            o_final = T.alloc_shared(
                (tile_block, dim_per_col),
                accum_dtype,
                scope="shared.rsram",
            )
            o_cast = T.alloc_shared(
                (tile_block, dim_per_col),
                dtype,
                scope="shared.rsram",
            )
            output_block_shared = T.alloc_shared(
                (compute_block, dim_per_col),
                dtype,
                scope="shared.rsram",
            )
            T.annotate_layout(
                {output_block_shared: output_block_layout}
            )
            q_len = T.alloc_var(index_dtype, init=0)
            k_len = T.alloc_var(index_dtype, init=0)
            q_valid = T.alloc_var(index_dtype, init=0)
            k_valid = T.alloc_var(index_dtype, init=0)
            mask_value = T.alloc_var(mask_dtype, init=0)

            for h in T.serial(local_heads):
                for qi in T.serial(local_query_blocks):
                    global_q = core_row * query_blocks_per_row + qi
                    q_len = block_sizes_shared[global_q]
                    T.copy(
                        block_sparse_mask[h, qi, :], mask_row_shared
                    )
                    T.fill(output_block_shared, 0)

                    for q_chunk in T.serial(compute_block // tile_block):
                        q_valid = T.max(
                            T.min(
                                q_len - q_chunk * tile_block,
                                tile_block,
                            ),
                            0,
                        )
                        T.copy(
                            Q[
                                h,
                                qi,
                                q_chunk
                                * tile_block : (q_chunk + 1)
                                * tile_block,
                                :,
                            ],
                            q_tile,
                        )
                        T.copy(q_tile, q_gemm)

                        T.fill(acc_o, 0)
                        T.fill(logsum, 0)
                        T.fill(scores_max, -T.infinity(accum_dtype))

                        for kj in T.Pipelined(
                            key_loop_extent(q_valid, local_key_blocks),
                            num_stages=num_stages,
                        ):
                            global_k = (
                                core_col * key_blocks_per_col + kj
                            )
                            mask_value = mask_row_shared[global_k]
                            k_len = block_sizes_shared[global_k]

                            if T.And(
                                q_valid > 0,
                                T.And(mask_value != 0, k_len > 0),
                            ):
                                for k_chunk in T.serial(
                                    T.ceildiv(k_len, tile_block)
                                ):
                                    k_valid = T.max(
                                        T.min(
                                            k_len
                                            - k_chunk * tile_block,
                                            tile_block,
                                        ),
                                        0,
                                    )
                                    if k_valid > 0:
                                        T.copy(
                                            K[
                                                h,
                                                kj,
                                                k_chunk
                                                * tile_block : (
                                                    k_chunk + 1
                                                )
                                                * tile_block,
                                                :,
                                            ],
                                            k_tile,
                                        )
                                        T.copy(
                                            V[
                                                h,
                                                kj,
                                                k_chunk
                                                * tile_block : (
                                                    k_chunk + 1
                                                )
                                                * tile_block,
                                                :,
                                            ],
                                            v_tile,
                                        )
                                        T.copy(k_tile, k_gemm)
                                        T.copy(v_tile, v_gemm)

                                        T.gemm(
                                            q_gemm,
                                            k_gemm,
                                            acc_s,
                                            clear_accum=True,
                                            transpose_B=True,
                                        )
                                        for row, col in T.Tiles(
                                            [tile_block, tile_block],
                                            parallel=True,
                                        ):
                                            acc_s[row, col] = (
                                                T.if_then_else(
                                                    T.And(
                                                        row < q_valid,
                                                        col < k_valid,
                                                    ),
                                                    acc_s[row, col],
                                                    -T.infinity(
                                                        accum_dtype
                                                    ),
                                                )
                                            )

                                        T.copy(
                                            scores_max,
                                            scores_max_prev,
                                        )
                                        T.fill(
                                            scores_max,
                                            -T.infinity(accum_dtype),
                                        )
                                        T.reduce_max(
                                            acc_s,
                                            scores_max[0:tile_block],
                                            dim=1,
                                            clear=False,
                                        )
                                        for row in T.Tiles(
                                            [tile_block], parallel=True
                                        ):
                                            scores_max[row] = T.max(
                                                scores_max[row],
                                                scores_max_prev[row],
                                            )
                                            scores_scale[row] = (
                                                T.if_then_else(
                                                    row < q_valid,
                                                    T.exp2(
                                                        (
                                                            scores_max_prev[
                                                                row
                                                            ]
                                                            - scores_max[
                                                                row
                                                            ]
                                                        )
                                                        * T.float32(scale)
                                                    ),
                                                    T.float32(0),
                                                )
                                            )
                                        for row, col in T.Tiles(
                                            [tile_block, tile_block],
                                            parallel=True,
                                        ):
                                            acc_s[row, col] = (
                                                T.if_then_else(
                                                    T.And(
                                                        row < q_valid,
                                                        col < k_valid,
                                                    ),
                                                    T.exp2(
                                                        (
                                                            acc_s[row, col]
                                                            - scores_max[
                                                                row
                                                            ]
                                                        )
                                                        * T.float32(scale)
                                                    ),
                                                    T.float32(0),
                                                )
                                            )
                                        T.reduce_sum(
                                            acc_s,
                                            scores_sum,
                                            dim=1,
                                        )
                                        for row in T.Tiles(
                                            [tile_block], parallel=True
                                        ):
                                            logsum[row] = (
                                                T.if_then_else(
                                                    row < q_valid,
                                                    logsum[row]
                                                    * scores_scale[row]
                                                    + scores_sum[row],
                                                    T.float32(0),
                                                )
                                            )
                                        for row, col in T.Tiles(
                                            [tile_block, tile_block],
                                            parallel=True,
                                        ):
                                            prob_cast_local[
                                                row, col
                                            ] = T.Cast(
                                                dtype,
                                                acc_s[row, col],
                                            )
                                        T.copy(
                                            prob_cast_local,
                                            prob_cast,
                                        )

                                        for row, col in T.Tiles(
                                            [tile_block, dim],
                                            parallel=True,
                                        ):
                                            acc_o[row, col] = (
                                                T.if_then_else(
                                                    row < q_valid,
                                                    acc_o[row, col]
                                                    * scores_scale[row],
                                                    T.float32(0),
                                                )
                                            )
                                        T.gemm(
                                            prob_cast,
                                            v_gemm,
                                            acc_o,
                                        )

                        # Merge this Q tile's states from all key shards.
                        T.comm.all_gather(
                            scores_max, max_dist, direction="h"
                        )
                        T.reduce_max(
                            max_dist, max_global, dim=0, clear=True
                        )
                        T.comm.all_gather(
                            logsum, logsum_dist, direction="h"
                        )
                        for peer in T.serial(MESH_COLS):
                            for row in T.Tiles(
                                [tile_block], parallel=True
                            ):
                                logsum_dist[peer, row] = (
                                    T.if_then_else(
                                        logsum_dist[peer, row]
                                        > T.float32(0),
                                        logsum_dist[peer, row]
                                        * T.exp2(
                                            (
                                                max_dist[peer, row]
                                                - max_global[row]
                                            )
                                            * T.float32(scale)
                                        ),
                                        T.float32(0),
                                    )
                                )
                        T.reduce_sum(
                            logsum_dist,
                            denom_global,
                            dim=0,
                            clear=True,
                        )

                        for row in T.Tiles(
                            [tile_block], parallel=True
                        ):
                            local_output_scale[row] = T.if_then_else(
                                logsum[row] > T.float32(0),
                                T.exp2(
                                    (
                                        scores_max[row]
                                        - max_global[row]
                                    )
                                    * T.float32(scale)
                                ),
                                T.float32(0),
                            )
                        for row, col in T.Tiles(
                            [tile_block, dim], parallel=True
                        ):
                            acc_o[row, col] *= local_output_scale[row]

                        for d_tile in T.serial(MESH_COLS):
                            T.comm.all_gather(
                                acc_o[
                                    :,
                                    d_tile
                                    * dim_per_col : (d_tile + 1)
                                    * dim_per_col,
                                ],
                                o_dist,
                                direction="h",
                            )
                            T.reduce_sum(
                                o_dist, o_final, dim=0, clear=True
                            )
                            for row, col in T.Tiles(
                                [tile_block, dim_per_col],
                                parallel=True,
                            ):
                                o_cast[row, col] = T.Cast(
                                    dtype,
                                    T.if_then_else(
                                        denom_global[row]
                                        > T.float32(0),
                                        o_final[row, col]
                                        / denom_global[row],
                                        T.float32(0),
                                    ),
                                )
                            if core_col == d_tile:
                                for row, col in T.Tiles(
                                    [tile_block, dim_per_col],
                                    parallel=True,
                                ):
                                    output_block_shared[
                                        q_chunk * tile_block + row,
                                        col,
                                    ] = o_cast[row, col]

                    T.copy(output_block_shared, Output[h, qi, :, :])

    return main


@tilelang.jit(target="sunmmio", execution_backend="sunmmio_sunsim")
def block_sparse_attn_var_block_dynamic(
    heads=1,
    num_blocks=193,
    block_capacity=256,
    logical_block=16,
    compute_block=32,
    tile_block=32,
    dim=128,
    num_stages=0,
    dtype=T.bfloat16,
    accum_dtype=T.float32,
    index_dtype=T.int32,
    mask_dtype=T.int32,
):
    """JIT-compile variable-block sparse attention for sunsim."""
    return block_sparse_attn_var_block_kernel(
        heads=heads,
        num_blocks=num_blocks,
        block_capacity=block_capacity,
        logical_block=logical_block,
        compute_block=compute_block,
        tile_block=tile_block,
        dim=dim,
        num_stages=num_stages,
        dtype=dtype,
        accum_dtype=accum_dtype,
        index_dtype=index_dtype,
        mask_dtype=mask_dtype,
    )


def make_variable_block_sizes(
    block_sizes,
    *,
    num_blocks,
    block_capacity,
    logical_block,
):
    """Validate logical block lengths and pad them to physical capacity."""
    block_sizes = tuple(int(size) for size in block_sizes)
    if not 0 < num_blocks <= block_capacity:
        raise ValueError("num_blocks must be in [1, block_capacity]")
    if len(block_sizes) != num_blocks:
        raise ValueError("block_sizes must contain exactly num_blocks entries")
    if any(size < 0 or size > logical_block for size in block_sizes):
        raise ValueError("each block size must be in [0, logical_block]")

    padded = np.zeros((block_capacity,), dtype=np.int32)
    padded[:num_blocks] = block_sizes
    return padded


def make_test_inputs(
    *,
    heads,
    block_sizes,
    sparse_edges,
    num_blocks,
    block_capacity,
    logical_block,
    compute_block,
    dim,
    seed,
):
    """Create BF16 physical tensors with nonzero data in padding rows."""
    if logical_block > compute_block:
        raise ValueError("logical_block cannot exceed compute_block")
    sizes = make_variable_block_sizes(
        block_sizes,
        num_blocks=num_blocks,
        block_capacity=block_capacity,
        logical_block=logical_block,
    )
    rng = np.random.default_rng(seed)
    shape = (heads, block_capacity, compute_block, dim)
    Q = rng.standard_normal(shape).astype(np.float32).astype(
        ml_dtypes.bfloat16
    )
    K = rng.standard_normal(shape).astype(np.float32).astype(
        ml_dtypes.bfloat16
    )
    V = rng.standard_normal(shape).astype(np.float32).astype(
        ml_dtypes.bfloat16
    )
    mask = np.zeros(
        (heads, block_capacity, block_capacity), dtype=np.int32
    )
    for head, query_block, key_block in sparse_edges:
        if not 0 <= head < heads:
            raise ValueError("sparse edge head is out of range")
        if not 0 <= query_block < num_blocks:
            raise ValueError("sparse edge query block is out of range")
        if not 0 <= key_block < num_blocks:
            raise ValueError("sparse edge key block is out of range")
        mask[head, query_block, key_block] = 1
    return Q, K, V, mask, sizes


def reference(
    Q: np.ndarray,
    K: np.ndarray,
    V: np.ndarray,
    block_sparse_mask: np.ndarray,
    variable_block_sizes: np.ndarray,
    *,
    num_blocks: int,
) -> np.ndarray:
    """Compute mathematical sparse attention in FP32.

    The reference intentionally uses one stable softmax over all visible keys;
    it does not reproduce the kernel's online or mesh-partial reduction order.
    """
    output = np.zeros(Q.shape, dtype=np.float32)
    scale = np.float32(1.0 / np.sqrt(Q.shape[-1]))

    for head in range(Q.shape[0]):
        for query_block in range(num_blocks):
            query_len = int(variable_block_sizes[query_block])
            if query_len == 0:
                continue

            visible_keys = [
                key_block
                for key_block in range(num_blocks)
                if block_sparse_mask[head, query_block, key_block] != 0
                and variable_block_sizes[key_block] > 0
            ]
            if not visible_keys:
                continue

            keys = np.concatenate(
                [
                    K[
                        head,
                        key_block,
                        : int(variable_block_sizes[key_block]),
                        :,
                    ].astype(np.float32)
                    for key_block in visible_keys
                ],
                axis=0,
            )
            values = np.concatenate(
                [
                    V[
                        head,
                        key_block,
                        : int(variable_block_sizes[key_block]),
                        :,
                    ].astype(np.float32)
                    for key_block in visible_keys
                ],
                axis=0,
            )
            queries = Q[
                head, query_block, :query_len, :
            ].astype(np.float32)
            scores = (queries @ keys.T) * scale
            scores -= np.max(scores, axis=1, keepdims=True)
            probabilities = np.exp(scores)
            probabilities /= np.sum(
                probabilities, axis=1, keepdims=True
            )
            output[head, query_block, :query_len, :] = (
                probabilities @ values
            )

    return output


def _metrics(
    actual: np.ndarray,
    expected: np.ndarray,
    *,
    rtol: float,
    atol: float,
) -> Metrics:
    actual_f32 = actual.astype(np.float32)
    expected_f32 = expected.astype(np.float32)
    abs_diff = np.abs(actual_f32 - expected_f32)
    rel_diff = np.zeros_like(abs_diff)
    np.divide(
        abs_diff,
        np.abs(expected_f32),
        out=rel_diff,
        where=expected_f32 != 0,
    )
    rel_diff[(expected_f32 == 0) & (abs_diff != 0)] = np.inf
    exact_mismatch = actual_f32 != expected_f32
    out_of_tolerance = abs_diff > (
        atol + rtol * np.abs(expected_f32)
    )
    return Metrics(
        max_abs=float(abs_diff.max(initial=0.0)),
        max_rel=float(rel_diff.max(initial=0.0)),
        bitwise_equal=not np.any(exact_mismatch),
        mismatched_elements=int(np.count_nonzero(exact_mismatch)),
        out_of_tolerance_elements=int(
            np.count_nonzero(out_of_tolerance)
        ),
    )


def run_and_verify(
    *,
    heads=1,
    block_sizes=None,
    sparse_edges=(
        (0, 0, 0),
        (0, 0, 64),
        (0, 0, 128),
        (0, 0, 192),
        (0, 1, 192),
    ),
    num_blocks=193,
    block_capacity=256,
    logical_block=16,
    compute_block=32,
    tile_block=32,
    dim=128,
    num_stages=0,
    timeout=600.0,
    # Calibrated against the FP32 mathematical reference. This includes BF16
    # probability/output quantization and the mesh-partial online reduction.
    rtol=1e-2,
    atol=2e-3,
    seed=0,
):
    """Run on gem5 and compare BF16 output with FP32 sparse attention."""
    if block_sizes is None:
        sizes = [0] * num_blocks
        for block, size in (
            (0, 5),
            (1, 7),
            (64, 11),
            (128, 13),
            (192, 3),
        ):
            if block < num_blocks:
                sizes[block] = min(size, logical_block)
        block_sizes = tuple(sizes)

    Q, K, V, mask, variable_block_sizes = make_test_inputs(
        heads=heads,
        block_sizes=block_sizes,
        sparse_edges=sparse_edges,
        num_blocks=num_blocks,
        block_capacity=block_capacity,
        logical_block=logical_block,
        compute_block=compute_block,
        dim=dim,
        seed=seed,
    )
    expected = reference(
        Q,
        K,
        V,
        mask,
        variable_block_sizes,
        num_blocks=num_blocks,
    )

    kernel = block_sparse_attn_var_block_dynamic(
        heads=heads,
        num_blocks=num_blocks,
        block_capacity=block_capacity,
        logical_block=logical_block,
        compute_block=compute_block,
        tile_block=tile_block,
        dim=dim,
        num_stages=num_stages,
    )

    q_placement = [sunsim.S(1), sunsim.R()]
    kv_placement = [sunsim.R(), sunsim.S(1)]
    output_placement = [sunsim.S(1), sunsim.S(3)]
    mask_placement = [sunsim.S(1), sunsim.R()]
    side_placement = [sunsim.R(), sunsim.R()]
    qkv_layout = sunsim.Layout.zz(block_dims=(2, 3))
    mask_layout = sunsim.Layout.nd()
    side_layout = sunsim.Layout.nd()
    output = sunsim.Output(
        Q.shape,
        ml_dtypes.bfloat16,
        placement=output_placement,
        layout=qkv_layout,
    )

    result = kernel(
        sunsim.Input(Q, placement=q_placement, layout=qkv_layout),
        sunsim.Input(K, placement=kv_placement, layout=qkv_layout),
        sunsim.Input(V, placement=kv_placement, layout=qkv_layout),
        output,
        sunsim.Input(mask, placement=mask_placement, layout=mask_layout),
        sunsim.Input(
            variable_block_sizes,
            placement=side_placement,
            layout=side_layout,
        ),
        mesh=driver.get_sunmmio_device_mesh_config(),
        timeout=timeout,
    )

    metrics = _metrics(output.data, expected, rtol=rtol, atol=atol)
    np.testing.assert_allclose(
        output.data.astype(np.float32),
        expected,
        rtol=rtol,
        atol=atol,
    )
    return result, metrics


def autotune_tile_blocks(
    tile_blocks=(32, 64, 128),
    **run_kwargs,
):
    """Verify candidates and rank successful runs by deterministic cycles.

    A candidate that fails validation, compilation, or simulation is returned
    after successful runs with ``error`` populated and no cycle measurement.
    """
    if "tile_block" in run_kwargs:
        raise ValueError(
            "pass tile candidates through tile_blocks, not tile_block"
        )
    candidates = tuple(dict.fromkeys(int(tile) for tile in tile_blocks))
    if not candidates:
        raise ValueError("tile_blocks must contain at least one candidate")

    measurements = []
    for tile_block in candidates:
        try:
            result, metrics = run_and_verify(
                tile_block=tile_block,
                **run_kwargs,
            )
            if result.stats is None:
                raise RuntimeError("gem5 did not emit cycle statistics")
            measurements.append(
                AutotuneResult(
                    tile_block=tile_block,
                    cycles=result.stats.cycles,
                    instructions=result.stats.instructions,
                    metrics=metrics,
                )
            )
        except Exception as error:
            measurements.append(
                AutotuneResult(
                    tile_block=tile_block,
                    cycles=None,
                    instructions=None,
                    metrics=None,
                    error=f"{type(error).__name__}: {error}",
                )
            )
    return tuple(
        sorted(
            measurements,
            key=lambda item: (
                not item.succeeded,
                item.cycles if item.cycles is not None else 0,
            ),
        )
    )
