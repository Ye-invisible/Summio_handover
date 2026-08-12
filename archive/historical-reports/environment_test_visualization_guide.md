# 环境、测试、绘图和 Perfetto 使用步骤

所有命令在 `general-dev-yesimeng` 容器中执行。

## 1. 加载环境

```bash
docker exec -it general-dev-yesimeng bash
cd /workspace/tilelang-samples
source build/env.sh
```

确认版本和实际加载路径：

```bash
python --version
clang --version
gem5-cli --version
echo "$SUNMMIO_GEM5"
awk '/^(TOOLCHAIN|GEM5)_VERSION/{print}' stack.lock
python - <<'PY'
from importlib.metadata import version
import tilelang, sunsim

print("tilelang:", tilelang.__version__, tilelang.__file__)
print("tilelang library:", tilelang._LIB_PATH)
print("sunsim:", version("sunsim"), sunsim.__file__)
PY
```

当前锁定基线是 Python 3.10.12、gem5-cli 0.2.1、sunsim 0.0.3、gem5
`0.260807+9764.c5a1b00e.py310`。gem5 的 native/GitLab artifact 版本由
`stack.lock` 控制，Python 包由 `uv.lock` 控制；不要再把旧的 `b386eb16` 当作当前默认值。

### 1.1 版本选择和记录规则

对同一组性能对比，必须同时固定下面三类版本：

1. TileLang 工作树的 commit、branch、PR #342 head 和 dirty 状态；
2. `stack.lock` 中的 toolchain、gem5 版本；
3. `uv.lock` 中的 sunsim、gem5-cli 版本，以及 `gem5-cli analyze` 使用的 profile。

推荐把版本写入实验目录名或单独的 metadata，而不是只依赖容易过期的文字说明：

```bash
git -C "$FINAL_TILELANG_ROOT" status --short --branch
git -C "$FINAL_TILELANG_ROOT" rev-parse HEAD
git -C "$FINAL_TILELANG_ROOT" rev-parse refs/pr-review/342-latest
awk '/^(TOOLCHAIN|GEM5)_VERSION/{print}' stack.lock
gem5-cli --version
```

运行 `run_gem5_trace.sh` 时还要保留启动日志中的 `git info HEAD:<commit>`，并确认它与
`stack.lock` 的 gem5 commit 一致。`SUNMMIO_GEM5` 是 gem5 安装根目录，不是可执行文件；
实际二进制是 `$SUNMMIO_GEM5/build/RISCV/gem5.opt`。

需要切换版本时：

