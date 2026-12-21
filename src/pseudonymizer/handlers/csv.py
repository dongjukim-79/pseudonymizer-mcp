"""csv 읽기·쓰기. 인코딩은 UTF-8(BOM 포함) → CP949 순으로 시도하고, 쓸 때 원래 인코딩을 유지한다."""

from __future__ import annotations

import csv
import io
from pathlib import Path

from .base import SheetData

_BOM = b"\xef\xbb\xbf"


def _decode(path: Path) -> tuple[str, str]:
    raw = Path(path).read_bytes()
    for enc in (("utf-8-sig",) if raw.startswith(_BOM) else ("utf-8", "cp949")):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise ValueError("csv 인코딩을 알 수 없습니다(UTF-8·CP949 아님)")


def _rows(path: Path) -> tuple[list[list[str]], str, str]:
    text, enc = _decode(path)
    newline = "\r\n" if "\r\n" in text else "\n"
    return [list(r) for r in csv.reader(io.StringIO(text, newline=""))], enc, newline


def sheet_summaries(path: Path) -> list[tuple[str, int]]:
    rows, _, _ = _rows(path)
    return [(Path(path).stem, len(rows))]


def read(path: Path) -> list[SheetData]:
    rows, enc, _ = _rows(path)
    rows = [[(v if v != "" else None) for v in r] for r in rows]
    return [SheetData(name=Path(path).stem, rows=rows, extra={"encoding": enc})]


def write_copy(src: Path, dst: Path, sheet_index: int, edits: list[tuple[int, int, object]]) -> None:
    rows, enc, newline = _rows(src)
    for r, c, v in edits:
        while len(rows) < r:
            rows.append([])
        row = rows[r - 1]
        while len(row) < c:
            row.append("")
        row[c - 1] = "" if v is None else str(v)
    buf = io.StringIO(newline="")
    csv.writer(buf, lineterminator=newline).writerows(rows)
    dst.parent.mkdir(parents=True, exist_ok=True)
    Path(dst).write_bytes(buf.getvalue().encode(enc))


def read_cell(path: Path, sheet_index: int, row: int, col: int) -> object:
    rows, _, _ = _rows(path)
    if row - 1 < len(rows) and col - 1 < len(rows[row - 1]):
        return rows[row - 1][col - 1]
    return None
