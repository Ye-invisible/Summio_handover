# 源码与测试映射

## 基线

- Origin：`git@github.com:Ye-invisible/Tilelang.git`
- Upstream：`git@github.com:SUNMMIO/TileLang.git`
- Branch：`feature/sunmmio-transpose-pr298`
- Commit：`92048665cc20f7a617d6ad86a65f8bab56aed21d`

## 核心文件

| Tilelang 路径 | 职责 |
|---|---|
| `src/transform/sunmmio_pipeline_planning_ilp.cc` | 图提取、ILP、II/mode 搜索、验证、annotations |
| `src/transform/inject_sunmmio_pipeline_ilp.cc` | ILP order、bank 和 multiversion 注入 |
| `src/transform/sunmmio_pipeline_planning.cc` | Greedy DDG、coloring、schedule、fallback |
| `src/transform/inject_sunmmio_pipeline.cc` | Greedy order 与 ping/pong 注入 |
| `src/transform/sunmmio_pipeline_planning/resource_types_for_ilp.h` | ILP 资源分类 |
| `src/transform/sunmmio_pipeline_planning/pipeline_diagnostic.h` | applied/fallback diagnostic |
| `src/transform/sunmmio_pipeline_planning/stmt_read_write_collector.h` | region 读写收集 |
| `src/target/sunmmio/cost_model.cc` | command latency |
| `src/target/sunmmio/sunmmio_mlir_memory.cc` | ping/pong 下沉到 MLIR |
| `src/transform/lower_opaque_block.cc` | alloc 属性传递 |
| `tilelang/engine/phase.py` | Greedy/ILP pipeline 分流 |
| `tilelang/transform/pass_config.py` | PassConfig keys |

`source/` 保留上述核心文件的只读审阅快照。它不是可构建工程。

## 权威测试

测试不再复制进本仓库，避免与 Tilelang 漂移：

- `testing/python/transform/test_sunmmio_pipeline_ilp_pass.py`
- `testing/python/transform/test_sunmmio_pipeline_ilp_minimal.py`
- `testing/python/transform/test_tilelang_transform_sunmmio_pipeline_strict.py`
- `testing/python/transform/test_sunmmio_pipeline_greedy_collective.py`
- `testing/python/transform/test_sunmmio_pipeline_ilp_async_ops.py`
- `testing/python/transform/test_tilelang_transform_sunmmio_pipeline_ffn.py`
- `testing/python/sunmmio/codegen/test_pipeline_ping_pong_opt_validate.py`

## 关键提交

| Commit | 内容 |
|---|---|
| `b520d345` | ILP planning + injection 初次完整合入 |
| `303da952` | ILP multiversion 与 Greedy stage slot |
| `8ccd90a9` | Greedy coloring 与配置增强 |
| `9e82a3eb` | semantic dependency 与 diagnostics |
| `3994ab1b` | Greedy collective 加固 |
| `8e7ee8e8` | Transpose 建模 |
| `92048665` | HiGHS 构建与打包 |

`archive/patches/` 保存其中五个关键提交的 `git format-patch`，仅用于审阅历史，不保证可在任意目标分支按顺序直接应用。

