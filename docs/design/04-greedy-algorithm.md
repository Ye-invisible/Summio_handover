# Greedy 算法

## 1. 输入与依赖

Greedy 使用相同的 command、cost 和 buffer access 信息，但不构建 MILP。Local DDG 先为每个 buffer 找 writer/reader，再生成：

- RAW：reader 等待 producer。
- WAR：后续 writer 不能覆盖仍需读取的值。
- WAW：多个 writer 保持定义顺序。
- Loop-carried edge：通过 iteration distance 连接相邻逻辑 iteration。

Collective 还需要 launch、barrier、engine-wide wait 的模板顺序，不能只依赖普通 region overlap。

## 2. Bank coloring

对每个 `(buffer,writer)` 建相对颜色。相同 buffer 的 writer 按顺序分为两个 precolor 类：第 0、2、4 个 writer 同类，第 1、3、5 个 writer 同类，两个类相反。

实际 writer phase：

```text
writer_phase(buffer,writer) = search_bit(variable) XOR precolor
```

对应 reader：

```text
reader_phase = writer_phase XOR (distance & 1)
```

如果同一个 reader 从不同 flow 推导出矛盾 phase，该 coloring candidate 被丢弃。

独立变量数为 `b` 时最多有 `2^b` 个 candidate。`tl.sunmmio_faster=-1` 搜索全部；正数只检查前若干 candidate。这是编译时间与搜索完整性的明确权衡。

## 3. Global scheduling

每个 coloring candidate 都建立 expanded instruction graph。Scheduler 维护：

- command predecessor/successor
- execution device busy interval
- 四个物理 SRAM bank 的 busy-until
- versioned buffer instance identity
- template order edge

Ready command 必须同时满足：

1. predecessor 已完成；
2. execution resource 空闲；
3. 所需物理 bank 空闲；
4. buffer version/bank identity 不与其他访问冲突。

同一 start time 上，异步 launch 优先于 blocking compute，使 DMA/collective 能更早与计算重叠。最终 schedule 按 start time、issue priority 和 name 稳定排序。

## 4. Version 与 bank identity

普通 versioned buffer 的 instance 为 iteration slot。Runtime banked buffer 使用：

```text
slot = instruction.iter mod iter_mod
bank = (slot + writer_or_reader_phase) & 1
version = slot / 2
instance = bank*iter_mod + version
```

这就是 stage slot 修复必须同时修改 planner 和 injector 的原因：任何一端使用不同的 `iter_mod/phase` 都会访问错误实例。

## 5. Candidate 选择与验证

每个 coloring 生成 prologue/body/epilogue schedule，并经过 window/order/bank 验证。合法 candidate 才能进入选择。实现记录：

- `coloring_total_candidates`
- `coloring_evaluated_candidates`

限制 candidate budget 时，“未找到”只代表已评估前缀中没有合法/更优方案，不代表全空间无解。

## 6. Stage 组装

Scheduler 先构造 expanded steady window，再拆出：

- prologue：启动流水所需的前置 iteration commands。
- body：稳定态每轮执行顺序。
- epilogue：排空仍在飞行的 commands。

Order token 使用 `<logical-iteration>-<command-id>`。Injection 依赖 token 精确重建语句，command ID 必须稠密且可映射回原 statement。

## 7. 原子 fallback

以下情况必须回退原 loop：

- 不支持的 access/collective 语义
- DDG/expanded graph cycle
- coloring 矛盾
- schedule/window 验证失败
- prologue/body/epilogue 无法一致组装

Fallback loop 只保留 requested/mode/fallback diagnostic，不得残留成功 order annotations。

## 8. 实现索引

- DDG：`LocalDependencyGraph` 和 semantic dependency 构造
- Coloring：`BuildGreedyBankColorings`
- Bank 计算：`GetOccupiedSramBanks`、`LookupBankPhase`
- Scheduler：`GlobalPipelineScheduler`
- Stage 组装：`AssemblePipelineStages`
- 验证：`VerifyGreedySchedule`、`VerifyScheduledWindow`
- 入口：`SunmmioPipelinePlanner`

