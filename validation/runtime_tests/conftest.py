"""Make repository-local sample packages importable during pytest collection."""

from __future__ import annotations

import os
import sys
import importlib
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
repository_root = str(REPOSITORY_ROOT)
if repository_root not in sys.path:
    sys.path.insert(0, repository_root)

npuir_bin = os.environ.get("FINAL_NPUIR_BIN")
if npuir_bin:
    tilelang_env = importlib.import_module("tilelang.env")
    tilelang_env.TL_BINS.insert(0, npuir_bin)
