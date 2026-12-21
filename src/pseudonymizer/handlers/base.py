from __future__ import annotations

import re
from dataclasses import dataclass, field

_CELL = re.compile(r"^([A-Z]{1,3})([1-9][0-9]{0,6})$")


@dataclass
class SheetData:
    name: str
    rows: list[list[object]]  # 0부터: rows[r-1][c-1]
    hidden: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def max_row(self) -> int:
        return len(self.rows)

    @property
    def max_col(self) -> int:
        return max((len(r) for r in self.rows), default=0)

    def get(self, row: int, col: int) -> object:
        if row - 1 < len(self.rows) and col - 1 < len(self.rows[row - 1]):
            return self.rows[row - 1][col - 1]
        return None


def col_letter(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def col_index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def parse_cell(addr: str) -> tuple[int, int]:
    m = _CELL.match(str(addr).strip().upper())
    if not m:
        raise ValueError("셀 주소 형식이 잘못됐습니다(예: F3)")
    return int(m.group(2)), col_index(m.group(1))
