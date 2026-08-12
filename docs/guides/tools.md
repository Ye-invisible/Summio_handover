# 工具使用说明

所有命令从仓库根目录执行。

## 1. ILP solution 四图

工具：`tools/final_visual.py`

用途：读取集成 ILP pass 导出的 solution JSON，生成调度和 SRAM bank 图。

### 输入最低要求

```text
ii                       正整数
makespan                 正整数
nodes                    node id -> start/slot/iteration/phases
flows                    flow 列表，含 write/read/release 和 start_bank
verify                   verifier 结果，建议存在且 ok=true
bank_slot_period         可选，默认 2*II
bank_capacity            可选；缺失时标题显示 unknown
```

### 命令

```bash
python tools/final_visual.py \
  artifacts/parity/gemm_dynamic_ilp_stage2/ilp_solution.json \
  --num-iterations 4 \
  --output-root /tmp/gemm-figures \
  --flat-output
```

不加 `--flat-output` 时输出到 `<output-root>/<solution-stem>/`。`--suffix trial` 会在文件名后增加 `_trial`。

### 输出

- `ilp4_gantt.png`：按执行资源展示 command phase；颜色区分 logical iteration。
- `ilp4_sram_io.png`：WSRAM/ASRAM 输入输出端口事件。
- `ilp4_sram.png`：每条 flow 的 write、resident、read、release 生命周期。
- `ilp4_pingpong_io.png`：物理 ping/pong bank 上的读写事件。

### 解读顺序

1. 先确认 `verify.ok=true`。
2. Gantt 检查依赖顺序和资源 overlap。
3. SRAM IO 检查同端口是否出现不合理重叠。
4. Flow 图检查 write 在 read 前、release 在最后一次 read 后。
5. Ping/pong 图检查跨 II wrap 后 bank 是否符合 flip/parity。

图片是诊断视图，不替代 solution verifier。

## 2. 环境检查

工具：`tools/check_environment.py`

```bash
python tools/check_environment.py \
  --tilelang-root /path/to/Tilelang \
  --output /tmp/environment.json
```

输出 Python、git/pytest/clang/cmake/ninja/gem5-cli、Python modules、Tilelang commit/branch/dirty 状态和关键环境变量。缺少 Tilelang 或 pytest 时退出码为 1。

## 3. Runtime 三模式对比

工具：`validation/visual/compare_pipeline_modes.py`

输入目录必须满足：

```text
<root>/<kernel>/serial/summary.json
<root>/<kernel>/greedy_stage2/summary.json
<root>/<kernel>/ilp_stage2/summary.json
```

命令：

```bash
python -m validation.visual.compare_pipeline_modes \
  --pipeline-root results/pipeline-001/full \
  --output results/pipeline-001/runtime-comparison.png \
  --json results/pipeline-001/runtime-comparison.json
```

输出 cycles 柱状图、相对 serial speedup 图和结构化 JSON。只适用于包含三模式的 `comparison` case；`planner_stress` case 不能计算 speedup。

## 4. 汇总 runtime summary

工具：`validation/summarize_pipeline.py`

```bash
python validation/summarize_pipeline.py \
  --root results/pipeline-001/full \
  --output results/pipeline-001/performance-summary.json
```

它扫描 `<kernel>/<mode>/summary.json`，生成统一表。正式报告应同时保留 suite manifest，避免 summary 脱离环境版本。

## 5. Measured gem5 trace

工具：`validation/visual/analyze.py`

已有 operation trace：

```bash
python -m validation.visual.analyze \
  --case-dir results/pipeline-001/full/gemm_dynamic/ilp_stage2 \
  --trace /path/to/operation_trace.log \
  --num-iterations 4
```

只有 sunsim run：

```bash
python -m validation.visual.analyze \
  --case-dir results/pipeline-001/full/gemm_dynamic/ilp_stage2 \
  --run-dir /path/to/sunsim_run_xxxx \
  --trace-if-missing \
  --num-iterations 4
```

主要输出：

- `measured_engine_commands.png`
- `measured_vc_instructions.png`（trace 有 VC event 时）
- `measured_memory_transactions.png`
- `engine_events.csv`、`vector_instructions.csv`、`memory_transactions.csv`
- `mapping_summary.json`、`visual_summary.json`
- `prediction_vs_measured.md`

Planner 时间单位与 gem5 cycles 不同。对照图用于比较资源顺序、overlap 和 bubble，端到端性能以 `summary.json` cycles 为准。

## 6. 批量分析

```bash
python -m validation.visual.analyze_all \
  --pipeline-root results/pipeline-001/full \
  --build-root /path/to/build \
  --output-root results/pipeline-001/visual \
  --num-iterations 4
```

使用前先运行 `--help` 核对当前参数。批量分析依赖每个 case 的 `run_manifest.json` 能定位正确 sunsim run。

## 7. 历史实验工具

以下工具已移到 `archive/experimental-tools/`：

- `make_scaled_problem.py`
- `adjust_solution_for_plot.py`

它们服务于早期的 latency ceil-div/还原实验，不是当前集成 ILP 标准流程。还原后的 schedule 没有重新通过原问题 verifier，不能作为正式 solution 或性能数据。

## 常见错误

### `ModuleNotFoundError: tilelang`

尚未加载完整 Tilelang 环境。先设置正确工作树和 `PYTHONPATH`，并确认 Python 源码与动态库来自同一构建。

### 找不到 `libhighs.so`

HiGHS runtime 没有随 Tilelang 动态库被正确加载。应使用完整 CMake install/wheel 或为匹配构建设置运行库路径，不要只复制 `libtilelang.so`。

### Solution 缺字段

先用 `python -m json.tool <solution>` 检查 JSON，再对照本节最低 schema。`bank_capacity` 缺失只影响标题；`nodes/flows` 缺失无法绘图。

### 图生成但结果不可信

检查 `verify.ok`、solution 与 problem/cost model 是否来自同一次运行，以及是否误用了历史缩放还原工具。

