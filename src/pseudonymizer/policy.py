"""policy.yaml: 열 이름 → 처리 방식."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

ACTIONS = ("drop", "tokenize", "generalize", "scan_text", "keep")
# 여러 규칙이 걸리면 엄격한 쪽이 이긴다
_STRICTNESS = {"drop": 0, "tokenize": 1, "generalize": 2, "scan_text": 3, "keep": 4}


@dataclass(frozen=True)
class Rule:
    match: tuple[str, ...]
    action: str
    type: str | None = None
    derive: tuple[str, ...] = ()
    to: str | None = None


@dataclass(frozen=True)
class ColumnPlan:
    action: str  # drop|tokenize|generalize|scan_text|keep|default
    type: str | None = None
    derive: tuple[str, ...] = ()
    to: str | None = None
    rule_matched: bool = True


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", str(s)).lower()


@dataclass
class Policy:
    reference_date: date
    default_action: str
    rules: list[Rule]
    blocked_paths: list[str] = field(default_factory=list)
    free_text_names: bool = True  # 자유 서술 속 이름·주소를 ko-pii로 찾아 토큰화

    @classmethod
    def load(cls, path: Path) -> "Policy":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        rd = data.get("reference_date", date.today())
        if isinstance(rd, str):
            rd = date.fromisoformat(rd)
        rules = []
        for r in data.get("columns", []):
            act = r["action"]
            if act not in ACTIONS:
                raise ValueError(f"알 수 없는 action: {act}")
            if act == "tokenize" and not r.get("type"):
                raise ValueError(f"tokenize 규칙에는 type이 필요합니다: {r['match']}")
            rules.append(
                Rule(
                    match=tuple(_norm(m) for m in r["match"]),
                    action=act,
                    type=r.get("type"),
                    derive=tuple(r.get("derive", []) or []),
                    to=r.get("to"),
                )
            )
        return cls(
            reference_date=rd,
            default_action=data.get("default_action", "tokenize"),
            rules=rules,
            blocked_paths=[str(p).strip("/") for p in data.get("blocked_paths", []) or []],
            free_text_names=bool(data.get("free_text_names", True)),
        )

    def plan_for(self, header: object) -> ColumnPlan:
        h = _norm(header) if header is not None else ""
        hits = [r for r in self.rules if h and any(m and m in h for m in r.match)]
        if not hits:
            # 규칙에 없는 열: 셀 속 개인정보 패턴을 찾아 토큰화한다(default_action=tokenize)
            return ColumnPlan(action="scan_text" if self.default_action != "drop" else "drop", rule_matched=False)
        r = min(hits, key=lambda r: _STRICTNESS[r.action])
        return ColumnPlan(action=r.action, type=r.type, derive=r.derive, to=r.to)

    def is_blocked_path(self, rel: str) -> bool:
        rel = rel.strip("/")
        return any(rel == b or rel.startswith(b + "/") for b in self.blocked_paths)
