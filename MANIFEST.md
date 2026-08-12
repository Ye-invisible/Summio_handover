# 收录边界

## 当前材料

- `docs/`：当前设计说明、Dynamic GEMM 教程、工具和复现指南。
- `artifacts/parity/`：四组 before/planned/annotations/injected/problem/solution 样例。
- `artifacts/benchmarks/2026-08-11/`：精简性能结果、summary、planned/measured 图。
- `tools/`：ILP solution 画图和环境检查。
- `validation/`：精简的端到端复现框架。
- `source/`：核心 pass/helper 审阅快照。
- `reference/`：权威 Tilelang 路径、测试和 commit 映射。

## 历史材料

- `archive/patches/`：关键提交 patch。
- `archive/historical-reports/`：旧报告和环境记录。
- `archive/experimental-tools/`：不属于当前标准流程的缩放/解还原工具。

## 明确不收录

- 完整 Tilelang 源码和构建系统。
- Tilelang 测试副本；只保留权威路径。
- 原始 gem5 operation trace、ELF、events JSONL、Perfetto trace。
- 缓存、构建目录和重复生成日志。
- `final_ilp` 仓库内容。

