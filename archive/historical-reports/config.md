# Sunmmio Greedy/ILP Pipeline PR 说明

本文档同时作为 PR description、配置参考和验证手册。文中的“编译器默认值”来自 TileLang 当前实现；“final-test 采用值”来自 `samples/final_test/pipeline_utils.py`，两者需要区分。

## 1. PR 摘要

本 PR 完善 Sunmmio 后端两套可切换的软件流水线：

- **Greedy Pipeline**：使用依赖分析、关键路径优先级和列表调度快速生成可执行调度，并搜索 SRAM ping-pong bank coloring。
- **ILP Pipeline**：把命令延迟、资源互斥、跨迭代依赖、SRAM bank/port 冲突建模成整数规划，先寻找最小可行 II，再优化 makespan。

两套 Pipeline 共用相同的前端入口和后端注入框架，并保留 serial 路径作为正确性与性能基线。final-test 支持分别构建 serial、greedy 和 ILP，保存规划前后 IR、NPU-IR 输入、最终 MLIR/LLVM IR、gem5 运行结果和可视化数据。

### 1.1 本次改动范围

核心编译器改动集中在：

- `src/transform/sunmmio_pipeline_planning.cc`：Greedy bank coloring、动态 extent/remainder 调度、覆盖验证和可诊断回退。
- `src/transform/inject_sunmmio_pipeline.cc`：动态 epilogue 注入、逻辑 iter 边界 guard 和运行时短循环串行分支。
- `src/transform/sunmmio_pipeline_planning_ilp.cc`：problem graph validation、不可行/验证失败回退和 pipeline applied metadata。
- `src/transform/inject_sunmmio_pipeline_ilp.cc`：静态/动态 extent 越界过滤与运行时短循环保护。
- `src/transform/sunmmio_pipeline_planning/stmt_read_write_collector.h`：补充 Vector Core reduce 的 read/write region 收集。
- `testing/python/transform/test_tilelang_transform_sunmmio_pipeline_strict_ilptest.py`：runtime multiversion 和 ping-pong phase 回归断言。

本次实现重点不是无条件流水化，而是让 planner/injector 对不满足前提的循环显式、可诊断地回退为串行语义。

### 1.2 Greedy 与 ILP 对比

| 维度 | Greedy | ILP |
|---|---|---|
| Planner | 关键路径驱动的列表调度 | 整数规划 + HiGHS |
| 优化目标 | 在候选 bank coloring 中最小化启发式 makespan | 先最小化可行 II，再优化 makespan |
| Bank 处理 | 枚举 writer phase coloring | 显式建模 bank、port、flow 与驻留区间 |
| 编译开销 | 较低，适合默认路径 | 较高，适合离线调优和对照 |
| 主要产物 | loop scheduling annotations | annotations + problem/solution JSON |
| 动态 extent | stage 2 支持 remainder-specific epilogue；短循环运行时回退 | 命令注入带逻辑 iter guard；短循环运行时回退 |
| 失败处理 | planning/graph/inject 阶段返回带原因的 serial loop | graph invalid、infeasible、verify failure 或 inject 不安全时回退 |

### 1.3 合入判断

本 PR 的性能数据只有在以下三项同时满足时才有效：

1. planner 标记 `tl.sunmmio.pipeline.applied=True`，没有静默回退；
2. pipeline 输出同时通过 reference 和 serial baseline 校验；
3. gem5 trace rerun 与原始 run 的非 host stats 一致。

2026-07-22 的完整测试矩阵已通过，12 个 serial/greedy/ILP case 均为 `mismatched=0`。其中 Block Sparse 的两个 pipeline mode 是正确性保持的串行回退，不代表流水化已应用；FlashAttention Greedy 虽通过当前容差，但误差相对 serial/ILP 明显放大。详细数据和规划图见 [pipeline_results.md](pipeline_results.md)。

## 2. 编译框架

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

