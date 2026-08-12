#!/usr/bin/env python3
"""Print a machine-readable readiness report for the handover repository."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def command_version(command: list[str]) -> dict:
    executable = shutil.which(command[0])
    if executable is None:
        return {"available": False, "command": command[0]}
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    output = (result.stdout or result.stderr).strip().splitlines()
    return {
        "available": result.returncode == 0,
        "path": executable,
        "version": output[0] if output else "unknown",
    }


def module_info(name: str) -> dict:
    try:
        module = importlib.import_module(name)
    except Exception as error:  # Environment diagnostics must report all failures.
        return {"available": False, "error": f"{type(error).__name__}: {error}"}
    return {
        "available": True,
        "path": getattr(module, "__file__", None),
        "version": getattr(module, "__version__", None),
    }


def git_info(path: Path) -> dict:
    if not (path / ".git").exists():
        return {"available": False, "path": str(path)}

    def git(*args: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(path), *args], capture_output=True, text=True, check=False
        )
        return result.stdout.strip()

    return {
        "available": True,
        "path": str(path.resolve()),
        "commit": git("rev-parse", "HEAD"),
        "branch": git("branch", "--show-current"),
        "dirty": bool(git("status", "--short")),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tilelang-root",
        type=Path,
        default=Path(os.environ.get("TILELANG_ROOT", "/home/yesimeng/Tilelang")),
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    report = {
        "schema_version": 1,
        "python": {"executable": sys.executable, "version": sys.version.split()[0]},
        "commands": {
            "git": command_version(["git", "--version"]),
            "pytest": command_version(["pytest", "--version"]),
            "clang": command_version(["clang", "--version"]),
            "cmake": command_version(["cmake", "--version"]),
            "ninja": command_version(["ninja", "--version"]),
            "gem5-cli": command_version(["gem5-cli", "--version"]),
        },
        "modules": {
            name: module_info(name)
            for name in ("tilelang", "numpy", "matplotlib", "pytest")
        },
        "tilelang_repository": git_info(args.tilelang_root),
        "environment": {
            name: os.environ.get(name)
            for name in (
                "TILELANG_ROOT",
                "SUNMMIO_GEM5",
                "SUNSIM_RUN_ROOT",
                "HIGHS_THREADS",
                "LD_LIBRARY_PATH",
            )
        },
    }
    rendered = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    required = report["modules"]["tilelang"]["available"] and report["commands"]["pytest"]["available"]
    return 0 if required else 1


if __name__ == "__main__":
    raise SystemExit(main())
