# Sunmmio Greedy/ILP Pipeline PR Description

This document serves as the PR description, configuration reference, and validation guide. In this document, "compiler defaults" refer to the current TileLang implementation, while "final-test values" come from `samples/final_test/pipeline_utils.py`. These two sets of values must be distinguished.

## 1. PR Summary

This PR completes two selectable software pipelines for the Sunmmio backend:

- **Greedy Pipeline**: Quickly generates an executable schedule using dependency analysis, critical-path priorities, and list scheduling, while searching for an SRAM ping-pong bank coloring.
- **ILP Pipeline**: Models command latency, resource exclusion, loop-carried dependencies, and SRAM bank/port conflicts as an integer program. It first finds the minimum feasible II and then optimizes the makespan.

Both pipelines share the same frontend entry point and backend injection framework, while retaining the serial path as a correctness and performance baseline. The final-test suite can build serial, greedy, and ILP variants independently and preserve the IR before and after planning, NPU-IR input, final MLIR/LLVM IR, gem5 results, and visualization data.

### 1.1 Scope of This Change

The core compiler changes are concentrated in:

- `src/transform/sunmmio_pipeline_planning.cc`: Greedy bank coloring, dynamic-extent/remainder scheduling, coverage validation, and diagnosable fallback.
- `src/transform/inject_sunmmio_pipeline.cc`: Dynamic epilogue injection, logical-iteration boundary guards, and a runtime serial branch for short loops.
- `src/transform/sunmmio_pipeline_planning_ilp.cc`: Problem-graph validation, fallback on infeasibility or validation failure, and pipeline-applied metadata.
- `src/transform/inject_sunmmio_pipeline_ilp.cc`: Out-of-bounds filtering for static and dynamic extents, plus runtime protection for short loops.
- `src/transform/sunmmio_pipeline_planning/stmt_read_write_collector.h`: Additional read/write-region collection for Vector Core reductions.
- `testing/python/transform/test_tilelang_transform_sunmmio_pipeline_strict_ilptest.py`: Regression assertions for runtime multiversioning and ping-pong phases.

The main goal of this implementation is not to pipeline every loop unconditionally. Instead, planners and injectors explicitly and diagnosably fall back to serial semantics when a loop does not satisfy their prerequisites.

### 1.2 Greedy vs. ILP

| Dimension | Greedy | ILP |
|---|---|---|
| Planner | Critical-path-driven list scheduling | Integer programming + HiGHS |
| Optimization objective | Minimize heuristic makespan among candidate bank colorings | Minimize feasible II first, then optimize makespan |
| Bank handling | Enumerate writer-phase colorings | Explicitly model banks, ports, flows, and residency intervals |
| Compilation overhead | Lower; suitable as the default path | Higher; suitable for offline tuning and comparison |
| Main artifacts | Loop scheduling annotations | Annotations + problem/solution JSON |
| Dynamic extent | Stage 2 supports a remainder-specific epilogue; short loops fall back at runtime | Command injection uses logical-iteration guards; short loops fall back at runtime |
| Failure handling | Return a serial loop with a reason at the planning, graph, or injection stage | Fall back when the graph is invalid, the model is infeasible, verification fails, or injection is unsafe |

### 1.3 Merge Criteria

Performance results from this PR are valid only when all three conditions below are met:

1. The planner sets `tl.sunmmio.pipeline.applied=True` and does not silently fall back.
2. Pipeline output passes validation against both the reference and the serial baseline.
3. Non-host stats from the gem5 trace rerun match those from the original run.

The full test matrix passed on 2026-07-22, with `mismatched=0` for all 12 serial/greedy/ILP cases. The two Block Sparse pipeline modes are correctness-preserving serial fallbacks and do not indicate that pipelining was applied. FlashAttention Greedy passes the current tolerance, but its error is noticeably larger than that of serial/ILP. See [pipeline_results.md](pipeline_results.md) for detailed data and planning diagrams.

## 2. Compilation Framework

