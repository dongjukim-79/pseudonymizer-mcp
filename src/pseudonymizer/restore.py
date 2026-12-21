"""복원기: 토큰이 든 값을 매핑표로 실값으로 되돌린다.

매핑표에 없는 토큰, 종류가 맞지 않는 토큰, 깨진 토큰이 하나라도 있으면 RestoreError로 멈춘다(AI가 지어낸 토큰 방지).
"""

from __future__ import annotations

from .josa import fix_after
from .tokenizer import TOKEN_RE, broken_token_fragments
from .vault import Vault


class RestoreError(ValueError):
    pass


def restore_text(text: str, vault: Vault) -> str:
    frags = broken_token_fragments(text)
    if frags:
        raise RestoreError("깨진 토큰이 있습니다")

    out, pos = [], 0
    for m in TOKEN_RE.finditer(text):
        hit = vault.lookup(m.group(0))
        if hit is None:
            raise RestoreError("매핑표에 없는 토큰이 있습니다")
        if hit[0] != m.group(1):
            raise RestoreError("토큰 종류가 매핑표와 다릅니다")
        out.append(text[pos:m.start()])
        out.append(hit[1])
        pos = m.end()
        # 바로 뒤 조사를 실값 받침에 맞게(은/는, 이/가, 을/를, 과/와, 으로/로 …)
        nxt = TOKEN_RE.search(text, pos)
        seg_end = nxt.start() if nxt else len(text)
        fixed = fix_after(hit[1], text[pos:seg_end])
        text = text[:pos] + fixed + text[seg_end:]
    out.append(text[pos:])
    return "".join(out)


def restore_value(value: object, vault: Vault) -> object:
    if isinstance(value, str):
        return restore_text(value, vault)
    return value
