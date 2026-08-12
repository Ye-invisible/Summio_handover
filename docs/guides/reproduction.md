# 构建、测试与复现

## 1. 固定基线

本仓库源码快照来自 Tilelang：

```text
branch: feature/sunmmio-transpose-pr298
commit: 92048665cc20f7a617d6ad86a65f8bab56aed21d
```

复现时记录 Tilelang、NPU-IR、toolchain、gem5、gem5-cli、sunsim 和 profile。不同版本结果不能直接混表。

## 2. 使用完整 Tilelang 工作树

本仓库不能编译 pass。将修改应用到完整 Tilelang 后构建：

```bash
cmake -S "$TILELANG_ROOT" -B "$TILELANG_ROOT/build" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DUSE_SUNMMIO=ON \
  -DUSE_CUDA=OFF
ninja -C "$TILELANG_ROOT/build" libtilelang.so
```

具体 NPU-IR/LLVM 参数以团队当前环境为准。不要只替换一个 `.so`。

## 3. Tilelang 回归路径

以下测试不再复制进交接仓库，权威版本在 Tilelang：

```text
testing/python/transform/test_sunmmio_pipeline_ilp_pass.py
testing/python/transform/test_sunmmio_pipeline_ilp_minimal.py
testing/python/transform/test_tilelang_transform_sunmmio_pipeline_strict.py
testing/python/transform/test_sunmmio_pipeline_greedy_collective.py
testing/python/transform/test_sunmmio_pipeline_ilp_async_ops.py
testing/python/transform/test_tilelang_transform_sunmmio_pipeline_ffn.py
testing/python/sunmmio/codegen/test_pipeline_ping_pong_opt_validate.py
```

核心命令：

```bash
cd "$TILELANG_ROOT"
pytest -q \
  testing/python/transform/test_sunmmio_pipeline_ilp_pass.py \
  testing/python/transform/test_sunmmio_pipeline_ilp_minimal.py \
  testing/python/transform/test_tilelang_transform_sunmmio_pipeline_strict.py \
  testing/python/transform/test_sunmmio_pipeline_greedy_collective.py \
  testing/python/transform/test_sunmmio_pipeline_ilp_async_ops.py \
  testing/python/transform/test_tilelang_transform_sunmmio_pipeline_ffn.py
```

有完整 NPU-IR 环境时再运行 codegen validate。

## 4. 导出 ILP 调试材料

```bash
export TL_SUNMMIO_ILP_PROBLEM_JSON=/tmp/ilp_problem.json
export TL_SUNMMIO_ILP_SOLUTION_JSON=/tmp/ilp_solution.json
```

出现 fallback 时检查 loop annotations 的 requested/applied/mode/fallback phase/reason。

## 5. Validation suite

```bash
export PYTHONPATH="$PWD/validation/bootstrap:$PWD:${PYTHONPATH:-}"
python tools/check_environment.py --tilelang-root "$TILELANG_ROOT"
python -m json.tool validation/suite/cases.json
```

先校准：

```bash
python -m validation.suite.run \
  --run-id calibration-001 \
  --case fork_join_gemm \
  --calibrate-only
```

再跑完整 case：

```bash
python -m validation.suite.run \
  --run-id fork-join-001 \
  --case fork_join_gemm \
  --faster 10
```

Suite 强制 `FINAL_PIPELINE_ALLOW_FALLBACK=0`，避免请求 ILP/Greedy 却实际跑 serial。

## 6. 验收标准

1. Planning：成功 annotations 完整，失败原子 fallback。
2. ILP：`verify.ok=true`。
3. Injection：order、shape、bank、version 与 planning 一致。
4. TIR tests：通过。
5. NPU-IR/LLVM validate：通过。
6. Runtime：`mismatched=0` 或符合明确 tolerance。
7. Performance：与同批次 serial 比较，不跨环境混用。

最近归档的 2026-08-11 suite 为 12 个 case 全部 `mismatched=0` 且无 fallback，详见 `artifacts/benchmarks/2026-08-11/REPORT.md`。

