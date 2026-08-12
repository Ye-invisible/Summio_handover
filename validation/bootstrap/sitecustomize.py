"""Select a mounted TileLang worktree before an existing editable install."""

from __future__ import annotations

import os
from pathlib import Path
import sys


root_value = os.environ.get("FINAL_TILELANG_ROOT")
if root_value:
    root = Path(root_value).resolve()
    package = root / "tilelang" / "__init__.py"
    library = root / "build" / "lib" / "libtilelang.so"
    if not package.is_file():
        raise RuntimeError(f"FINAL_TILELANG_ROOT has no TileLang package: {root}")
    if not library.is_file():
        raise RuntimeError(f"TileLang is not built: {library}")

    # A uv/scikit-build editable finder precedes PathFinder and otherwise wins
    # even when the requested worktree is first on PYTHONPATH.
    sys.meta_path[:] = [
        finder
        for finder in sys.meta_path
        if not (
            finder.__class__.__module__.startswith("_editable_")
            and "tilelang" in finder.__class__.__module__.lower()
        )
    ]
    root_string = str(root)
    if root_string in sys.path:
        sys.path.remove(root_string)
    sys.path.insert(0, root_string)
