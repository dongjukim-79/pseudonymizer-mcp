"""매핑표(vault). SQLite에 토큰 ↔ 암호화된 실값을 둔다.

- value_hmac: HMAC(키, 종류+정규화값) — 같은 값 재사용 검색용
- value_enc: Fernet 암호화한 실값(처음 본 표기 그대로)
- 키 지문을 meta에 기록해, 다른 키로 열면 거부한다(키를 잘못 만들면 복원이 깨지므로).
"""

from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from .keys import KeyError_, Keys
from .tokenizer import OPEN, TOKEN_RE, make_token, normalize

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tokens(
    token TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    value_enc BLOB NOT NULL,
    value_hmac TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
"""
# source: rule(열 규칙·정규식) | user(사람이 추가) | auto(ko-pii·파일명 추정처럼 확실하지 않은 자동 탐지)
# auto 값은 그 자리에서만 토큰으로 바꾸고, 다른 곳의 같은 낱말까지 바꾸는 전역 치환·출력 가드에는 쓰지 않는다.
SOURCES = ("auto", "rule", "user")


class Vault:
    def __init__(self, path: Path, keys: Keys):
        self.path = Path(path)
        self.keys = keys
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists()
        # 설정 창(웹 서버)은 요청을 다른 스레드에서 처리할 수 있어 잠금으로 직렬화한다
        self.db = sqlite3.connect(self.path, check_same_thread=False, timeout=10)
        self._lock = threading.RLock()
        if new:
            os.chmod(self.path, 0o600)
        self.db.executescript(_SCHEMA)
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(tokens)")}
        if "source" not in cols:  # 이전 매핑표 호환
            self.db.execute("ALTER TABLE tokens ADD COLUMN source TEXT NOT NULL DEFAULT 'rule'")
            self.db.commit()
        fp = keys.fingerprint()
        row = self.db.execute("SELECT v FROM meta WHERE k='key_fp'").fetchone()
        if row is None:
            self.db.execute("INSERT INTO meta VALUES('key_fp', ?)", (fp,))
            self.db.commit()
        elif row[0] != fp:
            raise KeyError_("매핑표가 다른 키로 만들어졌습니다. 키를 복구(`pseudo restore-keys`)하세요.")
        self._cache: dict[str, tuple[str, str]] | None = None  # token -> (type, value)
        self._cache_n = -1

    def close(self) -> None:
        self.db.close()

    # ── 토큰화 ──
    def tokenize(self, type_: str, value: str, source: str = "rule") -> str:
        with self._lock:
            norm = normalize(type_, value)
            vh = self.keys.hmac_hex(f"{type_}\x1f{norm}")
            row = self.db.execute("SELECT token, source FROM tokens WHERE value_hmac=?", (vh,)).fetchone()
            if row:
                if row[1] == "auto" and source != "auto":  # 확인된 값으로 올린다
                    self.db.execute("UPDATE tokens SET source=? WHERE token=?", (source, row[0]))
                    self.db.commit()
                    self._cache = None
                return row[0]
            for n in (6, 8):
                tok = make_token(type_, vh[:n])
                if self.db.execute("SELECT 1 FROM tokens WHERE token=?", (tok,)).fetchone() is None:
                    break
            else:  # pragma: no cover - 8자리까지 충돌할 확률은 무시할 만하다
                raise RuntimeError("토큰 충돌")
            enc = self.keys.fernet.encrypt(str(value).strip().encode("utf-8"))
            self.db.execute(
                "INSERT INTO tokens(token, type, value_enc, value_hmac, created_at, source) VALUES(?,?,?,?,?,?)",
                (tok, type_, enc, vh, datetime.now(timezone.utc).isoformat(timespec="seconds"), source),
            )
            self.db.commit()
            if self._cache is not None:
                self._cache[tok] = (type_, str(value).strip(), source)
                self._cache_n += 1
            return tok

    # ── 조회 ──
    def find_token(self, type_: str, value: str) -> str | None:
        with self._lock:
            vh = self.keys.hmac_hex(f"{type_}\x1f{normalize(type_, value)}")
            row = self.db.execute("SELECT token FROM tokens WHERE value_hmac=?", (vh,)).fetchone()
            return row[0] if row else None

    def _all(self) -> dict[str, tuple[str, str, str]]:
        with self._lock:
            # 다른 프로세스(설정 창)가 이름을 추가했을 수 있으니 건수가 바뀌면 다시 읽는다
            n = self.db.execute("SELECT COUNT(*) FROM tokens").fetchone()[0]
            if self._cache is None or n != self._cache_n:
                self._cache_n = n
                f = self.keys.fernet
                self._cache = {
                    tok: (t, f.decrypt(enc).decode("utf-8"), src)
                    for tok, t, enc, src in self.db.execute("SELECT token, type, value_enc, source FROM tokens")
                }
            return self._cache

    def lookup(self, token: str) -> tuple[str, str] | None:
        """토큰 → (종류, 실값). 로컬(CLI·복원기) 전용."""
        hit = self._all().get(token)
        return (hit[0], hit[1]) if hit else None

    def values(self, include_auto: bool = False) -> list[tuple[str, str]]:
        """(종류, 실값). 출력 가드용 — 기본은 확인된 값(rule·user)만."""
        return [(t, v) for t, v, src in self._all().values() if include_auto or src != "auto"]

    def known_terms(self) -> list[tuple[str, str]]:
        """(실값, 종류) — 자유 텍스트 어디서든 바꿀 이름·사용자 지정 용어(확인된 것만). 긴 것부터."""
        return sorted({(v, t) for t, v in self.values() if t in ("이름", "기타") and len(v) >= 2},
                      key=lambda x: len(x[0]), reverse=True)

    def count(self) -> int:
        with self._lock:
            return self.db.execute("SELECT COUNT(*) FROM tokens").fetchone()[0]


def is_token_text(s: str) -> bool:
    return s.startswith(OPEN) and bool(TOKEN_RE.fullmatch(s))
