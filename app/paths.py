from __future__ import annotations

import os
import sys
from pathlib import Path


APP_NAME = "FileConverterApp"
BASE_DIR = Path(__file__).resolve().parent.parent


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_root() -> Path:
    if is_frozen():
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return BASE_DIR


def default_storage_dir() -> Path:
    configured = os.environ.get("FILE_CONVERTER_STORAGE")
    if configured:
        return Path(configured)

    if is_frozen():
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / APP_NAME / "storage"
        return Path.home() / f".{APP_NAME}" / "storage"

    return BASE_DIR / "storage"


def database_path() -> Path:
    configured = os.environ.get("FILE_CONVERTER_DB")
    if configured:
        return Path(configured)
    return default_storage_dir() / "app.db"
