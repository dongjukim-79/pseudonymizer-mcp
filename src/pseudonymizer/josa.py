"""복원 뒤 조사 교정.

AI는 토큰 뒤에 조사를 붙일 때 실명의 받침을 모른다(⟦이름_7f3a9c⟧은/는 중 아무거나).
복원한 값의 마지막 글자 받침에 맞게 바로 뒤 조사를 고친다. 한글로 끝나지 않는 값(숫자·영문)은 건드리지 않는다.
"""

from __future__ import annotations

import re

# (받침 있을 때, 받침 없을 때). 긴 것부터 맞춘다.
PAIRS = [
    ("이라고", "라고"), ("이라는", "라는"), ("이랑", "랑"), ("이나", "나"), ("이며", "며"), ("이여", "여"),
    ("으로", "로"), ("은", "는"), ("이", "가"), ("을", "를"), ("과", "와"), ("아", "야"),
]
_ALTS = sorted({x for p in PAIRS for x in p}, key=len, reverse=True)
_LOOKUP = {}
for a, b in PAIRS:
    _LOOKUP[a] = (a, b)
    _LOOKUP[b] = (a, b)
# 조사 뒤에 이어 붙을 수 있는 말(와의, 으로부터, 이나마 …). 그 밖의 한글이 이어지면 조사가 아니라 낱말로 본다.
_TAIL = r"(?:의|도|만|부터|서|까지|요|마)?"
PARTICLE_RE = re.compile(r"(" + "|".join(map(re.escape, _ALTS)) + r")(" + _TAIL + r")(?![가-힣])")


def jong(ch: str) -> int | None:
    """한글 음절의 받침 번호(0=없음, 8=ㄹ). 한글이 아니면 None."""
    o = ord(ch) - 0xAC00
    if 0 <= o < 11172:
        return o % 28
    return None


def pick(word: str, particle: str) -> str:
    if not word:
        return particle
    j = jong(word[-1])
    pair = _LOOKUP.get(particle)
    if j is None or pair is None:
        return particle
    with_b, without_b = pair
    if with_b == "으로":
        return "로" if j in (0, 8) else "으로"  # ㄹ 받침은 '로'
    return with_b if j else without_b


def fix_after(value: str, rest: str) -> str:
    """value 바로 뒤에 오는 rest의 첫 조사를 고친 rest를 돌려준다."""
    m = PARTICLE_RE.match(rest)
    if not m:
        return rest
    return pick(value, m.group(1)) + m.group(2) + rest[m.end():]
