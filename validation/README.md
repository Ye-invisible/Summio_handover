# Validation Suite

本目录从 `tilelang-samples/samples/final_test` 精简而来，用于在完整 Tilelang + SunMMIO + gem5 环境中复现 serial、Greedy 和 ILP 三种模式。这里只保留核心 case runner、pipeline runtime tests 和 planned/measured 分析；专项诊断和历史 profile 生成器已移入历史来源仓库，不作为交接主线。

## 目录职责

- `kernels/`：kernel 与 host reference。
- `runtime_tests/`：pipeline pass 与 gem5 runtime 主测试。
- `suite/`：case registry、短 trace 校准和批量 runner。
- `visual/`：planned schedule 与 measured gem5 trace 分析。
- `bootstrap/`：从指定 Tilelang 工作树加载 Python 包和动态库。
- `pipeline_utils.py`：artifact、manifest、annotation 和 runtime summary 公共逻辑。

## 前提

本仓库不是完整构建树。运行前必须有：

- 已构建的 Tilelang SunMMIO 工作树。
- 与该工作树匹配的 `libtilelang.so`、`libtvm.so` 和 HiGHS。
- sunsim/gem5 运行环境。
- `numpy`、`matplotlib`、`pytest`。

先记录环境：

```bash
python tools/check_environment.py \
  --tilelang-root /path/to/Tilelang \
  --output results/environment.json
```

## 快速 pass 测试

从本仓库根目录运行：

```bash
export PYTHONPATH="$PWD/validation/bootstrap:$PWD:${PYTHONPATH:-}"
pytest -q validation/runtime_tests/test_pipeline_passes.py -v -s
```

## Case matrix

```bash
python -m json.tool validation/suite/cases.json
pytest validation/runtime_tests/test_pipeline.py --collect-only -q
```

默认 case 覆盖复杂 FFN、FlashAttention、fork-join GEMM、QKV SUMMA 和非对称 pipeline。`kind=comparison` 的 case 定义 serial、Greedy stage 2、ILP stage 2，可计算 speedup；`kind=planner_stress` 只比较 planner，目前没有 serial runtime baseline。

## 两阶段运行

第一阶段用短 serial trace 校准不同资源的 measured cost：

```bash
python -m validation.suite.run \
  --run-id calibration-001 \
  --case fork_join_gemm \
  --calibrate-only
```

检查 `results/calibration-001/manifest.json` 后跑完整矩阵：

```bash
python -m validation.suite.run \
  --run-id pipeline-001 \
  --case fork_join_gemm \
  --faster 10
```

完整 suite 默认设置 `FINAL_PIPELINE_ALLOW_FALLBACK=0`，避免 ILP/Greedy 回退到 serial 后仍被当作成功结果。

## 输出契约

默认输出到仓库根目录 `results/<run-id>/`，该目录被 Git 忽略。每次 run 至少包含：

- 顶层 `manifest.json`：case、校准、faster 选择。
- 每 case 的 `run_manifest.json`：请求/实际模式、stage、gem5 run 路径。
- `summary.json`：cycles、误差、mismatched、pipeline 状态。
- before/planned/injected TIR 和 annotations。
- ILP problem/solution，若该 case 使用 ILP。
- MLIR、LLVM IR、runtime 数组和诊断，若测试生成。
- planned 和 measured 图，若运行相应分析。

正式报告必须引用 manifest，不要只依赖目录名或人工记录。

## 汇总

```bash
python validation/summarize_pipeline.py \
  --root results/pipeline-001/full \
  --output results/pipeline-001/performance_summary.json

python -m validation.visual.compare_pipeline_modes \
  --pipeline-root results/pipeline-001/full \
  --output results/pipeline-001/runtime_comparison.png
```

## Measured trace

```bash
python -m validation.visual.analyze \
  --case-dir results/pipeline-001/full/gemm_dynamic/ilp_stage2 \
  --run-dir /path/to/sunsim_run_xxxx \
  --trace-if-missing \
  --num-iterations 4
```

Planner 时间单位不能直接解释为 gem5 cycle。对比重点是资源顺序、允许的 overlap 和 bubble；端到端 cycles 以 runtime summary 为准。
