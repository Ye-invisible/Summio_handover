# 已知问题与后续工作

## 模型

- Scalar launch、CSR setup、barrier 和 wait 尚未完整进入 ILP/Greedy cost/resource 模型；measured trace 可见计划外 bubble。
- Cost model 必须区分方向和存储路径，不能只按资源名和 byte count 聚合。
- Bank 冲突依赖绝对 slot 的 wrap pattern，不能未经证明按相对 offset 压缩。
- 大图的 ILP 搜索和 Greedy coloring 都可能增长明显，应分别记录 analysis/build/solve/candidate 时间。

## 工程

- `flashmladecode2` 最近在进入 planner 前的 DRAM-to-RSRAM staging layout 构建阶段失败。
- Ping/pong 最终由 NPU-IR 消费，升级下游后仅跑 TIR 测试不够。
- 本仓库的 `source/` 是审阅快照，不是可构建工程。

## 结果

- `II` 和 `makespan` 是模型时间单位，不是真机/gem5 cycles。
- 2026-08-11 结果是当前主要性能基线；历史报告只作为背景。
- 原始 trace、ELF 和 Perfetto 没有进入 Git，需要由团队制品存储另行保存。

## 优先事项

1. 把 scalar orchestration 建成容量 1 的 launch/setup 资源和必要 wait/barrier latency。
2. 修复 `flashmladecode2` 前置 lowering failure。
3. 为 problem/solution/annotations 增加 schema version。
4. 为 ILP visualizer 增加正式 schema validator。
5. 在目标上游分支确认关键提交祖先关系并完成合入。

