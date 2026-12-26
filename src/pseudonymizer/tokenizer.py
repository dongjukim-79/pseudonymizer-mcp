"""토큰 형식과 정규화.

토큰: ⟦종류_6자리hex⟧ (충돌 시 8자리). U+27E6/U+27E7 괄호를 써서 일반 텍스트와 겹치지 않게 한다.
"""

from __future__ import annotations

import re
import unicodedata

OPEN, CLOSE = "⟦", "⟧"
TOKEN_RE = re.compile(r"⟦([^_⟧⟦]+)_([0-9a-f]{6}|[0-9a-f]{8})⟧")

TYPES = ("이름", "주민", "여권", "면허", "비밀", "전화", "이메일", "카드", "계좌", "사업자", "주소", "기타")  # 기타: 검토 화면에서 사람이 추가한 용어(사번·별명 등)

# 괄호가 깨지거나 바뀐 토큰 흔적(예: [이름_7f3a9c], ⟦이름_7f3a9⟧)
LOOSE_TOKEN_RE = re.compile(r"(?:" + "|".join(TYPES) + r")_[0-9a-fA-F]{4,}")


def make_token(type_: str, hexid: str) -> str:
    return f"{OPEN}{type_}_{hexid}{CLOSE}"


def normalize(type_: str, value: str) -> str:
    v = unicodedata.normalize("NFC", str(value)).strip()
    if type_ in ("주민", "전화", "카드", "계좌", "사업자"):
        return re.sub(r"\D", "", v)
    if type_ == "이메일":
        return v.lower()
    if type_ == "여권":
        return re.sub(r"\s", "", v).upper()
    if type_ in ("면허", "비밀"):
        return re.sub(r"\s", "", v)
    return re.sub(r"\s+", " ", v)


def find_tokens(text: str) -> list[tuple[str, str, str]]:
    """(전체 토큰, 종류, hex) 목록."""
    return [(m.group(0), m.group(1), m.group(2)) for m in TOKEN_RE.finditer(text)]


def broken_token_fragments(text: str) -> list[str]:
    """정상 토큰을 뺀 뒤 남은 괄호·토큰 흔적. 하나라도 있으면 복원을 멈춘다."""
    rest = TOKEN_RE.sub(" ", text)
    frags = []
    if OPEN in rest or CLOSE in rest:
        frags.append("괄호 불일치")
    frags.extend(LOOSE_TOKEN_RE.findall(rest))
    return frags
