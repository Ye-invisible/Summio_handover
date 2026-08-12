# Final pipeline visualization

Unified planning and measured-gem5 visualization for serial, greedy, and ILP
final-test runs. Run every command below from the `tilelang-samples` repository
root so the `validation` package and case artifacts are available.

## Requirements

- Python 3.10+
- `matplotlib`, `numpy`
- `pytest` only for running the bundled tests
- A completed final-test case directory
- An existing gem5 operation trace, or a completed `sunsim_run_*` directory
  from which a debug trace can be generated

Generate plots from an existing operation trace:

```bash
python -m validation.visual.analyze \
  --case-dir samples/final_test/out_pipeline/gemm_dynamic/greedy_stage2 \
  --trace path/to/operation_trace.log \
  --num-iterations 4 \
  --output-dir samples/final_test/visual_outputs/gemm_dynamic_greedy
```

Rerun gem5 with operation tracing when the trace is absent:

```bash
python -m validation.visual.analyze \
  --case-dir samples/final_test/out_pipeline/gemm_dynamic/ilp_stage2 \
  --run-dir build/sunsim_run_xxxx \
  --trace-if-missing \
  --num-iterations 4
```

By default all PNG, CSV, JSON, and stats-verification outputs are written to
`CASE_DIR/visual`. Use `--output-dir` to choose another location.

Generate all non-sparse serial/greedy/ILP plots:

```bash
python -m validation.visual.analyze_all \
  --pipeline-root samples/final_test/out_pipeline \
  --build-root build \
  --output-root samples/final_test/visual_outputs/pipeline_debug \
  --num-iterations 4 \
  --exclude-kernel block_sparse_attention
```

## Iteration semantics

The tool does not infer source iterations from event time. It reads the maximum
command sequence from `01a_pipeline_annotations.json`, verifies that command
IDs are dense, and expands prologue/body/epilogue orders into unique
`(source_iteration, command_id)` identities.

- ILP timing and resources come from `ilp_solution.json`; source-iteration
  colors come from annotation orders.
- Greedy identities come from annotation plus `prologue.log`, `body.log`, and
  `epilogue.log`.
- Serial repeats the same kernel command template in observed execution order.
- VC instructions are paired from MinorExecute issue/completion records. A
  static PC-block occurrence receives a color only when it maps to a planned
  vector-command occurrence; unresolved activity remains visible in gray.

## Outputs

The measured outputs use separate command, instruction, and transaction layers:

- `measured_engine_commands.png`: ODMA command issue-to-completion, TensorCore
  `tcStart`-to-`Calc done`, and mapped/gray VC command activity.
- `measured_vc_instructions.png`: raw paired MinorExecute instructions on one
  lane per configured vector FU.
- `measured_memory_transactions.png`: one marker for every LVSRAM/DRAMCtrl
  `Action: ReadReq/WriteReq`; it does not stretch a command across an inferred
  SRAM busy interval.
- `engine_events.csv`, `vector_instructions.csv`, and
  `memory_transactions.csv`: parsed records including mapping source, source
  iteration, cycles, addresses, byte counts, ports, and banks.
- `planned_ilp.png`: exact solved ILP window (`0..makespan`).
- `planned_ilp_unrolled.png`: repeated view with horizon
  `makespan + (num_iterations - 1) * II`.
- `mapping_summary.json`: mapped and gray/unmapped command counts.
- `trace_stats_verification.json`: semantic comparison with the original run.

New traces are collected with
`Exec,MinorExecute,ODMA,TensorCore,VLSU,TCM,LVSRAM,DRAMCtrl`.
Older ODMA/TensorCore-only traces remain readable, but correctly produce no
vector or memory-transaction output.

## Verification

```bash
pytest -q samples/final_test/visual
```
