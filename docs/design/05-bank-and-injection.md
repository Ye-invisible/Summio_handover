# Bank、版本化与注入

## Planning 与 injection 的契约

Planning 输出的是逻辑决策，injection 必须把同一套 iteration、bank 和 version 语义落到 TIR。只修改一端可能产生静默数值错误。

## Bank annotations

- `runtime_bank_start_phases`：buffer 的逻辑起始 phase。
- `runtime_bank_writer_phases`：每个 writer command 的 phase。
- `runtime_bank_reader_phases`：每个 reader command 的 phase。
- `runtime_bank_read_delta_parities`：跨 iteration read 的附加 parity。
- `runtime_bank_flip_modes`：buffer 是否每个 II 翻转。
- `runtime_banked_buffers`：普通 ping/pong buffer。
- `runtime_resident_banked_buffers`：驻留值的 banked buffer。

## Version annotations

- `versioned_buffers`：语义上跨 iteration 使用的 buffer。
- `runtime_multiversion_buffers`：结合实际 solved lifetime 后仍需要额外 version axis 的子集。

Lifetime pruning 只改变物理版本数量，不能改变数据依赖或 bank phase。

## Injection 步骤

1. 校验 order、bank 和 buffer annotations。
2. 解析 `<iter>-<cmd>` token。
3. 克隆并排列 prologue/body/epilogue statements。
4. 为 runtime multiversion buffer 增加版本轴。
5. 为 banked buffer 建立 ping/pong 物理映射。
6. 按 command iteration、writer/reader phase 和 delta parity 重写索引。
7. 删除 planning-only annotations，保留下游需要的 buffer 属性。

## 下游

`lower_opaque_block.cc` 收集 alloc 上的 ping/pong 属性，`sunmmio_mlir_memory.cc` 将属性传到 SUVM/NPU-IR。TIR 测试通过并不足够；升级 NPU-IR 后需要重跑 ping/pong validate 和 LLVM 编译测试。

## 审计方法

从 parity case 选择一个 buffer：

1. 在 problem 的 flows 中找到 producer/consumer。
2. 在 solution 中核对 start bank 和读写时间。
3. 在 annotations 中核对 writer/reader/start phase。
4. 在 injected IR 中核对相邻 iteration 的实际索引。
5. 对照 ping/pong 图确认 wrap 后的物理 bank。

