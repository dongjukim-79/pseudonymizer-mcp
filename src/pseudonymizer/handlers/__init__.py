"""파일 형식별 읽기·쓰기. 형식이 늘면 여기에 등록한다."""

from __future__ import annotations

from pathlib import Path

from . import csv as csv_handler
from . import docs as docs_handler
from . import xlsx as xlsx_handler
from .base import SheetData

HANDLERS = {".xlsx": xlsx_handler, ".csv": csv_handler}
DOC_FORMATS = docs_handler.FORMATS


def is_tabular(path: Path) -> bool:
    return Path(path).suffix.lower() in HANDLERS


def is_document(path: Path) -> bool:
    return Path(path).suffix.lower() in DOC_FORMATS


def handler_for(path: Path):
    return HANDLERS.get(Path(path).suffix.lower())


__all__ = ["DOC_FORMATS", "HANDLERS", "SheetData", "docs_handler", "handler_for", "is_document", "is_tabular"]
