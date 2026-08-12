"""Plot serial, greedy, and ILP runtime comparisons from pipeline summaries."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


MODES = ("serial", "greedy", "ilp")
COLORS = {"serial": "#6b7280", "greedy": "#e07a1f", "ilp": "#2878b5"}
DISPLAY_NAMES = {
    "ffn_dynamic": "Gated FFN",
    "flash_attention": "FlashAttention",
    "fork_join_gemm": "Fork-join GEMM",
    "qkv_summa_gemm": "QKV SUMMA",
}


def read_cases(root: Path) -> dict[str, dict[str, dict]]:
    cases: dict[str, dict[str, dict]] = {}
    for path in sorted(root.glob("*/*/summary.json")):
        item = json.loads(path.read_text(encoding="utf-8"))
        cases.setdefault(item["kernel"], {})[item["mode"]] = item
    incomplete = [name for name, modes in cases.items() if set(modes) != set(MODES)]
    if incomplete:
        raise RuntimeError(f"Missing serial/greedy/ilp summaries: {', '.join(incomplete)}")
    return cases


def plot(cases: dict[str, dict[str, dict]], output: Path) -> list[dict]:
    kernels = list(cases)
    x = np.arange(len(kernels))
    width = 0.24
    rows = []

    labels = [DISPLAY_NAMES.get(kernel, kernel) for kernel in kernels]
    fig, (cycles_ax, speedup_ax) = plt.subplots(1, 2, figsize=(14, 5.2))
    for index, mode in enumerate(MODES):
        values = [cases[kernel][mode]["cycles"] for kernel in kernels]
        bars = cycles_ax.bar(
            x + (index - 1) * width,
            values,
            width,
            label=mode,
            color=COLORS[mode],
        )
        cycles_ax.bar_label(bars, fmt="%d", fontsize=8, padding=3, rotation=90)

    for index, mode in enumerate(("greedy", "ilp")):
        values = [
            cases[kernel]["serial"]["cycles"] / cases[kernel][mode]["cycles"]
            for kernel in kernels
        ]
        bars = speedup_ax.bar(
            x + (index - 0.5) * 0.34,
            values,
            0.34,
            label=mode,
            color=COLORS[mode],
        )
        speedup_ax.bar_label(
            bars, labels=[f"{value:.3f}x" for value in values], fontsize=9, padding=3
        )

    cycles_ax.set_title("Runtime cycles")
    cycles_ax.set_ylabel("gem5 cycles")
    cycles_ax.set_xticks(x, labels)
    cycles_ax.legend()
    cycles_ax.grid(axis="y", alpha=0.2)
    speedup_ax.axhline(1.0, color="#333333", linestyle="--", linewidth=1)
    speedup_ax.set_title("Speedup relative to serial")
    speedup_ax.set_ylabel("Speedup (>1 is faster)")
    speedup_ax.set_xticks(x, labels)
    speedup_ax.legend()
    speedup_ax.grid(axis="y", alpha=0.2)
    fig.suptitle("Pipeline stress kernels: latest gem5", fontsize=14)
    fig.tight_layout()
    fig.savefig(output, dpi=220, bbox_inches="tight")
    plt.close(fig)

    for kernel in kernels:
        serial = cases[kernel]["serial"]["cycles"]
        for mode in MODES:
            item = cases[kernel][mode]
            rows.append(
                {
                    "kernel": kernel,
                    "mode": mode,
                    "cycles": item["cycles"],
                    "speedup_vs_serial": serial / item["cycles"],
                    "mismatched": item["mismatched"],
                }
            )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pipeline-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    cases = read_cases(args.pipeline_root)
    rows = plot(cases, args.output)
    json_path = args.json or args.output.with_suffix(".json")
    json_path.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    print(args.output)
    print(json_path)


if __name__ == "__main__":
    main()
