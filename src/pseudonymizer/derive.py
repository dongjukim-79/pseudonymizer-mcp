"""주민·외국인등록번호에서 파생속성(생년월일, 만 나이, 성별)을 계산한다."""

from __future__ import annotations

import re
from datetime import date

# 7번째 자리 → (세기, 성별). 5~8은 외국인등록번호.
_CENTURY = {"1": 1900, "2": 1900, "3": 2000, "4": 2000, "5": 1900, "6": 1900, "7": 2000, "8": 2000, "9": 1800, "0": 1800}


def birth_date(rrn: str) -> date | None:
    d = re.sub(r"\D", "", str(rrn))
    if len(d) != 13 or d[6] not in _CENTURY:
        return None
    try:
        return date(_CENTURY[d[6]] + int(d[0:2]), int(d[2:4]), int(d[4:6]))
    except ValueError:
        return None


def gender(rrn: str) -> str | None:
    d = re.sub(r"\D", "", str(rrn))
    if len(d) != 13 or birth_date(d) is None:
        return None
    return "남" if int(d[6]) % 2 == 1 else "여"


def age_at(rrn: str, ref: date) -> int | None:
    b = birth_date(rrn)
    if b is None:
        return None
    return ref.year - b.year - ((ref.month, ref.day) < (b.month, b.day))


def rrn_checksum_ok(rrn: str) -> bool:
    d = re.sub(r"\D", "", str(rrn))
    if len(d) != 13:
        return False
    w = [2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5]
    s = sum(int(d[i]) * w[i] for i in range(12))
    return (11 - s % 11) % 10 == int(d[12])


def derive(rrn: str, fields: list[str], ref: date) -> dict[str, object]:
    out: dict[str, object] = {}
    for f in fields:
        if f == "만나이":
            out[f] = age_at(rrn, ref)
        elif f == "성별":
            out[f] = gender(rrn)
        elif f == "출생연도":
            b = birth_date(rrn)
            out[f] = b.year if b else None
    return out
