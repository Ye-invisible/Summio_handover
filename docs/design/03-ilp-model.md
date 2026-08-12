# 完整 ILP 模型

本文描述快照代码实际建立的模型，而不是通用 modulo scheduling 模板。核心实现为 `BuildModel`、`SolveFixedII`、`FindMinimalIIForMode` 和 `VerifySolution`。

## 1. 集合与参数

- command 集合 `i in [0,N)`。
- 候选 modulo slot `s in [0,II)`。
- 资源集合 `r in R`，容量 `cap[r]`。
- 依赖边 `E`，每条边有 iteration distance `delta[i,j]`。
- flow 集合 `F`，每条 flow 有 memory、写读窗口和 precolor。
- `L_i`：command latency。
- `Tmax`：搜索时间上界。

`II` 在一次模型构建中是常量，不是变量。外层搜索多次调用固定 II 模型。

## 2. 决策变量

| 变量 | 类型 | 含义 |
|---|---|---|
| `t_i` | 非负整数 | command 绝对开始时间 |
| `y_i` | 非负整数 | `t_i` 所在 II 周期编号 |
| `h_i` (`y_half`) | 非负整数 | 周期编号除以 2 的商 |
| `p_i` (`start_parity`) | 0/1 | `y_i` 的奇偶性 |
| `m_i` | `[0,II-1]` 整数 | modulo slot |
| `x_i,s` | 0/1 | command 是否从 slot `s` 开始 |
| `a_i,s` | 非负整数 | command 在 folded slot `s` 上占用几次 |
| `T` | 非负整数 | makespan |
| `z_f` | 0/1 | flow 的逻辑起始 bank phase |

源码中的 `internal_flow_ids` 是历史命名：当前 `BuildModel` 会把 `prob.flows` 中所有 flow 都加入并创建 `z_f`，包括 resident flow。

## 3. 时间分解

每个 command 恰好选择一个 slot：

```text
sum_s x[i,s] = 1
m[i] = sum_s s*x[i,s]
t[i] = II*y[i] + m[i]
y[i] = 2*h[i] + p[i]
```

最后一式提取 start parity。启用 bank flip 时，实际物理 bank 不只依赖 `z_f`，还依赖 command 所在 II 周期的奇偶性。

## 4. Folded occupancy

command 从 `st` 开始并持续 `L_i`，在 folded slot `s` 上可能跨多个 II 重复占用。系数为：

```text
rel = (s-st) mod II
count(i,st,s) = 0                              if rel >= L_i
                ceil((L_i-rel)/II)             otherwise
a[i,s] = sum_st count(i,st,s)*x[i,st]
```

因此当 latency 大于 II 时，`a_i,s` 可以大于 1。

## 5. 依赖与 makespan

对边 `(i,j)`：

```text
t[j] - t[i] >= L_i - delta[i,j]*II
```

源码用等价形式 `t[i]-t[j] <= delta*II-L_i`。对自环，若 `L_i > delta*II`，直接加入空不可行行。

Makespan：

```text
t[i] + L_i <= T
```

可行性搜索阶段 `T` 的 objective coefficient 为 0；最终优化阶段为 1。

## 6. 普通资源容量

若 command `i` 使用资源 `r`：

```text
sum_{i uses r} a[i,s] <= cap[r]    for every r,s
```

一个 command 的多个资源同步占用同一时间窗口。

## 7. TC blocking issue

默认还为每个 folded slot 添加一条 scalar-issue 近似约束。其作用是：当 Tensor Core 在该 slot 持续占用时，限制其他 command 同时从该 slot 发射。开关为 `tl.sunmmio_ilp_model_tc_blocking_issue`。

这是 service interval 之外的发射限制，但 measured trace 表明 CSR setup、barrier 和 wait 尚未被完整建模，因此它仍不是完整 scalar orchestration 模型。

## 8. Bank 变量和静态关系

每条 flow 一个 `z_f`。约定 solution 中 0/1 最终映射为 ping/pong 起始 phase。

同一个 `(producer, memory)` 写出的多条 flow 共用 bank：

```text
z_f = z_g
```

同 buffer、同 memory 且都带 precolor 的 flow：

