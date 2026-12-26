"""탐지 성능 벤치마크(합성 데이터 전용).

정답 구간을 아는 합성 문장을 만들어 종류별 정밀도·재현율·F1을 잰다.
- 번호류(주민·전화·이메일·카드·계좌): 정규식 탐지기
- 이름(매핑표에 있음): 매핑표 치환
- 이름(처음 봄): 검토 화면의 '이름일 수도 있음' 추정, 그리고 (설치돼 있으면) ko-pii 등 외부 탐지기
음성 문장(날짜·금액·학번·강의실·과목코드 등)으로 오탐도 센다.

실제 개인정보는 쓰지 않는다. 주민번호는 체크섬이 틀리게 만든다.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from .detectors import SURNAMES, detect

SURN = "김이박최정강조윤장임한오서신권황안송류홍"
SYL = "민서준지현우예진수연도윤하은재영성호경태아린채율시훈혜선미정"
W = [2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5]


def _name(rng):
    return rng.choice(SURN) + rng.choice(SYL) + rng.choice(SYL)


def _rrn(rng, hyphen=True):
    b = date(1960, 1, 1) + timedelta(days=rng.randint(0, 365 * 45))
    g = rng.choice("12") if b.year < 2000 else rng.choice("34")
    body = f"{b:%y%m%d}{g}" + "".join(str(rng.randint(0, 9)) for _ in range(5))
    good = (11 - sum(int(body[i]) * W[i] for i in range(12)) % 11) % 10
    s = body + str((good + rng.randint(1, 9)) % 10)
    return f"{s[:6]}-{s[6:]}" if hyphen else s


def _luhn_card(rng):
    d = [4] + [rng.randint(0, 9) for _ in range(14)]
    tot = 0
    for i, x in enumerate(reversed(d)):
        x = x * 2 if i % 2 == 0 else x
        tot += x - 9 if x > 9 else x
    d.append((10 - tot % 10) % 10)
    s = "".join(map(str, d))
    return "-".join(s[i:i + 4] for i in range(0, 16, 4))


def _brn(rng) -> str:
    """검증 숫자가 맞는 사업자등록번호(세무서 코드 자리는 실제로 없는 000)."""
    d = [0, 0, 0] + [rng.randint(0, 9) for _ in range(6)]
    t = sum(a * b for a, b in zip(d, (1, 3, 7, 1, 3, 7, 1, 3, 5))) + (d[8] * 5) // 10
    x = "".join(map(str, d)) + str((10 - t % 10) % 10)
    return f"{x[:3]}-{x[3:5]}-{x[5:]}"


GEN = {
    "주민": lambda r: _rrn(r, r.random() < 0.7),
    "전화": lambda r: r.choice([f"010-{r.randint(1000, 9999)}-{r.randint(1000, 9999)}",
                              f"010{r.randint(1000, 9999)}{r.randint(1000, 9999)}",
                              f"052-{r.randint(200, 299)}-{r.randint(1000, 9999)}",
                              f"02-{r.randint(100, 9999)}-{r.randint(1000, 9999)}"]),
    "이메일": lambda r: f"user{r.randint(1, 999)}@example.ac.kr",
    "카드": _luhn_card,
    "계좌": lambda r: f"{r.randint(100, 999)}-{r.randint(10, 99)}-{r.randint(100000, 999999)}",
    # 2026-11-29 추가(1등급 빈틈): 여권·운전면허·비밀번호
    "여권": lambda r: r.choice("MSR") + (f"{r.randint(0, 99999999):08d}" if r.random() < 0.6
                                       else f"{r.randint(0, 999):03d}{r.choice('ABCDEFG')}{r.randint(0, 9999):04d}"),
    "면허": lambda r: (f"{r.randint(11, 28)}-" if r.random() < 0.7 else r.choice(["서울 ", "부산 ", "울산 ", "경기 "]))
                      + f"{r.randint(0, 99):02d}-{r.randint(0, 999999):06d}-{r.randint(0, 99):02d}",
    "사업자": _brn,  # 2026-12-27 추가
    "비밀": lambda r: r.choice(["Pw", "ulsan", "Ab", "qwer"]) + f"{r.randint(100, 9999)}" + r.choice(["!", "#", "", "x"]),
}
# 어려운 변형: 실제 문서에서 흔히 보는 표기 흔들림. 일부는 일부러 못 잡는 것을 드러내려고 넣었다.
HARD = {
    "주민": [lambda r: _rrn(r).replace("-", " - "), lambda r: _rrn(r)[:7] + str(r.choice("5678")) + _rrn(r)[8:]],
    "전화": [lambda r: f"010.{r.randint(1000, 9999)}.{r.randint(1000, 9999)}",
             lambda r: f"(052){r.randint(200, 299)}-{r.randint(1000, 9999)}",
             lambda r: f"010 {r.randint(1000, 9999)} {r.randint(1000, 9999)}",
             lambda r: f"+82-10-{r.randint(1000, 9999)}-{r.randint(1000, 9999)}"],
    "이메일": [lambda r: f"User.Name{r.randint(1, 99)}@Example.CO.KR"],
    "카드": [lambda r: _luhn_card(r).replace("-", " "), lambda r: _luhn_card(r).replace("-", "")],
    "계좌": [lambda r: f"{r.randint(100, 999)}{r.randint(10, 99)}{r.randint(100000, 999999)}",
             lambda r: f"{r.randint(1000, 9999)}-{r.randint(100, 999)}-{r.randint(100, 999)}-{r.randint(10, 99)}"],
}
TEMPLATES = {
    "주민": ["주민등록번호 {x} 확인", "정정 전 번호 {x}로 신고됨", "({x})"],
    "전화": ["연락처 {x}로 변경", "{x} 으로 연락 바람", "담당 내선 {x}"],
    "이메일": ["메일 {x} 회신", "<{x}>"],
    "카드": ["법인카드 {x} 사용", "카드번호:{x}"],
    "계좌": ["급여 계좌 {x}(국민)", "환급 {x} 입금"],
    "여권": ["여권번호 {x} 만료 2030", "출장자 여권 {x} 사본"],
    "면허": ["운전면허 {x} 확인", "면허번호: {x}"],
    "사업자": ["거래처 사업자등록번호 {x}", "공급자 {x} (주)가나"],
    "비밀": ["임시 비밀번호: {x}", "PW={x} 로 접속", "인증번호 : {x}"],
}
NAME_TEMPLATES = ["{x} 선생 병가", "참석자 {x}, 이사", "{x}이 보고함", "{x} 과장 확인", "담당: {x}"]
NEGATIVES = [
    "2026-11-27 회의", "보수월액 3,412,350원", "학번 20231234", "공학관 7-301호", "과목 MEC4012-01",
    "2015년 3월 입사", "예산 1,200,000,000원", "문서번호 기획-2026-0412", "팩스 결재 완료", "버전 1.12.3",
    "우편번호 44610", "2026.11.27.", "회계연도 2027", "강의 3학점 45시간",
    "계좌 이체 수수료 500원", "참석 인원 12명", "11월 27일(금) 14:00", "ISBN 978-89-123-4567-0", "부서 코드 A-102",
    "비밀번호 변경 안내", "비밀번호는 아예 입력하지 마세요", "M2 맥북 프로", "여권 사진 규격 3.5x4.5", "S10 강의실",
]


@dataclass
class Score:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 1.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


@dataclass
class Result:
    scores: dict[str, Score] = field(default_factory=dict)
    negatives_fp: int = 0
    negatives_total: int = 0
    notes: list[str] = field(default_factory=list)


def _suspects(text: str) -> list[tuple[int, int]]:
    """검토 화면의 '이름일 수도 있음' 규칙과 같다."""
    return [(m.start(), m.end()) for m in re.finditer(r"(?<![가-힣])[가-힣]{2,4}(?![가-힣])", text) if m.group(0)[0] in SURNAMES]


def _overlap(a, b) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def _measure(res: Result, key: str, t: str, x: str, text: str) -> None:
    sc = res.scores.setdefault(key, Score())
    s = text.index(x)
    gold = (s, s + len(x))
    hits = detect(text)
    same = [h for h in hits if _overlap((h.start, h.end), gold)]
    sc.tp += bool(same)
    sc.fn += not same
    sc.fp += sum(1 for h in hits if not _overlap((h.start, h.end), gold))
    if not same and len(res.notes) < 40:
        res.notes.append(f"놓침({key}): {x!r}")


def run(n: int = 300, seed: int = 11, name_detector=None) -> Result:
    """name_detector: (text) -> [(start, end)] 를 주면 '처음 보는 이름' 행을 하나 더 잰다(예: ko-pii)."""
    rng = random.Random(seed)
    res = Result()
    for t in GEN:
        for _ in range(n):
            x = GEN[t](rng)
            _measure(res, t, t, x, rng.choice(TEMPLATES[t]).format(x=x))
    # 어려운 변형은 종류가 달라도(예: 카드가 계좌로) 가려지기만 하면 맞힌 것으로 센다(안전 기준)
    for t, gens in HARD.items():
        for g in gens:
            for _ in range(max(20, n // 10)):
                x = g(rng)
                _measure(res, f"{t}(변형)", t, x, rng.choice(TEMPLATES[t]).format(x=x))
    # 음성 문장: 어떤 탐지든 걸리면 오탐
    for text in NEGATIVES:
        res.negatives_total += 1
        if detect(text):
            res.negatives_fp += 1
            res.notes.append(f"음성 오탐: {text!r} → {[h.type for h in detect(text)]}")
    # 처음 보는 이름
    sus = res.scores.setdefault("이름(의심 표시)", Score())
    ext = res.scores.setdefault("이름(외부 탐지기)", Score()) if name_detector else None
    for _ in range(n):
        x = _name(rng)
        text = rng.choice(NAME_TEMPLATES).format(x=x)
        s = text.index(x)
        gold = (s, s + len(x))
        for sc, spans in ((sus, _suspects(text)), (ext, name_detector(text) if ext is not None else None)):
            if sc is None:
                continue
            hit = [sp for sp in spans if _overlap(sp, gold)]
            sc.tp += bool(hit)
            sc.fn += not hit
            sc.fp += sum(1 for sp in spans if not _overlap(sp, gold))
    for text in NEGATIVES:
        sus.fp += len(_suspects(text))
        if ext is not None:
            ext.fp += len(name_detector(text))
    return res


def report(res: Result) -> str:
    lines = ["| 종류 | 정밀도 | 재현율 | F1 | TP | FP | FN |", "|---|---|---|---|---|---|---|"]
    for k, s in res.scores.items():
        lines.append(f"| {k} | {s.precision:.3f} | {s.recall:.3f} | {s.f1:.3f} | {s.tp} | {s.fp} | {s.fn} |")
    lines.append(f"\n음성 문장 오탐: {res.negatives_fp}/{res.negatives_total}")
    seen = []
    for x in res.notes:
        k = re.sub(r"\d", "0", x)
        if k not in seen:
            seen.append(k)
    lines += [f"- {x}" for x in seen[:20]]
    return "\n".join(lines)
