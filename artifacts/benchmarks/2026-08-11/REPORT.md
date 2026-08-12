# 2026-08-11 Pipeline Benchmark

## 环境基线

- Tilelang：`cdce44a229af5def0b5c1a3ebe13bf6cc03afedf`，包含本地 sync/ILP 修复。
- Toolchain：`nightly-20260715-2ca4810`。
- gem5：`0.260807+9764.c5a1b00e.py310`。
- gem5-cli：`0.2.1`；sunsim：`0.0.3`。
- 模式：serial、Greedy stage 2、ILP stage 2。
- 正确性：12 个 case 均 `mismatched=0`，无 planner fallback。

详细原始报告保存在 `archive/historical-reports/suite_no_asymmetric_20260811_report.md`。

## Runtime

![Runtime comparison](suite/runtime_comparison.png)

| Kernel | Serial | Greedy | Greedy speedup | ILP | ILP speedup | 最优模式 |
|---|---:|---:|---:|---:|---:|---|
| Fork-join GEMM | 30,986 | 26,444 | 1.172x | 26,286 | 1.179x | ILP |
| Gated FFN | 254,055 | 183,439 | 1.385x | 185,356 | 1.371x | Greedy |
| FlashAttention | 81,254 | 84,551 | 0.961x | 78,432 | 1.036x | ILP |
| QKV SUMMA GEMM | 8,320 | 7,904 | 1.053x | 7,932 | 1.049x | Greedy |

结论：成功应用 pipeline 不等于提速。FlashAttention Greedy 比 serial 慢 4.06%，而 ILP 快 3.60%。因此必须同时报告 applied、正确性和 runtime cycles。

## QKV Cost Model 修订

Measured trace 表明 2 KiB broadcast 的水平 ODMA1 与垂直 ODMA0 延迟明显不同，不能共享一个 cost。方向相关修订后：

| Mode | 原 cycles | 修订 cycles | 修订后 speedup |
|---|---:|---:|---:|
| Serial | 8,320 | 8,320 | 1.000x |
| Greedy | 7,904 | 7,880 | 1.056x |
| ILP | 7,932 | 7,824 | 1.063x |

修订结果位于 `qkv-cost-model/`。

## Planned 与 measured 的差异

Trace 中 individual engine duration 与修订 cost model 基本一致，但 engine commands 之间仍有 20 到 146 cycles 的 bubble。主要来自：

- scalar CSR launch/setup
- `sync_odma*`、`sync_hlink/vlink`、`sync_tc`
- cross-core barrier
- operand 必须同时就绪

建议将 scalar orchestration 作为独立容量 1 资源建模，并为 launch/setup 与必要 wait/barrier 建 latency；不应通过统一放大 DMA/MMA service time 来拟合。

## 证据结构

- `suite/manifest.json`：suite 配置与校准。
- `suite/runtime_comparison.json`：结构化 cycles/speedup。
- `suite/full/<kernel>/<mode>/summary.json`：单 case 正确性与 cycles。
- `suite/full/.../visual/analysis4/`：planned/measured 图和映射说明。
- `qkv-cost-model/`：修订模型复跑。
- `qkv-no-launch-barrier/`：launch barrier A/B 诊断。

本仓库未保留 raw operation trace、ELF、events JSONL 和 Perfetto trace。

