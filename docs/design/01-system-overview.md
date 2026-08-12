# 系统总览

## 要解决的问题

SunMMIO 循环体中同时存在 ODMA、Tensor Core、Vector Core、WSRAM/ASRAM 端口和 collective。Pipeline planning 要把相邻 iteration 的命令交叠执行，同时保证依赖、资源、SRAM bank、buffer version 和最终注入顺序一致。

系统提供两种 planner：

| Planner | 方法 | 优点 | 代价 |
|---|---|---|---|
| Greedy | 依赖图上的启发式 list scheduling，再枚举 bank coloring | 编译快，易回退 | 不保证最小 II 或全局最优 |
| ILP | HiGHS 求解 modulo scheduling、资源和 bank 约束 | 可搜索最小 II，有独立 verifier | 大图求解成本较高 |

两种 planner 都必须生成 injection pass 能消费的 loop annotations。Planning 决定“哪个 iteration 的哪个 command 在什么顺序、什么 bank/version 上运行”；injection 负责把决定重写成真实 TIR。

## 完整链路

```text
PrimFunc
  -> 找到 pipeline loop
  -> 提取 command、phase、read/write region 和 cost
  -> 构建语义依赖与 SRAM flow
  -> Greedy schedule 或 ILP solve
  -> 验证 schedule
  -> 写 loop annotations
  -> InjectSunmmioPipeline[ILP]
  -> prologue/body/epilogue + buffer/bank/version 重写
  -> lower opaque block
  -> SUVM/NPU-IR ping/pong 属性
```

## 权威代码

实际开发代码位于 Tilelang 仓库。这里的 `source/` 仅是基线 `92048665` 的审阅快照：

- `source/src/transform/sunmmio_pipeline_planning_ilp.cc`
- `source/src/transform/inject_sunmmio_pipeline_ilp.cc`
- `source/src/transform/sunmmio_pipeline_planning.cc`
- `source/src/transform/inject_sunmmio_pipeline.cc`
- `source/src/target/sunmmio/cost_model.cc`

继续开发时应在完整 Tilelang 工程修改和测试，不能在本仓库单独编译这些 pass。

## 输出契约

成功的 planning loop 主要包含：

- `prologue_orders`、`body_orders`、`epilogue_orders`
- `iterations`、`stage_count`、`steady_state_max_iter_offset`
- `versioned_buffers`、`runtime_multiversion_buffers`
- `runtime_banked_buffers`、`runtime_resident_banked_buffers`
- `runtime_bank_start_phases`
- `runtime_bank_writer_phases`、`runtime_bank_reader_phases`
- `runtime_bank_read_delta_parities`、`runtime_bank_flip_modes`
- `tl.sunmmio.pipeline.requested/applied/mode`

ILP 还写入 `ii` 和 `makespan`。失败时必须整体回退，并写入 fallback phase/reason；不能留下部分成功 annotations。

## 阅读顺序

1. [从 TIR 到调度图](02-ir-to-graph.md)
2. [完整 ILP 模型](03-ilp-model.md)
3. [Greedy 算法](04-greedy-algorithm.md)
4. [Bank、版本化与注入](05-bank-and-injection.md)
5. [Dynamic GEMM 全链路](../walkthrough/gemm-dynamic.md)

