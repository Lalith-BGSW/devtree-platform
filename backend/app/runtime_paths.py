from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    configured = os.environ.get("DEVTREE_DATA_DIR", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    if getattr(sys, "frozen", False):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
        return base / "DevtreePlatform"
    return Path(__file__).resolve().parent.parent / "data"


def cache_dir() -> Path:
    if os.environ.get("DEVTREE_DATA_DIR", "").strip() or getattr(sys, "frozen", False):
        return data_dir() / "cache"
    return Path(__file__).resolve().parent.parent / ".cache"


def env_file() -> Path:
    if os.environ.get("DEVTREE_DATA_DIR", "").strip() or getattr(sys, "frozen", False):
        return data_dir() / ".env"
    return Path(__file__).resolve().parent.parent / ".env"