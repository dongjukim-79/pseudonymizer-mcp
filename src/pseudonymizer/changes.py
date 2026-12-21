"""변경 대기열. 원본을 바꾸는 모든 일은 여기 쌓였다가 사람이 승인할 때만 반영된다.

workspace/outputs/<change_id>/change.json 에 기록한다(로컬 전용, 실제 경로 포함).
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

KINDS = ("edit_cells", "create_file", "move", "tag")
CHANGE_ID = re.compile(r"^c_\d{8}T\d{6}_[0-9a-f]{6}$")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return f"c_{datetime.now(timezone.utc):%Y%m%dT%H%M%S}_{secrets.token_hex(3)}"


class Queue:
    def __init__(self, outputs: Path):
        self.outputs = Path(outputs)

    def dir(self, cid: str) -> Path:
        if not CHANGE_ID.match(cid):
            raise ValueError("변경 ID 형식이 잘못됐습니다")
        return self.outputs / cid

    def create(self, kind: str, data: dict, cid: str | None = None) -> tuple[str, Path]:
        assert kind in KINDS
        cid = cid or new_id()
        d = self.dir(cid)
        d.mkdir(parents=True, exist_ok=True)
        m = {"change_id": cid, "kind": kind, "status": "pending", "created_at": now(), **data}
        self.save(cid, m)
        return cid, d

    def load(self, cid: str) -> dict:
        p = self.dir(cid) / "change.json"
        if not p.exists():
            raise FileNotFoundError("변경 ID를 찾을 수 없습니다")
        m = json.loads(p.read_text(encoding="utf-8"))
        m.setdefault("kind", "edit_cells")  # 1단계 기록 호환
        return m

    def save(self, cid: str, m: dict) -> None:
        (self.dir(cid) / "change.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")

    def all(self) -> list[dict]:
        out = []
        if not self.outputs.exists():
            return out
        for d in sorted(self.outputs.iterdir(), reverse=True):
            if CHANGE_ID.match(d.name) and (d / "change.json").exists():
                out.append(self.load(d.name))
        return out
