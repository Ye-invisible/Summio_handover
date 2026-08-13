# 已知问题与后续工作

## 模型

- Scalar launch、CSR setup、barrier 和 wait 尚未完整进入 ILP/Greedy cost/resource 模型；measured trace 可见计划外 bubble。
- Cost model 必须区分方向和存储路径，不能只按资源名和 byte count 聚合。
- Bank 冲突依赖绝对 slot 的 wrap pattern，不能未经证明按相对 offset 压缩。
- 大图的 ILP 搜索和 Greedy coloring 都可能增长明显，应分别记录 analysis/build/solve/candidate 时间。

## 工程

- **默认固定 `num_stages=2`。** stage 3/4 在 A/W 等跨 iteration buffer 上需要额外 multiversion 轴；当前观察到 NPU-IR 中不同 version 的指针仍落到同一物理位置，存在覆盖和静默数值错误风险。在 NPU-IR rank-3/multiversion lowering 修复并通过端到端数值验证前，stage 3/4 只可用于 planner/TIR 分析，不能作为可运行配置或性能结论。
- **暂不支持 pipeline 中的 `tl.sunmmio_transpose`。** Greedy/ILP 已能收集 transpose 的读写 region、将其建模为 ODMA，并完成 TIR injection；现有单测也仅覆盖到这一层。transpose 的输入/输出可能成为 multiversion buffer，而下游尚未证明能为每个 version 生成不同的物理地址，因此不能把“planner 可接受”表述为端到端支持。
- `flashmladecode2` 最近在进入 planner 前的 DRAM-to-RSRAM staging layout 构建阶段失败。
- Ping/pong 最终由 NPU-IR 消费，升级下游后仅跑 TIR 测试不够。
- 本仓库的 `source/` 是审阅快照，不是可构建工程。

解除上述限制至少需要：检查生成的 NPU-IR/LLVM IR 中各 version 的地址计算互不相同；分别为普通 A/W buffer 和 transpose 输入/输出增加 stage 2/3/4 编译测试；在 gem5 上逐项验证 `mismatched=0`，且无 fallback。仅检查 `pipeline.applied=true`、TIR shape 或生成成功均不充分。

## 结果

- `II` 和 `makespan` 是模型时间单位，不是真机/gem5 cycles。
- 2026-08-11 结果是当前主要性能基线；历史报告只作为背景。
- 原始 trace、ELF 和 Perfetto 没有进入 Git，需要由团队制品存储另行保存。

## 优先事项

1. 修复并验证 NPU-IR rank-3/multiversion lowering，确保不同 version 使用不同物理地址。
2. 增加 transpose multiversion 的 NPU-IR、LLVM IR 和 gem5 数值测试，再决定是否声明支持。
3. 把 scalar orchestration 建成容量 1 的 launch/setup 资源和必要 wait/barrier latency。
4. 修复 `flashmladecode2` 前置 lowering failure。
5. 为 problem/solution/annotations 增加 schema version。
6. 为 ILP visualizer 增加正式 schema validator。
7. 在目标上游分支确认关键提交祖先关系并完成合入。