只有带 `num_stages` annotation 的循环才会进入 Sunmmio Pipeline planner。无法支持的循环不会被强行改写，而是保留串行语义。编译器在循环上写入 `tl.sunmmio.pipeline.applied`、`tl.sunmmio.pipeline.fallback_stage` 和 `tl.sunmmio.pipeline.fallback_reason`。当前 final-test 只额外生成一个通用的 `pipeline_skipped.json` 标记：

```json
{
  "mode": "greedy",
  "reason": "planner left the unsupported or dynamic loop sequential"
}
```

详细阶段和原因应从 `01_after_pipeline_planning_ir.py` 或 `02_final_injected_ir.py` 的 loop annotation 读取。当前可能出现的回退原因包括 `short_extent_unsupported`、`dynamic_version_count_unsupported`、`unsupported_statement`、`incomplete_access_info`、`ilp_infeasible` 和 `schedule_verification_failed`。Greedy 的动态 extent 在 `num_stages=2` 时具有 remainder-specific epilogue；其他 stage 若无法安全确定 version 数则回退。

## 3. Greedy Pipeline

### 3.1 规划流程

1. 从目标循环体提取 DMA、Tensor Core、Vector Core 等命令。
2. 使用 Hardware Mapper 确定执行资源，使用 Cost Model 估算延迟。
3. 根据 buffer read/write region 构建单次迭代 DDG，保留 RAW 和跨迭代依赖。
4. 识别可以提前执行的 prefetch 命令。
5. 识别需要 multiversion 的中间 buffer，消除跨迭代 WAW/WAR 假依赖。
6. 按 `num_stages` 展开调度窗口，形成 prologue、steady body 和 epilogue。
7. 枚举 ASRAM/WSRAM writer 的 ping-pong coloring；每个 coloring 使用关键路径驱动的列表调度求解。
8. 选择 makespan 最小的候选，若相同则使用稳定的 coloring bit 顺序决胜。
9. 将调度结果写回循环 annotation，再由 `InjectSunmmioPipeline` 生成最终 prologue/body/epilogue IR。

### 3.2 Greedy 输出 annotation

主要字段包括：

- `prologue_orders`：流水线填充阶段的命令顺序。
- `body_orders`：稳态阶段跨 iter 交叠的命令顺序。
- `epilogue_orders`：流水线排空阶段的命令顺序。
- `iterations`：planner 使用的 stage/展开窗口。
- `versioned_buffers`：需要多版本化的 buffer。
- `runtime_bank_writer_phases`、`runtime_bank_reader_phases`：运行时 ping-pong bank 相位。
- `coloring_total_candidates`：理论 coloring 总数。
- `coloring_evaluated_candidates`：受 `tl.sunmmio_faster` 限制后实际评估数。

### 3.3 Greedy 特点

- 优点：编译速度快、失败模式直观、适合日常默认编译。
- 代价：局部启发式不能保证全局最优；较小的 coloring budget 可能错过更优 bank 分配。

## 4. ILP Pipeline

### 4.1 ILP 模型

ILP planner 为每条模板命令建立：

- 命令开始时间和结束时间；
- ODMA0、ODMA1、Tensor Core、Vector Core 资源占用；
- ASRAM/WSRAM input/output port 占用；
- 单迭代和跨迭代依赖；
- versioned buffer 的 producer/consumer flow；
- ping-pong bank 选择、驻留区间和容量/端口约束。

求解过程为：

1. 由资源下界和依赖关键路径得到 II 搜索下界。
2. 在搜索窗口内执行 feasible-only 求解，寻找最小可行 II。
3. 固定最佳 II，继续最小化 makespan。
4. 可选执行 stage shrink：固定 II，尝试更小 stage，并在最小可行 stage 上重新优化。
5. 验证 node time、dependency、resource slot、bank slot 和 bank port 约束。
6. 生成 prologue/body/epilogue orders 和运行时 bank/multiversion metadata。

### 4.2 ILP JSON

`ilp_problem.json` 保存：

- `commands`：命令名、Cost Model latency 和资源集合；
- `dep_edges`：依赖边及迭代距离；
- `flows`：buffer producer/consumer、bank 和读写端口；
- `cap`：资源容量；
- `Tmax`：求解时间轴上界。

`ilp_solution.json` 保存：

