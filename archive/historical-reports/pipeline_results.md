# Final Pipeline Test Results

## Summary

`pytest -q samples/final_test/tests/test_pipeline.py -s -rs` completed successfully. All 12 serial/greedy/ILP cases report `mismatched=0`.

![Runtime cycles](../visual_outputs/pipeline_full_20260722/runtime_cycles.png)

![Speedup](../visual_outputs/pipeline_full_20260722/speedup_vs_serial.png)

![Numerical validation](../visual_outputs/pipeline_full_20260722/numerical_validation.png)

## Results

| Kernel | Mode | Pipeline | Cycles | Speedup | Change vs serial | Max abs | Mean abs | Mismatched |
|---|---|---|---:|---:|---:|---:|---:|---:|
| attn_gemm | serial | baseline | 18,659 | - | - | 0.0625 | 6.65562e-05 | 0 |
| attn_gemm | greedy | applied | 18,978 | 0.9832x | -1.71% | 0.0625 | 6.65562e-05 | 0 |
| attn_gemm | ilp | applied | 18,362 | 1.0162x | +1.59% | 0.0625 | 6.65562e-05 | 0 |
| flash_attention | serial | baseline | 96,701 | - | - | 0.00390625 | 2.64214e-05 | 0 |
| flash_attention | greedy | applied | 101,762 | 0.9503x | -5.23% | 0.0810547 | 0.00671076 | 0 |
| flash_attention | ilp | applied | 95,319 | 1.0145x | +1.43% | 0.00390625 | 2.64214e-05 | 0 |
| gemm_dynamic | serial | baseline | 40,035 | - | - | 0.00304031 | 0.000409973 | 0 |
| gemm_dynamic | greedy | applied | 37,281 | 1.0739x | +6.88% | 0.00304031 | 0.000409973 | 0 |
| gemm_dynamic | ilp | applied | 36,050 | 1.1105x | +9.95% | 0.00304031 | 0.000409973 | 0 |

## Planned Schedules

### attn_gemm

- `greedy`: Cost Model timing Gantt.

![attn_gemm greedy](../visual_outputs/pipeline_full_20260722/attn_gemm_greedy_planned.png)

- `ilp`: normalized ILP Gantt.

![attn_gemm ilp](../visual_outputs/pipeline_full_20260722/attn_gemm_ilp_planned.png)


### flash_attention

- `greedy`: Cost Model timing Gantt.

![flash_attention greedy](../visual_outputs/pipeline_full_20260722/flash_attention_greedy_planned.png)

- `ilp`: normalized ILP Gantt.

![flash_attention ilp](../visual_outputs/pipeline_full_20260722/flash_attention_ilp_planned.png)


### gemm_dynamic

- `greedy`: Cost Model timing Gantt.

![gemm_dynamic greedy](../visual_outputs/pipeline_full_20260722/gemm_dynamic_greedy_planned.png)

- `ilp`: normalized ILP Gantt.

![gemm_dynamic ilp](../visual_outputs/pipeline_full_20260722/gemm_dynamic_ilp_planned.png)


## Analysis

- **GEMM benefits most:** greedy reduces cycles by 6.88%, while ILP reduces them by 9.95%. The ILP result is 1,231 cycles faster than greedy, showing that the global resource/bank model finds a better overlap.
- **Attention GEMM is sensitive to scheduling quality:** greedy is 1.71% slower than serial, while ILP is 1.59% faster. A valid pipeline schedule is therefore not automatically a runtime improvement.
- **FlashAttention shows the same trend more strongly:** greedy is 5.23% slower, while ILP is 1.43% faster. All modes pass the configured tolerance (`mismatched=0`), but Greedy's max error is about 20.7x and mean error about 254x the serial/ILP value. This numerical degradation warrants separate review.
- **ILP solutions are internally verified:** the three applied ILP cases have `verify.ok=true`; their II/makespan are GEMM 6/8, Attention GEMM 12/18, and FlashAttention 34/52.

## Measured Command Timelines

The following figures are parsed from fresh gem5 operation traces. Each trace rerun was checked against its original `stats.txt`; all 7,907 semantic fields match. Bars show the actual engine execution interval in cycles. For ODMA this is `dmaPreProc -> dmaEventDone`; `createDmaCmd` is only submission and its queue delay is recorded separately. Therefore overlap between different rows is measured hardware parallelism, while commands on the same engine do not overlap. These are observed paired engine events, not a complete command timeline when VC events are unavailable.

### GEMM Greedy

The first source iteration expands to 49 engine commands (17 ODMA0, 16 ODMA1, and 16 TC). Therefore the first-30-command view legitimately contains only `iter 0`; iteration coloring changes after command 49. ODMA0 overlaps TC and ODMA1 repeatedly, unlike the old ordinal Greedy plot.

![GEMM Greedy measured commands](../visual_outputs/pipeline_full_20260722/measured_all/gemm_dynamic_greedy/measured_engine_commands.png)

### GEMM ILP

