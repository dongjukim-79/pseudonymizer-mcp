"""정규식 + 체크섬 기반 개인정보 탐지기.

탐지 순서가 중요하다: 주민 → 여권 → 면허 → 비밀 → 카드 → 전화 → 이메일 → 사업자 → 계좌. 앞에서 잡힌 구간은 뒤에서 다시 보지 않는다.
(여권·면허·비밀은 2026-11-29 추가: CLAUDE.md 절대 규칙 3의 1등급인데 탐지기가 없었다)
(사업자등록번호는 2026-12-27 추가: Presidio 비교에서 빠진 것을 확인. 개인사업자는 사람과 바로 이어진다)
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .derive import birth_date


@dataclass(frozen=True)
class Hit:
    type: str
    start: int
    end: int
    value: str


# 주민·외국인등록번호: 형식 + 생년월일 유효성. 2020.10 이후 발급분은 체크섬이 없을 수 있어 체크섬은 요구하지 않는다.
_RRN = re.compile(r"(?<![\d-])(\d{6})\s?-?\s?([1-8]\d{6})(?![\d-])")
# 여권번호: 영문 1자(M·S·R·O·D·G) + 숫자 8자리(옛 형식) 또는 숫자 3 + 영문 1 + 숫자 4(2021.12 이후 형식)
_PASSPORT = re.compile(r"(?<![A-Za-z0-9])[MSRODG](?:\d{8}|\d{3}[A-Z]\d{4})(?![A-Za-z0-9])")
# 운전면허번호: 지역번호(11~28) 또는 지역명 + 연도 2 + 일련 6 + 확인 2 (예: 11-22-333333-44, 서울 22-333333-44)
_REGIONS = "서울|부산|경기|강원|충북|충남|전북|전남|경북|경남|제주|대구|인천|광주|대전|울산|세종"
_LICENSE = re.compile(r"(?<![\d-])(?:(?:1[1-9]|2[0-8])-|(?:" + _REGIONS + r")\s?)\d{2}-\d{6}-\d{2}(?![\d-])")
# 비밀번호·인증정보: '비밀번호:' 'PW=' 처럼 구분 기호 뒤의 값만 본다(설명 문장 속 '비밀번호'는 건드리지 않는다)
_SECRET_CTX = re.compile(r"(?i)(?<![A-Za-z])(?:비밀번호|패스워드|password|passwd|pwd|pw|인증번호|인증코드|otp)\s*[:=：]\s*"
                         r"([A-Za-z0-9!@#$%^&*()_+\-.~?/]{4,})")
_CARD = re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d-])")
_MOBILE = re.compile(r"(?<![\d-])01[016789][-. ]?\d{3,4}[-. ]?\d{4}(?![\d-])")
_LANDLINE = re.compile(r"(?<![\d-])(?:02|0[3-6][1-5]|070)[-. )]?\d{3,4}[-. ]?\d{4}(?![\d-])")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# 사업자등록번호: 3-2-5 묶음 + 검증 숫자. 하이픈 없는 10자리는 앞 15자 안에 '사업자'가 있을 때만
_BRN = re.compile(r"(?<![\d-])\d{3}-\d{2}-\d{5}(?![\d-])")
_BRN_CTX = re.compile(r"사업자[^\d]{0,15}(?<!\d)(\d{10})(?!\d)")
# 계좌: 하이픈으로 묶인 숫자 덩어리, 숫자 합계 10~14자리 (오탐 허용, 안전 우선)
_ACCOUNT = re.compile(r"(?<![\d-])\d{2,6}(?:-\d{2,8}){1,4}(?![\d-])")
# 하이픈 없는 계좌: 앞 15자 안에 '계좌·입금·이체·송금·환급'이 있으면 10~14자리 숫자를 계좌로 본다
_ACCOUNT_CTX = re.compile(r"(?:계좌|입금|이체|송금|환급)[^\d]{0,15}(?<!\d)(\d{10,14})(?!\d)")


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def brn_ok(digits: str) -> bool:
    """사업자등록번호 검증 숫자(가중치 1,3,7,1,3,7,1,3,5 + 9번째 자리×5의 십의 자리)."""
    if len(digits) != 10 or not digits.isdigit():
        return False
    d = [int(c) for c in digits]
    s = sum(a * b for a, b in zip(d, (1, 3, 7, 1, 3, 7, 1, 3, 5))) + (d[8] * 5) // 10
    return (10 - s % 10) % 10 == d[9]


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def detect(text: str) -> list[Hit]:
    """문자열에서 1등급·연락처 패턴을 찾는다. 겹치지 않는 구간 목록(시작 위치 순)."""
    if not text:
        return []
    hits: list[Hit] = []
    taken: list[tuple[int, int]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= s or a >= e for s, e in taken)

    def add(type_: str, m: re.Match) -> None:
        hits.append(Hit(type_, m.start(), m.end(), m.group(0)))
        taken.append((m.start(), m.end()))

    for m in _RRN.finditer(text):
        if birth_date(m.group(1) + m.group(2)) is not None:
            add("주민", m)
    for m in _PASSPORT.finditer(text):
        if free(m.start(), m.end()):
            add("여권", m)
    for m in _LICENSE.finditer(text):
        if free(m.start(), m.end()):
            add("면허", m)
    for m in _SECRET_CTX.finditer(text):
        a, b = m.start(1), m.end(1)
        if free(a, b):
            hits.append(Hit("비밀", a, b, m.group(1)))
            taken.append((a, b))
    for m in _CARD.finditer(text):
        d = _digits(m.group(0))
        if 13 <= len(d) <= 19 and luhn_ok(d) and free(m.start(), m.end()):
            add("카드", m)
    for rx in (_MOBILE, _LANDLINE):
        for m in rx.finditer(text):
            if free(m.start(), m.end()):
                add("전화", m)
    for m in _EMAIL.finditer(text):
        if free(m.start(), m.end()):
            add("이메일", m)
    for m in _BRN.finditer(text):
        if brn_ok(_digits(m.group(0))) and free(m.start(), m.end()):
            add("사업자", m)
    for m in _BRN_CTX.finditer(text):
        a, b = m.start(1), m.end(1)
        if brn_ok(m.group(1)) and free(a, b):
            hits.append(Hit("사업자", a, b, m.group(1)))
            taken.append((a, b))
    for m in _ACCOUNT.finditer(text):
        if 10 <= len(_digits(m.group(0))) <= 14 and free(m.start(), m.end()):
            add("계좌", m)
    for m in _ACCOUNT_CTX.finditer(text):
        a, b = m.start(1), m.end(1)
        if free(a, b):
            hits.append(Hit("계좌", a, b, m.group(1)))
            taken.append((a, b))
    return sorted(hits, key=lambda h: h.start)


# 파일명·시트명용 이름 추정: 흔한 성으로 시작하는 한글 3글자 조각 (안전 우선, 오탐 허용)
SURNAMES = set(
    "김이박최정강조윤장임한오서신권황안송류전홍고문양손배백허유남심노하곽성차주우구민진나지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용예경봉사부황보"
)
_HANGUL_SEG = re.compile(r"[가-힣]+")


def guess_name_segments(text: str) -> list[tuple[int, int, str]]:
    out = []
    for m in _HANGUL_SEG.finditer(text):
        seg = m.group(0)
        if len(seg) == 3 and seg[0] in SURNAMES:
            out.append((m.start(), m.end(), seg))
    return out
