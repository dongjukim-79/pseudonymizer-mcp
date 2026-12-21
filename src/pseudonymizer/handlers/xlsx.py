"""xlsx 읽기·쓰기 (openpyxl). 값은 계산된 값을 우선, 없으면 수식 문자열."""

from __future__ import annotations

from pathlib import Path

import openpyxl

from .base import SheetData


def sheet_summaries(path: Path) -> list[tuple[str, int]]:
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        return [(ws.title, ws.max_row or 0) for ws in wb.worksheets]
    finally:
        wb.close()


def read(path: Path) -> list[SheetData]:
    wb_v = openpyxl.load_workbook(path, data_only=True)
    wb_f = openpyxl.load_workbook(path, data_only=False)
    out = []
    for ws_v, ws_f in zip(wb_v.worksheets, wb_f.worksheets):
        rows = []
        for rv, rf in zip(ws_v.iter_rows(values_only=True), ws_f.iter_rows(values_only=True)):
            rows.append([v if v is not None else f for v, f in zip(rv, rf)])
        # 숨은 자리: 셀 메모(작성자는 읽지 않음). 머리글·바닥글·하이퍼링크·정의된 이름은 내보내지 않는다.
        comments = {(c.row, c.column): c.comment.text for row in ws_f.iter_rows() for c in row if c.comment}
        out.append(SheetData(name=ws_v.title, rows=rows, hidden=ws_v.sheet_state != "visible",
                             extra={"comments": comments}))
    return out


def write_copy(src: Path, dst: Path, sheet_index: int, edits: list[tuple[int, int, object]]) -> None:
    wb = openpyxl.load_workbook(src)
    ws = wb.worksheets[sheet_index]
    for r, c, v in edits:
        ws.cell(row=r, column=c, value=v)
    dst.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dst)


def read_cell(path: Path, sheet_index: int, row: int, col: int) -> object:
    wb = openpyxl.load_workbook(path)
    return wb.worksheets[sheet_index].cell(row=row, column=col).value