- TileLang：当前统一使用 `/workspace/Tilelang-devcodegen-latest`，其完整工作树和子模块必须
  对齐 [SUNMMIO/TileLang PR #342](https://github.com/SUNMMIO/Tilelang/pull/342)；不要再切换
  `Tilelang-current`、`Tilelang-ilp-offset-fix`，也不要把 PR 的单个文件或单个 commit 摘到
  另一条基线上。
- gem5/toolchain：修改 `stack.lock` 的精确版本后执行 `make deps`，再执行 `make verify`；
  正式对比不要使用 `latest`。
- Python 工具：修改依赖并更新 `uv.lock`，然后执行 `make venv` 和 `make verify`。
- profile：A4E 800 MHz 当前使用 `a4e-800mhz-0720`，报告中必须记录 profile 名称。

原因是 TileLang 决定生成的 ELF 和调度，gem5/toolchain 决定仿真语义，gem5-cli profile
决定事件解释和时间换算。任一项变化都可能改变周期数或时间线，不能把不同版本的结果当作
同一实验直接比较。目录名中即使包含旧 commit，也必须以 manifest、锁文件和实际启动日志为准。

## 2. 使用单个 TileLang 工作树

不要为 ILP、greedy 或某次实验复制整个 TileLang 仓库。宿主机
`/home/yesimeng/projects/<TileLang-worktree>` 在容器内对应
`/workspace/<TileLang-worktree>`；直接在这个挂载工作树中增量编译即可。

当前统一使用宿主机 `/home/yesimeng/projects/Tilelang-devcodegen-latest`，容器内对应
`/workspace/Tilelang-devcodegen-latest`。先刷新 PR #342 的独立 review ref：

```bash
git -C /home/yesimeng/projects/Tilelang-devcodegen-latest fetch upstream \
  pull/342/head:refs/pr-review/342-latest

git -C /home/yesimeng/projects/Tilelang-devcodegen-latest \
  show -s --format='%H %s' refs/pr-review/342-latest
git -C /home/yesimeng/projects/Tilelang-devcodegen-latest \
  status --short --branch
```

只有 `status --short` 无输出时才执行整体同步；有本地修改时先明确其归属，不能用强制切换
覆盖。同步命令如下：

```bash
cd /home/yesimeng/projects/Tilelang-devcodegen-latest
git switch -C pr342-sync refs/pr-review/342-latest
git submodule update --init --recursive

test "$(git rev-parse HEAD)" = \
  "$(git rev-parse refs/pr-review/342-latest)"
```

同步后的实验必须记录当前工作树 HEAD 和 `refs/pr-review/342-latest`，两者必须相等。如果
PR head 更新，重新执行整体同步、编译和测试。不能只复制 `inject_sunmmio_sync.cc` 的改动：
PR #342 的 transpose wait 处理依赖同一 PR 基线中的 transpose op 声明和测试；把局部补丁
应用到已经移除 transpose op 的其他基线会编译失败。

然后在容器内使用同一个挂载工作树编译。已有 `build/build.ninja` 时不要重新配置，
直接运行最后一条 Ninja 命令；首次才运行 CMake：

```bash
docker exec -it general-dev-yesimeng bash
cd /workspace/tilelang-samples
source build/env.sh
export FINAL_TILELANG_ROOT=/workspace/Tilelang-devcodegen-latest

cmake -S "$FINAL_TILELANG_ROOT" -B "$FINAL_TILELANG_ROOT/build" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DUSE_SUNMMIO=ON \
  -DUSE_CUDA=OFF \
  -DNPUIR_USE_LLVM_SOURCE_DIR=/workspace/tilelang-samples/build/llvm-project

ninja -C "$FINAL_TILELANG_ROOT/build" libtilelang.so
```

测试时通过启动器显式选择这一份 Python 源码。它会避开 venv 中原有的 editable
映射；源码包随后自动从同一工作树的 `build/lib` 加载 `libtilelang.so` 和
`libtvm.so`：

```bash
export PYTHONPATH="/workspace/tilelang-samples/samples/final_test/bootstrap:${PYTHONPATH:-}"

python - <<'PY'
import tilelang
print("python:", tilelang.__file__)
print("library:", tilelang._LIB_PATH)
PY
```

两条输出路径必须来自同一工作树。容器已经挂载该目录，因此不需要把 `.so` 再复制进容器。
也不要只替换 venv 中的 `libtilelang.so`：它依赖同一次构建的 `libtvm.so`、
`libhighs.so.1` 等库，而且 Python 调度代码必须与 C++ 注册接口匹配。若确实需要制作
独立运行目录，应执行 CMake install 或 wheel 安装，不能手工只复制一个 `.so`。

## 3. 跑 pipeline 测试

先运行当前工作树中的 pass 单测。例如 offset 修复分支：

```bash
cd "$FINAL_TILELANG_ROOT"
pytest -q testing/python/transform/test_tilelang_transform_sunmmio_pipeline.py
```

再运行单个 FFN ILP gem5 case：

```bash
cd /workspace/tilelang-samples
source build/env.sh
timeout --signal=INT 4m pytest samples/final_test/tests/test_pipeline.py -v -s \
  -k 'ffn_dynamic__ilp_stage2'
```

超过 4 分钟仍未结束时不要继续等待。确认 `gem5.opt` 已退出，再检查最新的
`build/sunsim_run_NNNN/gem5/m5out/stats.txt`。`simTicks` 持续增长而 `simInsts`
不变说明发生了运行时等待或死锁。

结果位于 `samples/final_test/out_pipeline/ffn_dynamic/ilp_stage2/`。检查 pipeline
确实应用且没有回退：

```bash
rg -n 'pipeline.applied|fallback_reason' \
  samples/final_test/out_pipeline/ffn_dynamic/ilp_stage2/01_after_pipeline_planning_ir.py
```

## 4. 其他测试

快速检查 pipeline pass，不运行 gem5：

```bash
pytest samples/final_test/tests/test_pipeline_passes.py -v -s
```

列出 case：

```bash
pytest samples/final_test/tests/test_pipeline.py --collect-only -q
```

运行 GEMM serial 和 ILP：

```bash
pytest samples/final_test/tests/test_pipeline.py -v -s \
  -k 'gemm_dynamic__serial'

pytest samples/final_test/tests/test_pipeline.py -v -s \
  -k 'gemm_dynamic__ilp_stage2'
```

结果位于：

```text
samples/final_test/out_pipeline/<kernel>/<mode>/
```

从 `run_manifest.json` 找到对应的 `build/sunsim_run_NNNN`。后续分析必须使用该
run 中的 `kernel.elf`。

## 5. 只采集前 N 个 iteration

`analyze --num-iterations N` 只会限制图中的 iteration 数量，不会限制 gem5 写入的
debug log。为避免生成巨大的 log 和 Perfetto，先用少量 debug flags 做一次轻量探测：

先从 `run_manifest.json` 读取与 case 严格对应的 run，并设置本次 iteration 数。下面以
前 10 个 iteration 为例；需要前 4 个时只改 `NUM_ITERATIONS=4`：

```bash
CASE_DIR=samples/final_test/out_pipeline/<kernel>/<mode>
NUM_ITERATIONS=10
RUN_DIR=$(jq -r .run_dir "$CASE_DIR/run_manifest.json")
RUN_DIR=${RUN_DIR/\/workspace\/tilelang-samples/.}
TRACE_TAG=first${NUM_ITERATIONS}
```

如果已有完整的 `operation_trace.log`，可以直接用它定位窗口，不必重复跑 probe。否则运行：

```bash
PROBE_TRACE="$CASE_DIR/visual/trace_probe/m5out/operation_trace.log"

bash samples/final_test/visual/run_gem5_trace.sh \
  "$RUN_DIR" \
  "$CASE_DIR/visual/trace_probe" \
  --debug-flags ODMA,TensorCore
```

用 probe trace 映射前 N 个 iteration，并读取实际 cycle window：

```bash
# 已有完整 trace 时，把 PROBE_TRACE 改为该 operation_trace.log。
python -m samples.final_test.visual.analyze \
  --case-dir "$CASE_DIR" \
  --trace "$PROBE_TRACE" \
  --num-iterations "$NUM_ITERATIONS" \
  --output-dir "$CASE_DIR/visual/analysis_${TRACE_TAG}"

WINDOW_JSON="$CASE_DIR/visual/analysis_${TRACE_TAG}/visual_summary.json"
jq '.outputs.displayed_cycle_window' "$WINDOW_JSON"
```

从 JSON 自动读取窗口并向两侧各留 32 cycle。gem5 仍会完成仿真，但只在这个窗口写
debug log：

```bash
read -r START END < <(
  jq -r '.outputs.displayed_cycle_window | "\(.[0] | floor) \(.[1] | floor)"' \
    "$WINDOW_JSON"
)
TRACE_START=$((START > 32 ? START - 32 : 0))
TRACE_END=$((END + 32))

bash samples/final_test/visual/run_gem5_trace.sh \
  "$RUN_DIR" \
  "$CASE_DIR/visual/trace_${TRACE_TAG}" \
  --start-cycle "$TRACE_START" \
  --end-cycle "$TRACE_END"

python -m samples.final_test.visual.analyze \
  --case-dir "$CASE_DIR" \
  --trace "$CASE_DIR/visual/trace_${TRACE_TAG}/m5out/operation_trace.log" \
  --num-iterations "$NUM_ITERATIONS" \
  --output-dir "$CASE_DIR/visual/analysis_${TRACE_TAG}_windowed"
```

## 6. 生成 HTML 和 Perfetto pftrace

```bash
TRACE_LOG="$CASE_DIR/visual/trace_${TRACE_TAG}/m5out/operation_trace.log"

# debug-start 所在 cycle 可能没有事件。gem5-cli 要求分析起点不能早于首条记录。
FIRST_TRACE_CYCLE=$(sed -n '1{s/^[[:space:]]*//; s/:.*//; p;}' "$TRACE_LOG")
FIRST_TRACE_CYCLE=$((FIRST_TRACE_CYCLE / 1000))
PROFILE_START=$((TRACE_START > FIRST_TRACE_CYCLE ? TRACE_START : FIRST_TRACE_CYCLE))

gem5-cli analyze \
  "$TRACE_LOG" \
  --elf "$RUN_DIR/kernel.elf" \
  --profile a4e-800mhz-0720 \
  --start-cycle "$PROFILE_START" \
  --end-cycle "$TRACE_END" \
  --output "$CASE_DIR/profile_report_${TRACE_TAG}"
```

输出包括：

```text
summary.json
diagnostics.json
bandwidth.csv
events.jsonl
report.html
trace.pftrace
```

如果 `summary.json` 提示存在多个 kernel invocation，确认选择的窗口属于目标 invocation：

```bash
jq .observation.kernel_window \
  "$CASE_DIR/profile_report_${TRACE_TAG}/summary.json"

jq .diagnostics.counts \
  "$CASE_DIR/profile_report_${TRACE_TAG}/summary.json"

jq '[.diagnostics[]? | select(.severity == "error")] | length' \
  "$CASE_DIR/profile_report_${TRACE_TAG}/diagnostics.json"
```

最后一条命令必须输出 `0`。窗口化 trace 出现 `trace_starts_after_zero` warning 是预期的；
error、kernel 不完整、ELF 与 manifest 不匹配则不能忽略。

如果发现多个 invocation、kernel 不完整或窗口边界不足，调整窗口后用严格模式重新运行：

```text
--start-cycle <开始 cycle> --end-cycle <结束 cycle> --strict --force
```

用 Perfetto 打开 `trace.pftrace` 即可查看 core、Vector、Tensor、ODMA 和存储流量
时间线。