![GEMM ILP measured commands](../visual_outputs/pipeline_full_20260722/measured_all/gemm_dynamic_ilp/measured_engine_commands.png)

### Attention GEMM ILP

![Attention GEMM ILP measured commands](../visual_outputs/pipeline_full_20260722/measured_all/attn_gemm_ilp/measured_engine_commands.png)

The measured command label is only mapped to an ILP `cmd_N` when the event cardinality proves a one-to-one correspondence. A compiler command that lowers to multiple hardware operations remains unmapped instead of receiving a misleading command ID.

## All Measured Cases

Each row uses the same first-30-command window. Its memory figure is cropped to exactly that window. Greedy and ILP planned schedules are shown above; Serial has no planner schedule.

### First-30-Command Window Comparison

| Kernel | Serial cycles | Greedy cycles | ILP cycles |
|---|---:|---:|---:|
| attn_gemm | 3,110 | 3,213 | 3,026 |
| flash_attention | 19,411 | 20,386 | 19,112 |
| gemm_dynamic | 1,284 | 1,155 | 1,164 |

This fixed-count comparison is local rather than a full-runtime speedup metric. It shows whether the planned overlap survives lowering and hardware queues. Planner time units are not assumed to equal gem5 cycles; comparison is structural (resource order and overlap), while runtime cycles above provide the end-to-end performance result.

The VC lane is retained in every command figure, but the current measured traces were captured with `Exec` rather than `MinorExecute`. They therefore contain vector commits and VLSU traffic, but not paired execute-stage events. A validation rerun confirms that `MinorExecute` emits paired micro-op events. Those events still lack the compiler's high-level `cmd_N` boundary, so grouping them into planned VC commands would be ambiguous without explicit begin/end markers inserted before NPUIR lowering. The large FlashAttention gaps in the current observed-event figures must not be interpreted as fully idle hardware.

### attn_gemm

#### serial

![attn_gemm serial commands](../visual_outputs/pipeline_full_20260722/measured_all/attn_gemm_serial/measured_engine_commands.png)

![attn_gemm serial memory](../visual_outputs/pipeline_full_20260722/measured_all/attn_gemm_serial/measured_memory_transactions.png)

#### greedy

![attn_gemm greedy commands](../visual_outputs/pipeline_full_20260722/measured_all/attn_gemm_greedy/measured_engine_commands.png)

![attn_gemm greedy memory](../visual_outputs/pipeline_full_20260722/measured_all/attn_gemm_greedy/measured_memory_transactions.png)

#### ilp

![attn_gemm ilp commands](../visual_outputs/pipeline_full_20260722/measured_all/attn_gemm_ilp/measured_engine_commands.png)

![attn_gemm ilp memory](../visual_outputs/pipeline_full_20260722/measured_all/attn_gemm_ilp/measured_memory_transactions.png)

### flash_attention

#### serial

![flash_attention serial commands](../visual_outputs/pipeline_full_20260722/measured_all/flash_attention_serial/measured_engine_commands.png)

![flash_attention serial memory](../visual_outputs/pipeline_full_20260722/measured_all/flash_attention_serial/measured_memory_transactions.png)

#### greedy

![flash_attention greedy commands](../visual_outputs/pipeline_full_20260722/measured_all/flash_attention_greedy/measured_engine_commands.png)

![flash_attention greedy memory](../visual_outputs/pipeline_full_20260722/measured_all/flash_attention_greedy/measured_memory_transactions.png)

#### ilp

![flash_attention ilp commands](../visual_outputs/pipeline_full_20260722/measured_all/flash_attention_ilp/measured_engine_commands.png)

![flash_attention ilp memory](../visual_outputs/pipeline_full_20260722/measured_all/flash_attention_ilp/measured_memory_transactions.png)

### gemm_dynamic

#### serial

![gemm_dynamic serial commands](../visual_outputs/pipeline_full_20260722/measured_all/gemm_dynamic_serial/measured_engine_commands.png)

![gemm_dynamic serial memory](../visual_outputs/pipeline_full_20260722/measured_all/gemm_dynamic_serial/measured_memory_transactions.png)

#### greedy

![gemm_dynamic greedy commands](../visual_outputs/pipeline_full_20260722/measured_all/gemm_dynamic_greedy/measured_engine_commands.png)

![gemm_dynamic greedy memory](../visual_outputs/pipeline_full_20260722/measured_all/gemm_dynamic_greedy/measured_memory_transactions.png)

#### ilp

![gemm_dynamic ilp commands](../visual_outputs/pipeline_full_20260722/measured_all/gemm_dynamic_ilp/measured_engine_commands.png)

![gemm_dynamic ilp memory](../visual_outputs/pipeline_full_20260722/measured_all/gemm_dynamic_ilp/measured_memory_transactions.png)

## Reproduction

```bash
python -m samples.final_test.visual.report \
  --pipeline-root samples/final_test/out_pipeline \
  --output-dir samples/final_test/visual_outputs/pipeline_full_20260722 \
  --report samples/final_test/document/pipeline_results.md
```
