"""셀·문자열 단위 가명화. 정책(열 규칙)에 따라 값을 바꾼다."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from .derive import derive
from . import namedetect
from .detectors import detect, guess_name_segments
from .policy import ColumnPlan, Policy
from .vault import Vault


@dataclass
class Stats:
    tokenized: int = 0
    dropped: int = 0


class Engine:
    def __init__(self, policy: Policy, vault: Vault):
        self.policy = policy
        self.vault = vault

    # ── 자유 텍스트 ──
    def scan_text(self, text: str, stats: Stats | None = None, guess_names: bool = False) -> str:
        """정규식 탐지 + 매핑표에 있는 이름 치환. guess_names=True면 파일명용 이름 추정도 한다."""
        hits = detect(text)
        auto = set()
        if self.policy.free_text_names:
            extra = namedetect.detect_ko_pii(text)
            auto = {(h.start, h.end) for h in extra}
            hits = namedetect.merge(hits, extra)
        out, pos, n = [], 0, 0
        for h in hits:
            out.append(text[pos : h.start])
            out.append(self.vault.tokenize(h.type, h.value, "auto" if (h.start, h.end) in auto else "rule"))
            pos = h.end
            n += 1
        text = "".join(out) + text[pos:]
        if guess_names:
            segs = guess_name_segments(text)
            for s, e, seg in reversed(segs):
                text = text[:s] + self.vault.tokenize("이름", seg, "auto") + text[e:]
                n += 1
        for term, type_ in self.vault.known_terms():
            if term in text:
                n += text.count(term)
                text = text.replace(term, self.vault.find_token(type_, term) or self.vault.tokenize(type_, term))
        if stats is not None:
            stats.tokenized += n
        return text

    def label(self, text: str) -> str:
        """파일명·시트명 가명화(이름 추정 포함)."""
        return self.scan_text(text, guess_names=True)

    # ── 셀 ──
    @staticmethod
    def _as_str(value: object, type_: str | None = None) -> str:
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        s = str(value).strip()
        if type_ == "주민" and isinstance(value, int) and len(s) < 13:
            s = s.zfill(13)  # 숫자로 저장돼 앞자리 0이 사라진 경우
        return s

    def first_pass(self, plan: ColumnPlan, value: object) -> None:
        """토큰화 열을 먼저 매핑표에 등록(같은 시트의 비고란 이름 치환용)."""
        if plan.action == "tokenize" and value not in (None, ""):
            self.vault.tokenize(plan.type, self._as_str(value, plan.type))

    def cell(self, plan: ColumnPlan, value: object, stats: Stats) -> dict[str, object]:
        """한 셀을 가명화. 반환: {"": 값, "만나이": .., ...} (""는 셀 자체 값)."""
        if value is None or value == "":
            return {}
        act = plan.action
        if act == "drop":
            stats.dropped += 1
            return {}
        if act == "tokenize":
            s = self._as_str(value, plan.type)
            out: dict[str, object] = {"": self.vault.tokenize(plan.type, s)}
            stats.tokenized += 1
            if plan.derive:
                out.update(derive(s, list(plan.derive), self.policy.reference_date))
            return out
        if act == "generalize":
            return {"": self._generalize(value, plan.to or "year")}
        # scan_text, keep, 규칙 없는 열: 1등급 패턴은 무조건 토큰화(안전 우선)
        if isinstance(value, (datetime, date)):
            return {"": value.isoformat()}
        if isinstance(value, bool):
            return {"": value}
        if isinstance(value, (int, float)):
            s = self._as_str(value)
            t = self.scan_text(s, stats)
            return {"": value if t == s else t}
        return {"": self.scan_text(str(value), stats)}

    @staticmethod
    def _generalize(value: object, to: str) -> object:
        if isinstance(value, (datetime, date)):
            y, m = value.year, value.month
        else:
            mt = re.search(r"((?:19|20)\d{2})\D?(\d{1,2})?", str(value))
            if not mt:
                return "(범주화 불가)"
            y, m = int(mt.group(1)), int(mt.group(2)) if mt.group(2) else None
        if to == "month" and m:
            return f"{y}년 {m}월"
        if to == "decade":
            return f"{y // 10 * 10}년대"
        return f"{y}년"