- `ii` 和 `makespan`；
- 每个 node 的绝对 start、slot 和 iteration offset；
- 各资源 phase 的 start/end；
- flow bank 分配；
- `verify.ok` 及各类约束验证结果。

注意：绘制多 iter 甘特图时，应把整个 solution 当作一个 modulo-schedule 模板，每次整体平移 `repeat * II`。不能在颜色编号上再次叠加 `node.iteration`。

### 4.3 ILP 特点

- 优点：统一考虑资源、依赖和 bank 冲突，可得到可验证的 II/makespan。
- 代价：问题规模和求解时间高于 greedy；Cost Model 缩放、stage 数和动态控制流会直接影响模型质量。

## 5. 配置参考

### 5.1 PassConfig

| 配置键 | 类型/可选值 | 编译器默认值 | final-test 采用值 | 说明 |
|---|---|---:|---:|---|
| `tl.disable_sunmmio_pipeline` | `bool` | `False` | 未显式设置 | `True` 时跳过 planning 和 injection。 |
| `tl.sunmmio_pipeline_mode` | `"greedy"` / `"ilp"` | `"greedy"` | 按测试 mode 设置 | 选择 planner 和对应 injector。非法字符串会报错。 |
| `tl.sunmmio_faster` | `int` | Greedy=`-1`；ILP=自动选择 | greedy=`10`；ILP=`50` | Greedy 中表示最多评估的 coloring 数，必须为 `-1` 或正整数；`-1` 表示全部搜索。ILP 中用于 Cost Model latency 缩放，未设置或非正值时自动选择；正数越大，归一化 latency 越小。 |
| `tl.sunmmio_ilp_stage_shrink` | `bool` | `False` | `False` | ILP 是否在原 stage 求解后固定 II 尝试更小 stage。 |
| `tl.sunmmio_ilp_multiversion_lifetime_pruning` | `bool` | `True` | `True` | 根据已排程 lifetime 删除不必要的 runtime buffer version；关闭时保留理论上全部版本。 |

当前 final-test 配置实现：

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

`num_stages` 是 kernel 级配置，不是 PassConfig：

```python
for k in T.Pipelined(loop_extent, num_stages=2):
    ...
```

- 编译器要求该值为正整数。
- final-test 默认只运行 stage 2。
- final-test 的 `FINAL_PIPELINE_STAGES` 接受逗号分隔且每项 `>= 2`，例如 `2,3,4`。
- 更大 stage 会扩大跨 iter 调度空间，也会增加 multiversion 维度、SRAM 压力和 ILP 规模。
- stage 3/4 需要对应的 rank-3/multiversion NPU-IR lowering 完整可用后再纳入默认 CI。


## 6. 推荐配置

### 日常快速编译

```python
{
    PassConfigKey.TL_SUNMMIO_PIPELINE_MODE: "greedy",
    PassConfigKey.TL_SUNMMIO_FASTER: 10,
}
```

### Greedy 全 coloring 搜索

```python
{
    PassConfigKey.TL_SUNMMIO_PIPELINE_MODE: "greedy",
    PassConfigKey.TL_SUNMMIO_FASTER: -1,
}
```

只建议在 coloring 变量较少时使用；候选数为 `2^N`。

### 当前 final-test ILP 配置

```python
{
    PassConfigKey.TL_SUNMMIO_PIPELINE_MODE: "ilp",
    PassConfigKey.TL_SUNMMIO_FASTER: 50,
    PassConfigKey.TL_SUNMMIO_ILP_STAGE_SHRINK: False,
    PassConfigKey.TL_SUNMMIO_ILP_MULTIVERSION_LIFETIME_PRUNING: True,
}
```

修改 ILP `faster` 后必须重新核对 `ilp_problem.json` 中的 latency、最终 II、gem5 cycle 和数值正确性。它不是单纯的“求解更快”开关。

## 7. final-test 结构

测试覆盖四个 kernel：

- `gemm_dynamic`
- `attn_gemm`
- `flash_attention`
- `block_sparse_attention`

每个 kernel 独立生成：

