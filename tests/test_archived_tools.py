import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_archived_ilp_solution_renders_four_views(tmp_path):
    solution = ROOT / "artifacts/parity/gemm_dynamic_ilp_stage2/ilp_solution.json"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "validation.visual.ilp",
            str(solution),
            "--output-dir",
            str(tmp_path),
            "--iterations",
            "3",
        ],
        cwd=ROOT,
        check=True,
    )
    assert {path.name for path in tmp_path.glob("*.png")} == {
        "ilp4_gantt.png",
        "ilp4_pingpong_io.png",
        "ilp4_sram.png",
        "ilp4_sram_io.png",
    }
    assert all(path.stat().st_size > 0 for path in tmp_path.glob("*.png"))


def test_validation_case_registry_has_three_mode_baseline():
    registry = json.loads((ROOT / "validation/suite/cases.json").read_text())
    assert registry["schema_version"] == 1
    for case in registry["cases"]:
        assert {"greedy_stage2", "ilp_stage2"}.issubset(case["modes"])
        if case["kind"] == "comparison":
            assert "serial" in case["modes"]
        else:
            assert case["kind"] == "planner_stress"


def test_validation_uses_repository_package_name():
    for path in (ROOT / "validation").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "samples.final_test" not in text
        assert "validation.tests" not in text


def test_documented_runtime_support_boundary_is_preserved():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    known_issues = (ROOT / "docs/guides/known-issues.md").read_text(encoding="utf-8")
    assert "num_stages=2" in readme
    assert "暂不支持 pipeline 中的 `tl.sunmmio_transpose`" in known_issues
    assert "不同 version 的指针仍落到同一物理位置" in known_issues
