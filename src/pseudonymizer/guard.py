"""출력 가드: MCP 응답이 나가기 직전 마지막 검사.

1) 1등급·연락처 패턴(주민·여권·면허·비밀번호·카드·전화·이메일·계좌)이 있으면 막는다.
2) 매핑표의 실값이 문자열에 그대로 있으면 막는다.
"""

from __future__ import annotations

from .detectors import detect
from .vault import Vault


class GuardError(RuntimeError):
    def __init__(self, reasons: list[str]):
        super().__init__("출력 가드가 응답을 막았습니다: " + ", ".join(reasons))  # 종류만(실값 없음)
        self.reasons = reasons  # 종류만 담는다(실값 금지)


def check(text: str, vault: Vault) -> None:
    reasons = sorted({f"패턴:{h.type}" for h in detect(text)})
    for t, v in vault.values():
        if len(v) >= 2 and v in text:
            reasons.append(f"실값:{t}")
            break
    if reasons:
        raise GuardError(reasons)