```text
samples/final_test/out_pipeline/<kernel>/
  serial/
  greedy_stage2/
  ilp_stage2/
```

serial 使用非 pipelined kernel 作为基线；greedy/ILP 使用相同输入、相同 reference 和相同 tile 级误差检查。只有先运行 serial，pipeline 的 `summary.json` 才能计算 `speedup_vs_serial`。

## 8. 运行方法

在开发容器的仓库根目录执行：

```bash
make env
source build/env.sh
```

列出测试：

```bash
pytest samples/final_test/tests/test_pipeline.py --collect-only -q
```

建议按基线、greedy、ILP 顺序运行：

```bash
pytest samples/final_test/tests/test_pipeline.py -v -s -k 'gemm_dynamic__serial'
pytest samples/final_test/tests/test_pipeline.py -v -s -k 'gemm_dynamic__greedy_stage2'
pytest samples/final_test/tests/test_pipeline.py -v -s -k 'gemm_dynamic__ilp_stage2'
```

运行额外 stage：

```bash
FINAL_PIPELINE_STAGES=2,3,4 \
pytest samples/final_test/tests/test_pipeline.py -v -s \
  -k 'gemm_dynamic__ilp_stage3'
```

只验证 planning/injection，不运行 gem5：

```bash
pytest samples/final_test/tests/test_pipeline_passes.py -v -s
```

## 9. 每个 case 的产物

| 文件 | 生成条件 | 含义 |
|---|---|---|
| `config.json` | 所有 case | kernel shape、block size、mode 和 stage。 |
| `00_before_pipeline_ir.py` | 所有 case | Sunmmio legalization 后、pipeline planner 前的 TIR。 |
| `01_after_pipeline_planning_ir.py` | greedy/ILP | planner 返回的 TIR，包括成功 annotation 或回退 metadata。 |
| `01a_pipeline_annotations.json` | pipeline 已应用 | 从目标循环提取的调度与 bank annotation。 |
| `02_final_injected_ir.py` | 所有 case | 注入后的 TIR；回退时应保持串行语义。 |
| `pipeline_skipped.json` | pipeline 未应用 | 通用的回退标记；详细 stage/reason 以 IR loop annotation 为准。 |
| `ilp_problem.json` | ILP 且模型成功导出 | 命令、资源、依赖、flow 和容量约束。 |
| `ilp_solution.json` | ILP 且求解成功 | II、makespan、node/phase 时序、bank 分配和验证结果。 |
| `02b_pre_npuir_device.tir` | 成功进入后端编译 | 送入 NPU-IR 前的 device TIR。 |
| `03_pre_npuir.mlir` | 成功进入 NPU-IR | NPU-IR 接收前保存的 MLIR source。 |
| `03_final_npuir.mlir` | NPU-IR 成功 | NPU-IR 处理后的最终 MLIR。 |
| `04_final_npuir_llvm.ll` | LLVM lowering 成功 | 最终 LLVM IR。 |
| `runtime_outputs.npz` | gem5 成功执行 | actual/reference 数组。 |
| `runtime_tile_report.json` | gem5 成功执行 | 全局及逐 tile 误差。 |
| `summary.json` | case 完成 | cycle、serial speedup 和数值结果摘要。 |

## 10. 当前已知限制

- 动态 extent 或 planner 尚未支持的 statement 可能回退到 serial；必须检查 `pipeline_skipped.json`、`tl.sunmmio.pipeline.applied` 和 IR 中的 fallback annotation。
- Block Sparse Attention 的 greedy/ILP 均因 `unsupported_statement` 回退到 serial；测试通过证明回退正确，不证明 pipeline 已应用。
- stage 3/4 依赖 NPU-IR rank-3 multiversion lowering，当前不应作为默认 CI 配置。
- Cost Model 的 normalized slot 不是 gem5 cycle。ILP Gantt 只能表达规划顺序和资源重叠，实际延迟必须以 gem5 trace/stats 为准。
- gem5 debug flag 不完整时无法恢复 VC 或 SRAM/DRAM transaction；绘图程序不会伪造缺失事件。
