# Dynamic GEMM 全链路案例

材料目录：`artifacts/parity/gemm_dynamic_ilp_stage2/`。

## 1. 输入和输出

按以下顺序阅读：

```text
00_before_pipeline_ir.py
ilp_problem.json
ilp_solution.json
01_after_pipeline_planning_ir.py
01a_pipeline_annotations.json
02_final_injected_ir.py
figure/ilp_solution/*.png
```

该 case 最终得到 `II=6`、`makespan=8`、`stage_count=2`，solution verifier 全部通过。

## 2. 六个 command

| ID | 命令 | latency | 资源 |
|---:|---|---:|---|
| 0 | Global A -> A_rsram_stage | 2 | odma0 |
| 1 | A_rsram_stage -> A_shared | 2 | odma1 + asram.in |
| 2 | Global B -> B_shared | 2 | odma0 + wsram.in |
| 3 | 第一条 MMA | 2 | tensor_core + wsram.out + asram.out |
| 4 | 下一份 A -> A_shared | 2 | odma1 + asram.in |
| 5 | 第二条 MMA | 2 | tensor_core + wsram.out + asram.out |

这里的多个资源不是先后 phase，而是同一 command 的同步占用。

## 3. 依赖

Problem 包含 18 条边。同 iteration 的关键 RAW：

```text
0 -> 1      A 先进入 RSRAM，再进入 ASRAM
1 -> 3      第一条 MMA 等待 A_shared
2 -> 3      第一条 MMA 等待 B_shared
4 -> 5      第二条 MMA 等待下一份 A_shared
2 -> 5      第二条 MMA 复用 B_shared
```

同时还有 WAR/WAW 和 loop-carried edge，例如 `3 -> 4, delta=1`，防止下一 iteration 写 A_shared 时覆盖仍在读取的数据。自环 `0->0, delta=2`、`2->2, delta=2` 表达 recurrence/resource ordering。

## 4. 四条 SRAM flow

| Flow | Buffer | Producer -> Consumer | Memory | precolor |
|---:|---|---|---|---:|
| 0 | A_shared | 1 -> 3 | ASRAM | 0 |
| 1 | B_shared | 2 -> 3 | WSRAM | -1 |
| 2 | B_shared | 2 -> 5 | WSRAM | -1 |
| 3 | A_shared | 4 -> 5 | ASRAM | 1 |

四条 flow 的写读 duration 都是 2。A_shared 的两个 writer precolor 相反，因此 `z_0 + z_3 = 1`。B_shared 两条 flow 来自相同 `(producer=2,memory=WSRAM)`，因此模型强制 `z_1=z_2`。

## 5. 为什么 II 不能更小

每轮存在两个 latency=2 的 MMA，共占用 4 个 tensor-core folded slots；还有 ODMA、SRAM 端口和 loop-carried constraints。资源下界只是起点，bank overlap 与依赖进一步限制可行性。Planner 对候选 II 做 feasible-only 求解，最终最小可行值为 6。

## 6. 最终时间

| Command | `t` | `m=t mod 6` | `y=floor(t/6)` |
|---:|---:|---:|---:|
| 0 | 0 | 0 | 0 |
| 1 | 2 | 2 | 0 |
| 2 | 2 | 2 | 0 |
| 3 | 4 | 4 | 0 |
| 4 | 4 | 4 | 0 |
| 5 | 6 | 0 | 1 |

Command 5 从下一个 II 的 slot 0 开始，因此 makespan 是 8，而不是 6。`ceil(8/6)=2`，对应 stage count 2。

## 7. Bank 结果

Solution 中：

- Flow 0，A_shared 1->3：pong。
- Flow 3，A_shared 4->5：ping。
- Flow 1/2，B_shared：pong。

Annotations 中使用整数 phase 表示同一语义：

```text
A_shared start phase = 1
writer 1 phase = 1
writer 4 phase = 0
reader 3 phase = 1
reader 5 phase = 0

B_shared start phase = 1
writer 2 phase = 1
reader 3/5 phase = 1
```

两条 A flow 使用相反 bank。B 只写一次并供两条 MMA 读取，两条 read flow 保持同一 bank。

## 8. Order 生成

Planning annotations：

```text
prologue: 0-0, 0-1, 0-2, 0-3, 0-4
body:     1-0, 0-5, 1-1, 1-2, 1-3, 1-4
epilogue: 1-5
```

这表示稳定态 body 同时包含前一 logical iteration 的尾部 MMA 和下一 iteration 的 load/compute。Injection 不能按原 statement 顺序简单复制，必须严格按 token 重建。

## 9. Buffer 重写

`A_rsram_stage`、`A_shared`、`B_shared` 都出现在 `versioned_buffers`。但 solved lifetime 判断 `runtime_multiversion_buffers=[]`，说明 bank/version 语义可由当前两阶段布局表达，无需再增加独立 runtime version axis。

`A_shared` 和 `B_shared` 出现在 `runtime_banked_buffers`，injection 根据 command iteration 和 phase 选择 ping/pong。

## 10. 如何复现图片

```bash
python tools/final_visual.py \
  artifacts/parity/gemm_dynamic_ilp_stage2/ilp_solution.json \
  --num-iterations 4 \
  --output-root /tmp/gemm-dynamic \
  --flat-output
```

输出四张图。先用 Gantt 核对 command 0..5 的时间，再用 SRAM/pingpong 图核对 A/B flow。

## 11. 正确性结论

该 case 的 `verify` 中 node time、dependency、resource slot、bank slot 和 bank port 均为 true。这能证明模型内一致性；不能单独证明真实硬件性能，性能应使用 benchmark runtime cycles。

