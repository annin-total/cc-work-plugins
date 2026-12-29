"""外部コマンドの場所を探す。"""

from __future__ import annotations

import os
from pathlib import Path


def find_tool(name: str) -> str | None:
    """PATH の絶対パスだけから探す。Windows の既定の探索は、作業中のリポジトリに置かれた偽物を拾う。"""
    filename = name + ".exe" if os.name == "nt" else name
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        candidate = os.path.join(entry, filename)
        if os.path.isabs(entry) and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return str(Path(candidate))
    return None