```text
TileLang kernel
  |
  | T.Pipelined(..., num_stages=N)
  v
LowerAndLegalize_sunmmio + IfStmtBinding
  |
  +---------------- pipeline mode ----------------+
  |                                               |
  | greedy                                        | ilp
  v                                               v
SunmmioPipelinePlanning              SunmmioPipelinePlanningILP
  |                                               |
  | loop annotations                              | ILP problem/solution
  v                                               v
InjectSunmmioPipeline                InjectSunmmioPipelineILP
  |                                               |
  +---------------------+-------------------------+
                        v
             LowerOpaqueBlock / Simplify / Unroll
                        v
              pre-NPU-IR MLIR and device TIR
                        v
                  NPU-IR lowering
                        v
              final MLIR / LLVM / gem5
```

Only loops with a `num_stages` annotation enter a Sunmmio pipeline planner. Unsupported loops are not forcibly rewritten; their serial semantics are preserved. The compiler writes `tl.sunmmio.pipeline.applied`, `tl.sunmmio.pipeline.fallback_stage`, and `tl.sunmmio.pipeline.fallback_reason` on the loop. The current final-test suite additionally generates only one generic `pipeline_skipped.json` marker:

```json
{
  "mode": "greedy",
  "reason": "planner left the unsupported or dynamic loop sequential"
}
```

Read the loop annotations in `01_after_pipeline_planning_ir.py` or `02_final_injected_ir.py` for the detailed stage and reason. Current fallback reasons include `short_extent_unsupported`, `dynamic_version_count_unsupported`, `unsupported_statement`, `incomplete_access_info`, `ilp_infeasible`, and `schedule_verification_failed`. For Greedy, a dynamic extent with `num_stages=2` has a remainder-specific epilogue. Other stage counts fall back if the number of versions cannot be determined safely.

## 3. Greedy Pipeline

### 3.1 Planning Flow

1. Extract DMA, Tensor Core, Vector Core, and other commands from the target loop body.
2. Use the Hardware Mapper to determine execution resources and the Cost Model to estimate latency.
3. Build a single-iteration DDG from buffer read/write regions, retaining RAW and loop-carried dependencies.
4. Identify prefetch commands that can be executed early.
5. Identify intermediate buffers that require multiversioning to eliminate loop-carried false WAW/WAR dependencies.
6. Expand the scheduling window according to `num_stages` to form the prologue, steady-state body, and epilogue.
7. Enumerate ping-pong colorings for ASRAM/WSRAM writers and solve each coloring with critical-path-driven list scheduling.
8. Select the candidate with the smallest makespan. Break ties using the stable coloring-bit order.
9. Write the scheduling result back as loop annotations, then use `InjectSunmmioPipeline` to generate the final prologue/body/epilogue IR.

### 3.2 Greedy Output Annotations

The main fields include:

- `prologue_orders`: Command order during pipeline fill.
- `body_orders`: Command order overlapped across iterations in the steady state.
- `epilogue_orders`: Command order during pipeline drain.
- `iterations`: The stage count/unrolling window used by the planner.
- `versioned_buffers`: Buffers that require multiversioning.
- `runtime_bank_writer_phases`, `runtime_bank_reader_phases`: Runtime ping-pong bank phases.
- `coloring_total_candidates`: The theoretical total number of colorings.
- `coloring_evaluated_candidates`: The number actually evaluated after applying the `tl.sunmmio_faster` limit.

### 3.3 Greedy Characteristics

- Advantage: Fast compilation, straightforward failure modes, and suitability for routine default compilation.
- Tradeoff: Local heuristics do not guarantee a global optimum, and a small coloring budget may miss a better bank assignment.

## 4. ILP Pipeline

### 4.1 ILP Model

For each template command, the ILP planner models:

- Command start and end times.
- ODMA0, ODMA1, Tensor Core, and Vector Core resource occupancy.
- ASRAM/WSRAM input/output port occupancy.
- Intra-iteration and loop-carried dependencies.
- Producer/consumer flows for versioned buffers.
- Ping-pong bank selection, residency intervals, and capacity/port constraints.

The solving process is:

1. Derive the lower bound of the II search from resource lower bounds and the dependency critical path.
2. Run feasibility-only solves within the search window to find the minimum feasible II.
3. Fix the best II and continue minimizing the makespan.
4. Optionally perform stage shrinking: fix the II, try smaller stage counts, and re-optimize at the smallest feasible stage count.
5. Verify node-time, dependency, resource-slot, bank-slot, and bank-port constraints.
6. Generate prologue/body/epilogue orders and runtime bank/multiversion metadata.

### 4.2 ILP JSON

`ilp_problem.json` stores:

