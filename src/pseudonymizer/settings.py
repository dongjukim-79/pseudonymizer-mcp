"""설정 창이 바꾸는 상태(workspace/settings.json).

MCP 서버와 설정 창은 다른 프로세스이므로, 읽을 때마다 수정 시각을 보고 바뀌었으면 다시 읽는다.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

DEFAULTS = {
    "mcp_enabled": True,
    "allow_write": True,
    "excluded": [],
    "reviews": {},
    "llm": {"base_url": "", "model": ""},
    "onboarded": False,            # 처음 확인 화면에서 「확인 완료」를 눌렀는가(그 전까지 서버 시작 때 한 번 설정 창을 연다)
    "auto_open_approvals": True,   # 승인 대기가 생기면 승인 화면을 연다(2분에 한 번까지)
}

# 검토 후 공개가 필요한 자유 서술 형식
REVIEW_FORMATS = {".docx", ".hwpx", ".pdf", ".txt", ".md", ".png", ".jpg", ".jpeg", ".heic", ".tif", ".tiff"}


class Settings:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._mtime: float | None = None
        self._data: dict = {}
        self.reload()

    def reload(self) -> None:
        try:
            m = self.path.stat().st_mtime_ns
        except FileNotFoundError:
            self._data, self._mtime = json.loads(json.dumps(DEFAULTS)), None
            return
        if m != self._mtime:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._data = {**json.loads(json.dumps(DEFAULTS)), **data}
            self._mtime = m

    @property
    def data(self) -> dict:
        self.reload()
        return self._data

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".settings.")
        with os.fdopen(fd, "w", encoding="utf-8") as fp:
            json.dump(self._data, fp, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)
        self._mtime = self.path.stat().st_mtime_ns

    def set(self, key: str, value) -> None:
        self.reload()
        self._data[key] = value
        self.save()

    # ── 제외 ──
    def is_excluded(self, rel: str) -> bool:
        rel = rel.strip("/")
        return any(rel == e or rel.startswith(e.rstrip("/") + "/") for e in self.data["excluded"])

    def set_excluded(self, rel: str, on: bool) -> None:
        self.reload()
        ex = [e for e in self._data["excluded"] if e != rel]
        if on:
            ex.append(rel)
        self._data["excluded"] = sorted(ex)
        self.save()

    # ── 검토 ──
    @staticmethod
    def needs_review(rel: str) -> bool:
        return Path(rel).suffix.lower() in REVIEW_FORMATS

    def review_status(self, rel: str, sha256: str) -> str:
        """auto(표 형식) | pending | published | changed"""
        if not self.needs_review(rel):
            return "auto"
        r = self.data["reviews"].get(rel)
        if not r:
            return "pending"
        if r.get("sha256") != sha256:
            return "changed"
        return "published"

    def publish(self, rel: str, sha256: str) -> None:
        self.reload()
        self._data["reviews"][rel] = {"sha256": sha256, "status": "published",
                                      "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        self.save()

    def unpublish(self, rel: str) -> None:
        self.reload()
        self._data["reviews"].pop(rel, None)
        self.save()

    def rename_review(self, old: str, new: str) -> None:
        self.reload()
        if old in self._data["reviews"]:
            self._data["reviews"][new] = self._data["reviews"].pop(old)
            self.save()
