# QKV GEMM greedy-stage2 profile

## Version

- Tilelang source, TVM, and libraries: `/workspace/Tilelang-ilp-offset-fix`
- Tilelang branch: `feature/sunmmio-ilp-pipeline`
- Tilelang commit: `b3f67a3641d5c523ae74006681ff3ee00dd9fb3f`
- Tilelang describe: `b3f67a36-dirty` (the worktree contains uncommitted changes)
- Tilelang package version: `0.1.8+cuda.gitb3f67a36`
- gem5: A4E commit `b386eb16`
- gem5-cli: `0.2.1`
- Profile: `a4e-800mhz-0720`, version `2026-07-20-m0.1`, 800 MHz
- Python: `3.10.12`
- tilelang-samples commit: `025096215dcbf201bc2c92cd918141d99e88975b` (`main`, dirty)

No `PYTHONPATH` override was used for the recorded runs. Both the Python package
and native libraries were loaded from the same Tilelang tree above.

## Runs

| Case | gem5 run | End-to-end cycles | Profiled kernel cycles | Kernel time |
| --- | --- | ---: | ---: | ---: |
| serial | `sunsim_run_0237` | 39,373 | 33,297 | 41,621.25 ns |
| greedy stage 2 | `sunsim_run_0238` | 42,124 | 36,048 | 45,060.00 ns |

Greedy is 2,751 kernel cycles slower, or 8.26% in the symbol-selected kernel
window. The end-to-end slowdown is 6.99%.

## Why greedy is slower

| Metric | Serial | Greedy stage 2 |
| --- | ---: | ---: |
| Tensor invocations | 256 | 256 |
| Tensor busy cycles | 9,728 | 9,728 |
| Completed MAC | 4,194,304 | 4,194,304 |
| DRAM bytes | 589,824 | 589,824 |
| RSRAM bytes | 1,966,080 | 1,966,080 |
| Architectural instructions | 7,805 | 8,310 |
| Trace IPC | 0.2344 | 0.2305 |
| Tensor busy fraction | 29.22% | 26.99% |
| Tensor window MAC/cycle | 125.97 | 116.35 |

The generated two-stage loop versions `x_rsram_stage`, `x_shared`, and
`w_shared`. Its six-command schedule contains two RSRAM-to-ASRAM copies and two
MMAs per pipeline window. The generated LLVM grows from 132 to 198 lines, while
sync/barrier/wait/fence matches grow from 12 to 32. For this small replicated
GEMM, the extra pipeline control and synchronization cost is larger than the
overlap benefit. Identical memory byte counts and Tensor busy cycles show that
this is overhead, not extra mathematical work or a bandwidth regression.

## Artifacts

- Planning graph: `samples/final_test/visual_outputs/qkv_gemm_b3f67a36/greedy_stage2/planned_greedy_order.png`
- Measured serial graph: `samples/final_test/visual_outputs/qkv_gemm_b3f67a36/serial/measured_vc_instructions.png`
- Measured greedy graph: `samples/final_test/visual_outputs/qkv_gemm_b3f67a36/greedy_stage2/measured_vc_instructions.png`
- Serial HTML: `samples/final_test/out_pipeline/qkv_gemm/serial/profile_report_b386eb16/report.html`
- Greedy HTML: `samples/final_test/out_pipeline/qkv_gemm/greedy_stage2/profile_report_b386eb16/report.html`
- Perfetto traces are in each corresponding `profile_report_b386eb16` directory.

Both profile reports have zero error diagnostics. Each has one warning about
unmatched FU completion events, so FU lane-occupancy details should be treated
as incomplete; kernel cycles, instruction counts, Tensor metrics, and memory
traffic remain available.