- `commands`: Command names, Cost Model latency, and resource sets.
- `dep_edges`: Dependency edges and iteration distances.
- `flows`: Buffer producers/consumers, banks, and read/write ports.
- `cap`: Resource capacities.
- `Tmax`: Upper bound of the solving timeline.

`ilp_solution.json` stores:

- `ii` and `makespan`.
- Absolute start time, slot, and iteration offset for each node.
- Start/end times for each resource phase.
- Flow-to-bank assignments.
- `verify.ok` and the results of each constraint check.

When drawing a multi-iteration Gantt chart, treat the entire solution as one modulo-schedule template and shift it as a whole by `repeat * II` for every repetition. Do not add `node.iteration` to the color index again.

### 4.3 ILP Characteristics

- Advantage: Resources, dependencies, and bank conflicts are considered in one model, producing a verifiable II/makespan.
- Tradeoff: Problem size and solve time are higher than for Greedy. Cost Model scaling, stage count, and dynamic control flow directly affect model quality.

## 5. Configuration Reference

### 5.1 PassConfig

| Configuration key | Type/allowed values | Compiler default | final-test value | Description |
|---|---|---:|---:|---|
| `tl.disable_sunmmio_pipeline` | `bool` | `False` | Not explicitly set | Skip planning and injection when `True`. |
| `tl.sunmmio_pipeline_mode` | `"greedy"` / `"ilp"` | `"greedy"` | Set according to the test mode | Select the planner and corresponding injector. An invalid string raises an error. |
| `tl.sunmmio_faster` | `int` | Greedy=`-1`; ILP=auto | greedy=`10`; ILP=`50` | For Greedy, the maximum number of colorings to evaluate; it must be `-1` or a positive integer, where `-1` means exhaustive search. For ILP, the Cost Model latency scaling factor; it is selected automatically when unset or non-positive. A larger positive value produces smaller normalized latencies. |
| `tl.sunmmio_ilp_stage_shrink` | `bool` | `False` | `False` | Whether ILP should fix the II and try smaller stage counts after solving at the original stage count. |
| `tl.sunmmio_ilp_multiversion_lifetime_pruning` | `bool` | `True` | `True` | Remove unnecessary runtime buffer versions according to their scheduled lifetimes. When disabled, retain all theoretically required versions. |

Current final-test configuration:

```python
def pass_configs(mode: str) -> dict:
    if mode == "serial":
        return {}
    return {
        PassConfigKey.TL_SUNMMIO_PIPELINE_MODE: mode,
        PassConfigKey.TL_SUNMMIO_FASTER: 10 if mode == "greedy" else 50,
        PassConfigKey.TL_SUNMMIO_ILP_STAGE_SHRINK: False,
        PassConfigKey.TL_SUNMMIO_ILP_MULTIVERSION_LIFETIME_PRUNING: True,
    }
```

### 5.2 `num_stages`

`num_stages` is a kernel-level configuration, not a PassConfig:

```python
for k in T.Pipelined(loop_extent, num_stages=2):
    ...
```

- The compiler requires a positive integer.
- The final-test suite runs only stage 2 by default.
- `FINAL_PIPELINE_STAGES` accepts comma-separated values, each `>= 2`, for example `2,3,4`.
- A larger stage count expands the cross-iteration scheduling space, but also increases the multiversion dimension, SRAM pressure, and ILP size.
- Stage 3/4 should be added to default CI only after the corresponding rank-3/multiversion NPU-IR lowering is fully supported.

## 6. Recommended Configurations

### Fast Routine Compilation

```python
{
    PassConfigKey.TL_SUNMMIO_PIPELINE_MODE: "greedy",
    PassConfigKey.TL_SUNMMIO_FASTER: 10,
}
```

### Exhaustive Greedy Coloring Search

```python
{
    PassConfigKey.TL_SUNMMIO_PIPELINE_MODE: "greedy",
    PassConfigKey.TL_SUNMMIO_FASTER: -1,
}
```

Use this only when the number of coloring variables is small; the candidate count is `2^N`.

### Current final-test ILP Configuration

```python
{
    PassConfigKey.TL_SUNMMIO_PIPELINE_MODE: "ilp",
    PassConfigKey.TL_SUNMMIO_FASTER: 50,
    PassConfigKey.TL_SUNMMIO_ILP_STAGE_SHRINK: False,
    PassConfigKey.TL_SUNMMIO_ILP_MULTIVERSION_LIFETIME_PRUNING: True,
}
```

