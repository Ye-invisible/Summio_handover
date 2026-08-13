# SunMMIO Pipeline 交接仓库

本仓库交接三项工作：ILP pipeline planner、Greedy pipeline 修复，以及用于验证调度与实测行为的分析工具。实际开发代码以完整 Tilelang 仓库为准；本仓库负责设计说明、源码定位、可审计样例、性能结果和复现入口。

## 已完成工作

- ILP：从 TIR 提取 command/phase/dependency/flow，使用 HiGHS 建立 modulo scheduling、资源、TC issue 和 SRAM ping/pong bank 模型，搜索最小 II，并在固定 II 下最小化 makespan。
- Greedy：补齐 RAW/WAR/WAW、collective、bank coloring、stage slot、版本化和原子 fallback；transpose 已在 planner/TIR injection 层建模，但尚不作为端到端支持能力。
- Injection：把 prologue/body/epilogue order、bank phase 和 multiversion 决策重写到实际 TIR，并向 NPU-IR 下沉 ping/pong 属性；当前交付配置建议固定 `num_stages=2`。
- 分析：保留 ILP 四图、Greedy/ILP planned 与 gem5 measured 对照、三模式 runtime 汇总和环境检查。

## 当前结论

2026-08-11 的 12 个 serial/Greedy/ILP gem5 case 均 `mismatched=0` 且无 fallback。性能不是单一模式总赢：FFN/QKV 该批次 Greedy 略优，fork-join/FlashAttention ILP 更优；FlashAttention Greedy 比 serial 慢，说明 applied 不能代替 runtime 评价。

当前支持边界：默认使用 `num_stages=2`。stage 3/4 会引入 A/W 等 buffer 的额外 multiversion 轴，但现有 NPU-IR 下沉可能让不同 version 指向同一物理位置，不能视为正确支持。包含 `tl.sunmmio_transpose` 的 pipeline 虽已通过 planner 和 TIR injection 单测，也仍受该 multiversion 下游限制，暂不支持端到端运行。详见[已知问题](docs/guides/known-issues.md)。

[查看完整结果](artifacts/benchmarks/2026-08-11/REPORT.md)

## 架构

```text
TIR loop
  -> command/phase/region/cost
  -> dependency graph + SRAM flows
  -> Greedy schedule 或 ILP solve
  -> schedule verifier
  -> loop annotations
  -> pipeline injection
  -> bank/version/index rewrite
  -> NPU-IR
```

## 从哪里开始

1. [系统总览](docs/design/01-system-overview.md)
2. [从 TIR 到调度图](docs/design/02-ir-to-graph.md)
3. [完整 ILP 模型](docs/design/03-ilp-model.md)
4. [Greedy 算法](docs/design/04-greedy-algorithm.md)
5. [Bank、版本化与注入](docs/design/05-bank-and-injection.md)
6. [Dynamic GEMM 全链路案例](docs/walkthrough/gemm-dynamic.md)
7. [工具使用说明](docs/guides/tools.md)
8. [构建、测试与复现](docs/guides/reproduction.md)
9. [已知问题](docs/guides/known-issues.md)

## 三条常用命令

画 ILP 解：

```bash
python tools/final_visual.py \
  artifacts/parity/gemm_dynamic_ilp_stage2/ilp_solution.json \
  --num-iterations 4 --output-root /tmp/gemm --flat-output
```

检查环境：

```bash
python tools/check_environment.py --tilelang-root /path/to/Tilelang
```

运行一个 validation case：

```bash
python -m validation.suite.run \
  --run-id fork-join-001 --case fork_join_gemm --faster 10
```

## 目录

```text
docs/        当前设计、实例教程和使用指南
artifacts/   parity 样例和 2026-08-11 benchmark 证据
tools/       可独立运行的 ILP 画图与环境检查工具
validation/  精简的 kernel/suite/runtime/trace 复现框架
source/      核心 pass 审阅快照，不可独立构建
reference/   Tilelang 文件、测试和 commit 映射
archive/     历史报告、patch 和早期实验工具
tests/       仅测试本仓库自己的工具
```

## 基线

- Tilelang branch：`feature/sunmmio-transpose-pr298`
- Tilelang commit：`92048665cc20f7a617d6ad86a65f8bab56aed21d`
- 快照日期：2026-08-12