```text
precolor equal      -> z_f = z_g
precolor different  -> z_f + z_g = 1
```

## 9. Access 的实际 bank

对一个 access，先确定其起点相对 II 是否 wrap，以及 command start 的周期 parity。启用对应 memory 的 flip mode 时，跨过 II 边界会翻转 bank；不启用时 bank 固定。

可将实际 phase 理解为：

```text
actual_phase = z_f XOR command_start_parity XOR access_wrap
```

读端还包含 flow 的 `delta` 和 `r_off` 所引起的周期变化。源码没有直接建立一个 `actual_phase` 变量，而是预计算每个 `(producer slot, consumer slot)` 的关系，再通过条件线性约束绑定 `z`、start parity 和 `x`。

## 10. Flow pair 冲突分类

`AnalyzeWriteReadConflict` 展开 write/read duration 覆盖的 folded slots，比较每个重叠 slot 的 wrap phase，得到：

- `None`：没有重叠，不加约束。
- `NeedDifferent`：起始 bank 变量需要满足异侧关系。
- `NeedSame`：由于一侧发生 wrap，起始 bank 变量反而需要同侧。
- `Impossible`：同一 slot 组合同时要求同侧和异侧，禁止该 slot 组合。

Precolor 关系通过 `MergeConflictRequirements` 与端口冲突合并；二者矛盾时也变成 `Impossible`。

对每个 flow pair、每个 producer slot，consumer slots 被分为 same/different/impossible 三组：

- flip 关闭：条件约束只绑定 `z_write`、`z_read` 和两侧 `x`。
- flip 开启：额外绑定 producer/consumer 的 `start_parity`。
- impossible：`x_prod + sum(x_cons_impossible) <= 1`。

这也是不能只按 `(consumer_slot-producer_slot) mod II` 压缩的原因：绝对 slot 决定 wrap pattern。

## 11. Bank flip mode 搜索

WSRAM 和 ASRAM 分别可以 flip 或不 flip，形成 `00/01/10/11` 四种 mode。Planner 先根据 loop/resident 情况猜 baseline，再探测其他 mode，在最小可行 II 和后续目标之间选择结果。环境变量 `TL_SUNMMIO_ILP_FORCE_BANK_FLIP_MODE` 可用于诊断。

## 12. 求解流程

```text
ResourceLowerBound
  -> 分窗口搜索 II
  -> 对候选 II 做 feasible-only SolveFixedII(optimize_t=false)
  -> 比较 bank flip modes
  -> 得到最小可行 II
  -> 可选 stage shrink / problem rebuild
  -> 固定 II，SolveFixedII(optimize_t=true)
  -> 最小化 makespan T
  -> VerifySolution
```

固定 II 不可行不代表整个问题不可行。只有搜索范围和 mode 都失败才能报告无 schedule。

## 13. 验证

`VerifySolution` 重新计算并检查：

- node start/end 与 makespan
- dependency
- folded resource capacity
- bank slot conflict
- bank port conflict

只有 `verify.ok=true` 的解才能写入成功 annotations。图形不是 verifier。

## 14. 解到 annotations

`t_i` 决定 command 的绝对排序；`floor(t_i/II)` 和 `m_i` 决定它属于哪个 logical iteration/slot。Planner 据此生成 prologue、steady body 和 epilogue order token `<iter>-<cmd>`。

`z_f`、flip mode、flow delta 和 producer/consumer phase进一步生成 runtime bank start/writer/reader/delta parity maps。`makespan` 与 `II` 决定 `stage_count=ceil(makespan/II)`，lifetime analysis 决定哪些 buffer 真正需要 multiversion。

## 15. 实现索引

- 变量和普通约束：`BuildModel`
- Bank conflict：`AnalyzeWriteReadConflict`、`AnalyzeFlowConflict`
- 条件 bank 关系：`AddConditionalBankRelation`、`AddConditionalParity`
- 固定 II：`SolveFixedII`
- II 搜索：`FindMinimalIIForMode`
- Mode 搜索：`FindMinimalIIAcrossFlipModes`
- 验证：`VerifySolution`
- Annotation：`SunmmioPipelinePlannerILP` 的最终 annotation 构造段