After changing the ILP `faster` value, recheck the latencies in `ilp_problem.json`, the final II, gem5 cycles, and numerical correctness. This option does more than simply make solving faster.

## 7. final-test Structure

The tests cover four kernels:

- `gemm_dynamic`
- `attn_gemm`
- `flash_attention`
- `block_sparse_attention`

Each kernel independently generates:

```text
samples/final_test/out_pipeline/<kernel>/
  serial/
  greedy_stage2/
  ilp_stage2/
```

The serial variant uses a non-pipelined kernel as the baseline. Greedy and ILP use the same inputs, reference, and tile-level error checks. A pipeline `summary.json` can calculate `speedup_vs_serial` only after the serial variant has been run.

## 8. Running the Tests

Run the following from the repository root in the development container:

```bash
make env
source build/env.sh
```

List the tests:

```bash
pytest samples/final_test/tests/test_pipeline.py --collect-only -q
```

The recommended order is baseline, Greedy, then ILP:

```bash
pytest samples/final_test/tests/test_pipeline.py -v -s -k 'gemm_dynamic__serial'
pytest samples/final_test/tests/test_pipeline.py -v -s -k 'gemm_dynamic__greedy_stage2'
pytest samples/final_test/tests/test_pipeline.py -v -s -k 'gemm_dynamic__ilp_stage2'
```

Run additional stage counts:

```bash
FINAL_PIPELINE_STAGES=2,3,4 \
pytest samples/final_test/tests/test_pipeline.py -v -s \
  -k 'gemm_dynamic__ilp_stage3'
```

Validate planning/injection without running gem5:

```bash
pytest samples/final_test/tests/test_pipeline_passes.py -v -s
```

## 9. Artifacts for Each Case

| File | Generation condition | Meaning |
|---|---|---|
| `config.json` | All cases | Kernel shape, block size, mode, and stage count. |
| `00_before_pipeline_ir.py` | All cases | TIR after Sunmmio legalization and before the pipeline planner. |
| `01_after_pipeline_planning_ir.py` | Greedy/ILP | TIR returned by the planner, including success annotations or fallback metadata. |
| `01a_pipeline_annotations.json` | Pipeline applied | Scheduling and bank annotations extracted from the target loop. |
| `02_final_injected_ir.py` | All cases | TIR after injection; serial semantics should be preserved on fallback. |
| `pipeline_skipped.json` | Pipeline not applied | Generic fallback marker; use the IR loop annotations for the detailed stage/reason. |
| `ilp_problem.json` | ILP and successful model export | Commands, resources, dependencies, flows, and capacity constraints. |
| `ilp_solution.json` | ILP and successful solve | II, makespan, node/phase timing, bank assignments, and verification results. |
| `02b_pre_npuir_device.tir` | Backend compilation entered successfully | Device TIR passed to NPU-IR. |
| `03_pre_npuir.mlir` | NPU-IR entered successfully | MLIR source saved before NPU-IR processing. |
| `03_final_npuir.mlir` | NPU-IR successful | Final MLIR after NPU-IR processing. |
| `04_final_npuir_llvm.ll` | LLVM lowering successful | Final LLVM IR. |
| `runtime_outputs.npz` | gem5 execution successful | Actual/reference arrays. |
| `runtime_tile_report.json` | gem5 execution successful | Global and per-tile errors. |
| `summary.json` | Case completed | Summary of cycles, speedup over serial, and numerical results. |

## 10. Current Known Limitations

- A dynamic extent or a statement not yet supported by the planner may cause a serial fallback. Always check `pipeline_skipped.json`, `tl.sunmmio.pipeline.applied`, and the fallback annotations in the IR.
- Both Greedy and ILP for Block Sparse Attention fall back to serial due to `unsupported_statement`. Passing tests prove that fallback is correct; they do not prove that the pipeline was applied.
- Stage 3/4 depends on NPU-IR rank-3 multiversion lowering and should not currently be part of the default CI configuration.
- A normalized Cost Model slot is not a gem5 cycle. An ILP Gantt chart represents only the planned ordering and resource overlap; actual latency must be determined from gem5 traces/stats.
- VC or SRAM/DRAM transactions cannot be recovered when gem5 debug flags are incomplete. The visualization tool does not fabricate missing events.
