# 从 TIR 到调度图

## Command 与 phase

Pipeline loop 中每个可调度 statement 被编号为 command `i`。`CommandSpec` 保存：

- `latency_i`：来自 SunMMIO cost model 的整数时延。
- `resources_i`：命令执行期间占用的资源 ID 集合。
- `name_i`：调试和 JSON 输出名称。

一个 command 可以同时占用多个资源。例如 MMA 同时占用 `tensor_core`、`wsram.out` 和 `asram.out`。Solution JSON 将这些资源展开为多个 phase，但当前模型中这些 phase 使用同一 start 和 duration，不是顺序子阶段。

资源 ID：

| ID | 资源 |
|---:|---|
| 0 | tensor_core |
| 1 | vector_core |
| 2 | odma0 |
| 3 | odma1 |
| 6/7 | wsram.in / wsram.out |
| 8/9 | asram.in / asram.out |
| 10 | rsram |

## 依赖边

边 `(i,j,delta)` 表示 command `j` 在 iteration `k+delta` 消费或必须排在 command `i` iteration `k` 之后。模型使用：

```text
t[j] - t[i] >= latency[i] - delta * II
```

依赖来源不只是显式 producer-consumer，还包括 region overlap 推导出的 RAW、WAR、WAW，以及维持硬件语义所需的 collective/wait/order 边。自环用于表达 recurrence；若 `latency_i > delta*II`，该候选 II 立即不可行。

## SRAM flow

`FlowSpec` 描述一个逻辑值在 SRAM 上的写入和读取：

| 字段 | 含义 |
|---|---|
| `resident` | 是否没有普通 producer、在调度窗口外已驻留 |
| `prod`, `cons`, `delta` | producer、consumer 和 iteration distance |
| `mem` | 0=WSRAM，1=ASRAM |
| `buffer_name` | TIR buffer 名 |
| `precolor` | 已知相对 bank phase，`-1` 表示未知 |
| `w_off/w_dur` | 相对 producer start 的写窗口 |
| `r_off/r_dur` | 相对 consumer start 的读窗口 |
| `write_resource/read_resource` | SRAM 输入/输出端口 |

Internal flow 有 producer 和 consumer。Resident flow 没有普通 producer，但仍参与 bank precolor、reader phase 和冲突分析。

## Cost model 的作用

Cost model 同时影响依赖距离、folded resource occupancy、bank access 窗口、II 下界和 makespan。更换 cost model 后，旧 problem/solution 只能作为历史材料，不能继续作为新代码的正确性基准。

Measured trace 已证明，同一大类资源的 cost 还可能依赖方向和存储路径。QKV SUMMA 的水平/垂直 broadcast 就不能使用同一固定值。

## 对应实现

- 数据结构：`CommandSpec`、`FlowSpec`、`Problem`
- 资源分类：`source/src/transform/sunmmio_pipeline_planning/resource_types_for_ilp.h`
- 读写收集：`stmt_read_write_collector.h`
- Cost：`source/src/target/sunmmio/cost_model.cc`
- ILP 图分析：`SunmmioPipelinePlannerILP` 内的 analysis/build problem 流程
- Greedy DDG：`BuildLocalDependencyGraph` 及 semantic edge 构造

