"""Render ILP solutions with the visualizer bundled in this repository."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


DEFAULT_VISUALIZER = Path(__file__).resolve().parents[2] / "tools" / "final_visual.py"


def render(solution: Path, output_dir: Path, iterations: int) -> None:
    visualizer = DEFAULT_VISUALIZER
    if not visualizer.is_file():
        raise FileNotFoundError(
            f"bundled ILP visualizer not found: {visualizer}"
        )
    subprocess.run(
        [
            sys.executable,
            str(visualizer),
            str(solution),
            "--num-iterations",
            str(iterations),
            "--output-root",
            str(output_dir),
            "--flat-output",
        ],
        check=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("solution", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--iterations", type=int, default=4)
    args = parser.parse_args()
    render(args.solution, args.output_dir, args.iterations)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
