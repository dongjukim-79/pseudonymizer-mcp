"""자유 서술 속 이름·주소 탐지(ko-pii, MIT, 규칙 기반, 오프라인, 의존성 없음).

- 1등급 번호류는 detectors.detect가 먼저 맡고, 여기서는 PERSON·ADDRESS만 받아 겹치지 않는 구간만 더한다.
- 문맥 없는 단독 셀('홍길동')은 못 잡으므로 표의 이름 열은 policy.yaml 열 규칙이 계속 맡는다.
- ko-pii의 가역 vault·MCP 서버는 쓰지 않는다(실값을 응답에 돌려주는 구조라 우리 규칙과 맞지 않음).
- 임계값: 합성 벤치(n=200)에서 PERSON 0.5 → 정밀도 1.000·재현율 0.790, 0.7 → 재현율 0.680.
"""

from __future__ import annotations

from .detectors import Hit

LABEL_MAP = {"PERSON": "이름", "ADDRESS": "주소"}
MIN_CONF = {"PERSON": 0.5, "ADDRESS": 0.7}
MIN_CONF_SHORT_NAME = 0.8  # 두 글자 이름은 낱말과 헷갈리기 쉽다(예: '확인 필요'의 '필요'가 0.55)


def _detect_all():
    try:
        from ko_pii import detect_all
    except ImportError:  # pragma: no cover - 기본 의존성이지만 없어도 동작은 하게
        return None
    return detect_all


def available() -> bool:
    return _detect_all() is not None


def detect_ko_pii(text: str) -> list[Hit]:
    fn = _detect_all()
    if fn is None or not text or not any("가" <= ch <= "힣" for ch in text):
        return []
    out = []
    try:
        found = fn(text, include=list(LABEL_MAP))
    except Exception:  # 외부 라이브러리 오류로 가명화 전체가 멈추지 않게(이 경우 정규식·매핑표만 적용)
        return []
    for d in found:
        if d.confidence < MIN_CONF.get(d.label, 1.0):
            continue
        if d.label == "PERSON" and d.end - d.start <= 2 and d.confidence < MIN_CONF_SHORT_NAME:
            continue
        out.append(Hit(LABEL_MAP[d.label], d.start, d.end, text[d.start:d.end]))
    return sorted(out, key=lambda h: h.start)


def merge(primary: list[Hit], extra: list[Hit]) -> list[Hit]:
    """primary(정규식)를 우선하고 겹치지 않는 extra만 더한다."""
    out = list(primary)
    taken = [(h.start, h.end) for h in out]
    for h in extra:
        if all(h.end <= s or h.start >= e for s, e in taken):
            out.append(h)
            taken.append((h.start, h.end))
    return sorted(out, key=lambda h: h.start)


def external_detector():
    """(text) -> [(start, end)] 이름 탐지 함수(벤치마크용). 없으면 None."""
    if not available():
        return None
    return lambda text: [(h.start, h.end) for h in detect_ko_pii(text) if h.type == "이름"]
