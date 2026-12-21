"""감사 로그(JSONL). 시각·주체·도구·파일 id·건수만 쓴다. 실값과 토큰-실명 쌍은 절대 쓰지 않는다."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

ALLOWED = {"ts", "actor", "tool", "file_id", "rows", "cells_tokenized", "cells_dropped", "change_id", "status", "saved", "reason"}


class Audit:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, actor: str, tool: str, **fields) -> None:
        rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "actor": actor, "tool": tool}
        for k, v in fields.items():
            if k not in ALLOWED:
                raise ValueError(f"감사 로그에 허용되지 않은 필드: {k}")
            if v is not None:
                rec[k] = v
        new = not self.path.exists()
        with open(self.path, "a", encoding="utf-8") as fp:
            fp.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if new:
            os.chmod(self.path, 0o600)

    def tail(self, n: int = 20) -> list[dict]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        return [json.loads(x) for x in lines[-n:]]
