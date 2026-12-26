"""MCP 도구·CLI·설정 창이 함께 쓰는 업무 로직.

MCP로 나가는 응답은 반드시 `respond()`를 거쳐 출력 가드를 통과한다.
`*_local` 메서드와 diff·approve·lookup·review는 로컬(CLI·설정 창) 전용이며 실값을 다룬다.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path, PurePosixPath

from . import guard, namedetect, tags as ftags
from .audit import Audit
from .changes import Queue, now
from .config import Config
from .detectors import SURNAMES, detect
from .engine import Engine, Stats
from .handlers import SheetData, docs_handler, handler_for, is_document, is_tabular
from .handlers.base import col_letter, parse_cell
from .josa import pick
from .keys import Keys, load_keys
from .policy import ColumnPlan, Policy
from .restore import RestoreError, restore_value
from .settings import Settings
from .tokenizer import CLOSE, OPEN, TYPES
from .vault import Vault

MAX_ROWS = 500
MAX_PARAS = 300
CREATE_FORMATS = ("md", "txt", "docx", "csv", "xlsx")
READABLE = ("auto", "published")
_BAD_NAME = re.compile(r'[/\\:\x00-\x1f]|^\.|^\s*$')


class ToolError(RuntimeError):
    """AI에게 보여도 되는 오류(실값·실제 경로를 담지 않는다).

    logged=True면 서비스가 이미 감사 로그에 거부를 남겼다(MCP 계층이 또 남기지 않는다).
    """

    def __init__(self, msg: str, *, logged: bool = False):
        super().__init__(msg)
        self.logged = logged


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


_NO_DIGITS = str.maketrans("0123456789", "ghjkmnpqrs")  # 16진수 a~f와 겹치지 않는 글자


class Service:
    def __init__(self, config: Config, keys: Keys | None = None, actor: str = "mcp"):
        self.config = config
        config.ensure_dirs()
        # 처음 실행(매핑표 없음)이면 키를 만든다(.mcpb 사용자는 `pseudo init`을 돌릴 수 없다).
        # 매핑표가 이미 있는데 키만 없으면 새로 만들지 않는다 — 새 키로는 기존 매핑표를 열 수 없다.
        self.keys = keys or load_keys(create=not config.vault_path.exists())
        self._policy_mtime = None
        self.policy = Policy.load(config.policy_path)
        self._policy_mtime = config.policy_path.stat().st_mtime_ns
        self.vault = Vault(config.vault_path, self.keys)
        self.engine = Engine(self.policy, self.vault)
        self.audit = Audit(config.audit_path)
        self.settings = Settings(config.settings_path)
        self.queue = Queue(config.outputs)
        self.actor = actor
        self._search_cache: dict = {}

    def close(self) -> None:
        self.vault.close()

    def reload_policy(self) -> None:
        """설정 창에서 policy.yaml을 고쳤을 수 있으니 바뀌었으면 다시 읽는다."""
        m = self.config.policy_path.stat().st_mtime_ns
        if m != self._policy_mtime:
            self.policy = Policy.load(self.config.policy_path)
            self.engine.policy = self.policy
            self._policy_mtime = m

    # ── 공통 ──
    def respond(self, tool: str, payload: dict, audit: bool = True, **audit_fields) -> str:
        """응답을 JSON으로 만들고 출력 가드를 통과시킨다. 걸리면 GuardError."""
        text = json.dumps(payload, ensure_ascii=False, default=str)
        try:
            guard.check(text, self.vault)
        except guard.GuardError as e:
            self.audit.log(self.actor, tool, status="guard_blocked", reason=",".join(e.reasons),
                           file_id=audit_fields.get("file_id"))
            raise
        if audit:
            self.audit.log(self.actor, tool, status="ok", **audit_fields)
        return text

    def _gate(self, write: bool = False) -> None:
        """MCP 호출 전 확인: 설정 창에서 꺼 두었으면 거부."""
        self.reload_policy()
        if self.actor != "mcp":
            return
        s = self.settings.data
        if not s.get("mcp_enabled", True):
            raise ToolError("사용자가 설정 창에서 가명화 MCP를 꺼 두었습니다.")
        if write and not s.get("allow_write", True):
            raise ToolError("사용자가 설정 창에서 AI 쓰기(수정·생성·이동·태그)를 꺼 두었습니다.")

    def file_id(self, rel: str) -> str:
        """숫자 없는 파일 ID. 16진수 그대로 쓰면 가끔 `0212345678`처럼 숫자만 나와 출력 가드가 전화번호로 막았다
        (2026-12-21, 테스트 수십 번에 한 번 실패). 숫자를 글자로 바꿔 어떤 번호 패턴과도 겹치지 않게 한다."""
        return "f_" + self.keys.hmac_hex(f"file\x1f{rel}")[:10].translate(_NO_DIGITS)

    def _hidden(self, rel: str) -> bool:
        return self.policy.is_blocked_path(rel) or self.settings.is_excluded(rel)

    def all_files(self) -> list[tuple[str, Path]]:
        """원본 폴더의 지원 형식 파일 전부(제외 포함). 로컬 화면용."""
        root = self.config.root
        out = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for fn in sorted(filenames):
                p = Path(dirpath) / fn
                if fn.startswith((".", "~$")) or not (is_tabular(p) or is_document(p)):
                    continue
                out.append((p.relative_to(root).as_posix(), p))
        return out

    def all_folders(self) -> list[str]:
        root = self.config.root
        out = []
        for dirpath, dirnames, _ in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for d in dirnames:
                out.append((Path(dirpath) / d).relative_to(root).as_posix())
        return out

    def _files(self) -> list[tuple[str, Path]]:
        return [(rel, p) for rel, p in self.all_files() if not self._hidden(rel)]

    def status(self, rel: str, p: Path) -> str:
        if self._hidden(rel):
            return "excluded"
        if not self.settings.needs_review(rel):
            return "auto"
        return self.settings.review_status(rel, _sha256(p))

    def resolve(self, file_id: str, readable: bool = True) -> tuple[str, Path]:
        for rel, p in self._files():
            if self.file_id(rel) == file_id:
                if readable and self.status(rel, p) not in READABLE:
                    raise ToolError("검토 대기 중인 문서입니다. 사용자가 로컬 설정 창(open_settings_window로 열기)의 「파일」에서 검토·공개해야 읽을 수 있습니다.")
                return rel, p
        raise ToolError("파일 id를 찾을 수 없습니다. list_files로 다시 확인하세요.")

    def pseudo_path(self, rel: str) -> str:
        if rel in ("", "."):
            return ""
        parts = rel.split("/")
        stem, dot, ext = parts[-1].rpartition(".")
        last = (self.engine.label(stem) + dot + ext) if dot else self.engine.label(parts[-1])
        return "/".join([self.engine.label(p) for p in parts[:-1]] + [last])

    def _resolve_folder(self, pseudo_folder: str | None) -> str:
        f = (pseudo_folder or "").strip().strip("/")
        if f == "":
            return ""
        for rel in self.all_folders():
            if not self._hidden(rel) and self.pseudo_path(rel) == f:
                return rel
        raise ToolError("폴더를 찾을 수 없습니다. list_files의 folders 목록에 있는 이름을 쓰세요.")

    # ── list_files ──
    def list_files(self) -> str:
        self._gate()
        items = []
        for rel, p in self._files():
            st = self.status(rel, p)
            item = {"file_id": self.file_id(rel), "name": self.pseudo_path(rel),
                    "format": p.suffix.lower().lstrip("."), "status": st}
            if st in READABLE:
                try:
                    if is_tabular(p):
                        sums = handler_for(p).sheet_summaries(p)
                        item.update(sheets=len(sums), rows=sum(n for _, n in sums))
                    else:
                        item["paragraphs"] = docs_handler.summary(p)
                except Exception:
                    item["error"] = "읽을 수 없는 파일"
                t = ftags.read_tags(p)
                if t:
                    item["tags"] = [self.engine.label(x) for x in t]
            else:
                item["note"] = "검토 대기(사용자가 설정 창에서 공개해야 읽을 수 있음)"
            items.append(item)
        folders = [self.pseudo_path(f) for f in self.all_folders() if not self._hidden(f)]
        return self.respond("list_files", {"files": items, "count": len(items), "folders": folders,
                                           "status_legend": {"auto": "표 형식, 열 규칙으로 자동 가명화",
                                                             "published": "사용자가 검토·공개한 문서",
                                                             "pending": "검토 대기", "changed": "공개 후 내용이 바뀌어 재검토 대기"}})

    # ── 표 가명화 ──
    @staticmethod
    def _header_row(sheet: SheetData) -> int:
        for i, row in enumerate(sheet.rows[:10], start=1):
            if sum(1 for v in row if isinstance(v, str) and v.strip()) >= 2:
                return i
        return 1

    def _plans(self, sheet: SheetData, header_row: int) -> dict[int, ColumnPlan]:
        return {c: self.policy.plan_for(sheet.get(header_row, c)) for c in range(1, sheet.max_col + 1)}

    def _pick_sheet(self, sheets: list[SheetData], sheet: str | int | None) -> int:
        if sheet is None or sheet == "":
            return 0
        if isinstance(sheet, int) or (isinstance(sheet, str) and sheet.isdigit()):
            i = int(sheet)
            if 0 <= i < len(sheets):
                return i
            raise ToolError("시트 번호가 범위를 벗어났습니다(0부터 시작)")
        for i, s in enumerate(sheets):
            if self.engine.label(s.name) == sheet:
                return i
        raise ToolError("시트를 찾을 수 없습니다. read_file 응답의 sheets 목록에 있는 이름이나 번호를 쓰세요.")

    def _load_table(self, p: Path) -> list[SheetData]:
        try:
            return handler_for(p).read(p)
        except Exception as e:
            raise ToolError("파일을 열 수 없습니다(형식 오류 또는 암호 걸린 파일)") from e

    def _pseudo_sheet(self, sh: SheetData, start: int | None, end: int | None, stats: Stats,
                      limit: int | None = MAX_ROWS) -> dict:
        hr = self._header_row(sh)
        plans = self._plans(sh, hr)
        # 1차: 토큰화 열을 전부 매핑표에 등록 → 비고란 등에서 같은 이름을 치환할 수 있게
        for r in range(hr + 1, sh.max_row + 1):
            for c, plan in plans.items():
                self.engine.first_pass(plan, sh.get(r, c))
        columns, blocked, derived = [], [], {}
        for c, plan in plans.items():
            header = sh.get(hr, c)
            hdr = self.engine.scan_text(str(header)) if header is not None else None
            col = col_letter(c)
            if plan.action == "drop":
                blocked.append({"col": col, "header": hdr, "status": "차단됨"})
                continue
            columns.append({"col": col, "header": hdr, "action": plan.action if plan.rule_matched else "auto_scan"})
            if plan.derive:
                derived[col] = list(plan.derive)
        first = hr + 1
        s = max(first, start or first)
        e = min(sh.max_row, end or sh.max_row)
        if limit:
            e = min(e, s + limit - 1)
        rows = []
        for r in range(s, e + 1):
            rec: dict[str, object] = {"row": r}
            for c, plan in plans.items():
                out = self.engine.cell(plan, sh.get(r, c), stats)
                col = col_letter(c)
                for k, v in out.items():
                    rec[col if k == "" else f"{col}:{k}"] = v
            if len(rec) > 1:
                rows.append(rec)
        comments = []
        for (r, c), text in sorted(sh.extra.get("comments", {}).items()):
            if plans.get(c, ColumnPlan("scan_text")).action == "drop" or not (s <= r <= e or r == hr):
                continue  # 차단 열의 메모는 내용째 숨긴다
            comments.append({"cell": f"{col_letter(c)}{r}", "text": self.engine.scan_text(str(text), stats)})
        body = {"header_row": hr, "columns": columns, "blocked_columns": blocked, "derived_columns": derived,
                "row_range": [s, e], "last_row": sh.max_row, "rows": rows}
        if comments:
            body["comments"] = comments
        return body

    def warm_names(self) -> int:
        """모든 표 파일(제외 포함)의 토큰화 열을 매핑표에 등록한다.

        명부를 아직 한 번도 읽지 않았어도, 문서 속에 나오는 명부 속 이름이 가려지게 하기 위해서다.
        파일 내용이 그대로면 다시 하지 않는다.
        """
        sig = tuple((rel, p.stat().st_mtime_ns, p.stat().st_size) for rel, p in self.all_files() if is_tabular(p))
        if getattr(self, "_warm_sig", None) == sig:
            return 0
        before = self.vault.count()
        for rel, p in self.all_files():
            if not is_tabular(p):
                continue
            try:
                sheets = handler_for(p).read(p)
            except Exception:
                continue
            for sh in sheets:
                hr = self._header_row(sh)
                plans = self._plans(sh, hr)
                for r in range(hr + 1, sh.max_row + 1):
                    for c, plan in plans.items():
                        self.engine.first_pass(plan, sh.get(r, c))
        self._warm_sig = sig
        return self.vault.count() - before

    def _pseudo_doc(self, p: Path, start: int | None, end: int | None, stats: Stats,
                    limit: int | None = MAX_PARAS) -> dict:
        self.warm_names()
        try:
            doc = docs_handler.read(p)
        except Exception as e:
            raise ToolError("문서를 열 수 없습니다(형식 오류 또는 암호 걸린 파일)") from e
        n = len(doc.paragraphs)
        s = max(1, start or 1)
        e = min(n, end or n)
        if limit:
            e = min(e, s + limit - 1)
        paras = []
        for i in range(s, e + 1):
            para = doc.paragraphs[i - 1]
            if not para.text.strip():
                continue
            rec = {"n": i, "text": self.engine.scan_text(para.text, stats)}
            if para.where:
                rec["where"] = para.where
            paras.append(rec)
        return {"paragraph_range": [s, e], "last_paragraph": n, "paragraphs": paras}

    # ── read_file ──
    def read_file(self, file_id: str, sheet: str | int | None = None,
                  start_row: int | None = None, end_row: int | None = None) -> str:
        self._gate()
        rel, p = self.resolve(file_id)
        stats = Stats()
        payload: dict = {"file_id": file_id, "file": self.pseudo_path(rel)}
        if is_tabular(p):
            sheets = self._load_table(p)
            si = self._pick_sheet(sheets, sheet)
            body = self._pseudo_sheet(sheets[si], start_row, end_row, stats)
            payload.update(sheet=self.engine.label(sheets[si].name),
                           sheets=[{"index": i, "name": self.engine.label(x.name), "hidden": x.hidden}
                                   for i, x in enumerate(sheets)], **body)
            payload["note"] = ("⟦…⟧ 토큰은 실명을 가린 값입니다. 수정할 때는 토큰을 그대로 쓰세요. "
                               "'열:만나이'처럼 콜론이 붙은 키는 파생값이라 수정할 수 없습니다. 차단된 열은 읽기·수정 모두 불가합니다.")
            if body["row_range"][1] < body["last_row"]:
                payload["more"] = f"다음 행은 start_row={body['row_range'][1] + 1}로 읽으세요."
            n = len(body["rows"])
        else:
            body = self._pseudo_doc(p, start_row, end_row, stats)
            payload.update(**body)
            payload["note"] = ("문서는 문단 번호(n)별로 나옵니다. ⟦…⟧ 토큰은 실명을 가린 값입니다. "
                               "기존 문서는 직접 고칠 수 없으니, 고친 내용은 create_file로 새 문서를 만드세요.")
            if body["paragraph_range"][1] < body["last_paragraph"]:
                payload["more"] = f"다음 문단은 start_row={body['paragraph_range'][1] + 1}로 읽으세요."
            n = len(body["paragraphs"])
        return self.respond("read_file", payload, file_id=file_id, rows=n,
                            cells_tokenized=stats.tokenized, cells_dropped=stats.dropped)

    # ── search ──
    def _units(self, rel: str, p: Path) -> list[tuple[str, str]]:
        """(위치, 가명화 텍스트) 목록. 파일·매핑표·정책이 그대로면 캐시를 쓴다."""
        key = (rel, _sha256(p), self.vault.count(), self._policy_mtime)
        if key in self._search_cache:
            return self._search_cache[key]
        units: list[tuple[str, str]] = []
        stats = Stats()
        if is_tabular(p):
            for sh in self._load_table(p):
                body = self._pseudo_sheet(sh, None, None, stats, limit=None)
                sname = self.engine.label(sh.name)
                for row in body["rows"]:
                    text = " | ".join(f"{k}={v}" for k, v in row.items() if k != "row")
                    units.append((f"{sname}!{row['row']}행", text))
        else:
            body = self._pseudo_doc(p, None, None, stats, limit=None)
            for para in body["paragraphs"]:
                units.append((f"문단 {para['n']}" + (f" ({para['where']})" if "where" in para else ""), para["text"]))
        self._search_cache = {k: v for k, v in self._search_cache.items() if k[0] != rel}
        self._search_cache[key] = units
        return units

    def search(self, query: str, limit: int = 20) -> str:
        """가명화된 텍스트에서만 찾는다(원본 값 부분 일치 검색은 오라클 공격이 되므로 하지 않음)."""
        self._gate()
        q = (query or "").strip()
        if not q:
            raise ToolError("검색어가 비어 있습니다")
        q = self.engine.scan_text(q)  # 질의 속 실명·번호는 토큰으로 바꿔서 찾는다
        terms = [t.lower() for t in q.split() if t]
        limit = max(1, min(int(limit or 20), 100))
        hits, total = [], 0
        for rel, p in self._files():
            if self.status(rel, p) not in READABLE:
                continue
            try:
                units = self._units(rel, p)
            except ToolError:
                continue
            for where, text in units:
                low = text.lower()
                if all(t in low for t in terms):
                    total += 1
                    if len(hits) < limit:
                        hits.append({"file_id": self.file_id(rel), "file": self.pseudo_path(rel),
                                     "where": where, "snippet": _snippet(text, terms[0])})
        payload = {"query": q, "hits": hits, "total": total}
        if total > len(hits):
            payload["more"] = f"결과가 {total}건입니다. 검색어를 좁히거나 limit을 늘리세요(최대 100)."
        return self.respond("search", payload, rows=total)

    # ── apply_edits ──
    def apply_edits(self, file_id: str, edits: list[dict], sheet: str | int | None = None) -> str:
        self._gate(write=True)
        if not edits:
            raise ToolError("수정안이 비어 있습니다")
        rel, p = self.resolve(file_id)
        if not is_tabular(p):
            raise ToolError("apply_edits는 xlsx·csv만 됩니다. 문서는 create_file로 새 문서를 만드세요.")
        sheets = self._load_table(p)
        si = self._pick_sheet(sheets, sheet)
        sh = sheets[si]
        hr = self._header_row(sh)
        plans = self._plans(sh, hr)

        # 1) 전부 검증·복원한 뒤에야 파일을 쓴다(하나라도 틀리면 아무것도 쓰지 않음)
        resolved: list[tuple[int, int, object]] = []
        seen = set()
        for i, ed in enumerate(edits, start=1):
            if not isinstance(ed, dict) or "cell" not in ed or "value" not in ed:
                raise ToolError(f"{i}번째 수정안 형식이 잘못됐습니다({{cell, value}} 필요)")
            try:
                r, c = parse_cell(ed["cell"])
            except ValueError as e:
                raise ToolError(f"{i}번째 수정안: {e}") from None
            if (r, c) in seen:
                raise ToolError(f"{i}번째 수정안: 같은 셀을 두 번 고칠 수 없습니다")
            seen.add((r, c))
            plan = plans.get(c) or self.policy.plan_for(None)
            if plan.action == "drop":
                raise ToolError(f"{i}번째 수정안: 차단된 열은 수정할 수 없습니다")
            value = ed["value"]
            if value is not None and not isinstance(value, (str, int, float, bool)):
                raise ToolError(f"{i}번째 수정안: 값은 문자열·숫자만 됩니다")
            real = self._restore(value, "apply_edits", file_id, f"{i}번째 수정안")
            orig = sh.get(r, c)
            if isinstance(real, str) and isinstance(orig, (int, float)) and not isinstance(orig, bool):
                try:
                    real = int(real) if re.fullmatch(r"-?\d+", real.strip()) else float(real)
                except ValueError:
                    pass
            resolved.append((r, c, real))

        # 2) 사본 저장 + 대기열
        cid, cdir = self.queue.create("edit_cells", {
            "source_rel": rel, "source_sha256": _sha256(p), "output_file": p.name, "sheet_index": si,
            "cells": [f"{col_letter(c)}{r}" for r, c, _ in resolved]})
        handler_for(p).write_copy(p, cdir / p.name, si, resolved)
        return self._queued("apply_edits", cid, rel, len(resolved), file_id)

    def _restore(self, value, tool: str, file_id: str | None, label: str):
        try:
            return restore_value(value, self.vault)
        except RestoreError as e:
            self.audit.log(self.actor, tool, file_id=file_id, status="rejected", reason="restore")
            raise ToolError(f"{label}{pick(label, '이')} 거부됐습니다: {e}. 아무 파일도 저장하지 않았습니다.",
                            logged=True) from None

    def _queued(self, tool: str, cid: str, rel: str, n: int, file_id: str | None) -> str:
        payload = {"saved": n, "change_id": cid, "target": self.pseudo_path(rel), "status": "pending",
                   "note": "승인 대기열에 넣었습니다. 원본 반영은 사용자가 로컬 설정 창(open_settings_window로 열기)의 「승인 대기」에서 승인해야 합니다."}
        return self.respond(tool, payload, file_id=file_id, saved=n, change_id=cid)

    # ── create_file ──
    def _real_name(self, name: str, label: str) -> str:
        real = self._restore(str(name), "create_file", None, label)
        real = real.strip()
        if _BAD_NAME.search(real) or real in (".", "..") or len(real) > 200:
            raise ToolError(f"{label}: 쓸 수 없는 파일 이름입니다('/'·':'·앞의 '.' 금지)")
        return real

    def create_file(self, folder: str | None, name: str, format: str, content) -> str:
        self._gate(write=True)
        fmt = (format or "").lower().lstrip(".")
        if fmt not in CREATE_FORMATS:
            raise ToolError(f"형식은 {', '.join(CREATE_FORMATS)} 중 하나여야 합니다")
        folder_rel = self._resolve_folder(folder)
        real = self._real_name(name, "파일 이름")
        if not real.lower().endswith("." + fmt):
            real += "." + fmt
        rel = f"{folder_rel}/{real}" if folder_rel else real
        if self._hidden(rel):
            raise ToolError("그 위치에는 만들 수 없습니다(AI 제외 폴더)")
        if (self.config.root / rel).exists():
            raise ToolError("같은 이름의 파일이 이미 있습니다. 다른 이름을 쓰세요.")
        if fmt in ("csv", "xlsx"):
            if not isinstance(content, list) or not all(isinstance(r, list) for r in content):
                raise ToolError("csv·xlsx 내용은 행 목록이어야 합니다: [[\"머리글1\", \"머리글2\"], [값, 값], …]")
            real_content = [[self._restore(v, "create_file", None, "내용") for v in row] for row in content]
            n = len(real_content)
        else:
            if not isinstance(content, str):
                raise ToolError("md·txt·docx 내용은 문자열이어야 합니다(docx는 '# 제목' 줄을 제목으로 씀)")
            real_content = self._restore(content, "create_file", None, "내용")
            n = len(real_content.splitlines())
        cid, cdir = self.queue.create("create_file", {"target_rel": rel, "output_file": real, "format": fmt})
        docs_handler.write_new(cdir / real, fmt, real_content)
        return self._queued("create_file", cid, rel, n, None)

    # ── move_file ──
    def move_file(self, file_id: str, folder: str | None = None, new_name: str | None = None) -> str:
        self._gate(write=True)
        rel, p = self.resolve(file_id, readable=False)
        if folder is None and not new_name:
            raise ToolError("folder나 new_name 중 하나는 있어야 합니다")
        if folder is not None:
            folder_rel = self._resolve_folder(folder)
        else:
            parent = str(PurePosixPath(rel).parent)
            folder_rel = "" if parent == "." else parent
        name = self._real_name(new_name, "새 이름") if new_name else p.name
        if Path(name).suffix.lower() != p.suffix.lower():
            name += p.suffix
        target = f"{folder_rel}/{name}" if folder_rel else name
        if target == rel:
            raise ToolError("위치와 이름이 지금과 같습니다")
        if self._hidden(target):
            raise ToolError("그 위치로는 옮길 수 없습니다(AI 제외 폴더)")
        if (self.config.root / target).exists():
            raise ToolError("대상 위치에 같은 이름의 파일이 이미 있습니다")
        cid, _ = self.queue.create("move", {"source_rel": rel, "source_sha256": _sha256(p), "target_rel": target})
        return self._queued("move_file", cid, target, 1, file_id)

    # ── set_tags ──
    def set_tags(self, file_id: str, tags: list[str]) -> str:
        self._gate(write=True)
        if not ftags.available():
            raise ToolError("이 PC에서는 파일 태그를 쓸 수 없습니다(macOS Finder 태그 전용). 태그 대신 폴더 이동(move_file)을 쓰세요.")
        rel, p = self.resolve(file_id, readable=False)
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags) or len(tags) > 20:
            raise ToolError("tags는 문자열 목록(최대 20개)이어야 합니다")
        real = [self._restore(t, "set_tags", file_id, "태그").strip() for t in tags]
        if any(not t or "\n" in t or len(t) > 100 for t in real):
            raise ToolError("빈 태그·줄바꿈·100자 넘는 태그는 쓸 수 없습니다")
        cid, _ = self.queue.create("tag", {"source_rel": rel, "tags": real, "old_tags": ftags.read_tags(p)})
        return self._queued("set_tags", cid, rel, len(real), file_id)

    # ── list_changes ──
    def list_changes(self, limit: int = 20) -> str:
        self._gate()
        out = []
        for m in self.queue.all()[: max(1, min(int(limit or 20), 100))]:
            rel = m.get("target_rel") or m.get("source_rel", "")
            out.append({"change_id": m["change_id"], "kind": m["kind"], "status": m["status"],
                        "target": self.pseudo_path(rel), "created_at": m["created_at"]})
        return self.respond("list_changes", {"changes": out})

    # ══ 로컬 전용 (CLI·설정 창) ══
    def diff(self, change_id: str) -> list[tuple[str, object, object]]:
        """[(위치, 이전, 이후)] — 실값이 들어 있으므로 로컬에만 보인다."""
        m = self._manifest(change_id)
        cdir = self.queue.dir(change_id)
        k = m["kind"]
        if k == "edit_cells":
            src = self.config.root / m["source_rel"]
            out = cdir / m["output_file"]
            h = handler_for(src)
            res = []
            if m.get("sheets"):  # Excel용 사본 가져오기: 여러 시트를 한 건으로
                for sh in m["sheets"]:
                    for addr in sh["cells"]:
                        r, c = parse_cell(addr)
                        res.append((f"{sh['sheet']}!{addr}", h.read_cell(src, sh["sheet_index"], r, c),
                                    h.read_cell(out, sh["sheet_index"], r, c)))
            else:
                for addr in m["cells"]:
                    r, c = parse_cell(addr)
                    res.append((addr, h.read_cell(src, m["sheet_index"], r, c), h.read_cell(out, m["sheet_index"], r, c)))
        elif k == "create_file":
            res = [("새 파일", None, m["target_rel"])]
        elif k == "move":
            res = [("이동", m["source_rel"], m["target_rel"])]
        else:
            res = [("태그", ", ".join(m.get("old_tags", [])), ", ".join(m["tags"]))]
        self.audit.log(self.actor, "diff", change_id=change_id, status="ok")
        return res

    # ── Excel용 가명화 사본(로컬 전용: CLI·설정 창) ──
    def export_copy(self, rel: str) -> dict:
        from .excelcopy import export_copy

        return export_copy(self, rel)

    def import_copy(self, path: Path) -> dict:
        from .excelcopy import import_copy

        return import_copy(self, path)

    def list_exports(self) -> list[dict]:
        from .excelcopy import list_exports

        return list_exports(self)

    def _manifest(self, change_id: str) -> dict:
        try:
            return self.queue.load(change_id)
        except (ValueError, FileNotFoundError) as e:
            raise ToolError(str(e)) from None

    def output_path(self, change_id: str) -> Path | None:
        m = self._manifest(change_id)
        if m["kind"] in ("edit_cells", "create_file"):
            return self.queue.dir(change_id) / m["output_file"]
        return None

    def approve(self, change_id: str) -> Path | None:
        """변경을 원본에 반영한다. 반환: 백업 경로(있으면)."""
        m = self._manifest(change_id)
        if m["status"] != "pending":
            raise ToolError(f"이미 처리된 변경입니다(status={m['status']})")
        k = m["kind"]
        root = self.config.root
        backup = None
        if k in ("edit_cells", "move"):
            src = root / m["source_rel"]
            if not src.exists() or _sha256(src) != m["source_sha256"]:
                raise ToolError("변경을 만든 뒤 원본이 바뀌었습니다. 다시 작업하세요.")
        try:
            backup = self._apply(change_id, m, k, root, src if k in ("edit_cells", "move") else None)
        except PermissionError:
            # Windows는 Excel 등이 연 파일을 잠근다. 상태는 pending 그대로 두어 닫은 뒤 다시 승인할 수 있다
            raise ToolError("원본 파일이 다른 프로그램(Excel 등)에서 열려 있어 바꿀 수 없습니다. 그 파일을 닫고 다시 승인하세요.")
        m["status"] = "approved"
        m["approved_at"] = now()
        if backup:
            m["backup"] = str(backup)
        self.queue.save(change_id, m)
        return self._after_approve(change_id, m, backup)

    def _apply(self, change_id: str, m: dict, k: str, root: Path, src: Path | None) -> Path | None:
        backup = None
        if k == "edit_cells":
            bdir = self.config.backups / change_id
            bdir.mkdir(parents=True, exist_ok=True)
            backup = bdir / src.name
            shutil.copy2(src, backup)
            shutil.copyfile(self.queue.dir(change_id) / m["output_file"], src)
            if self.settings.needs_review(m["source_rel"]):
                self.settings.publish(m["source_rel"], _sha256(src))
        elif k == "create_file":
            dst = root / m["target_rel"]
            if dst.exists():
                raise ToolError("대상 위치에 이미 파일이 있습니다")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.queue.dir(change_id) / m["output_file"], dst)
            if self.settings.needs_review(m["target_rel"]):
                # 매핑표 토큰으로만 만든 문서라 이름은 모두 매핑표에 있다 → 바로 공개
                self.settings.publish(m["target_rel"], _sha256(dst))
        elif k == "move":
            dst = root / m["target_rel"]
            if dst.exists():
                raise ToolError("대상 위치에 이미 파일이 있습니다")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(src, dst)
            self.settings.rename_review(m["source_rel"], m["target_rel"])
        elif k == "tag":
            src = root / m["source_rel"]
            if not src.exists():
                raise ToolError("대상 파일이 없습니다")
            ftags.write_tags(src, m["tags"])
        return backup

    def _after_approve(self, change_id: str, m: dict, backup: Path | None) -> Path | None:
        self.audit.log(self.actor, "approve", change_id=change_id, status="ok")
        return backup

    def reject(self, change_id: str) -> None:
        m = self._manifest(change_id)
        if m["status"] != "pending":
            raise ToolError(f"이미 처리된 변경입니다(status={m['status']})")
        m["status"] = "rejected"
        m["rejected_at"] = now()
        self.queue.save(change_id, m)
        self.audit.log(self.actor, "reject", change_id=change_id, status="ok")

    def changes_local(self) -> list[dict]:
        return self.queue.all()

    def lookup(self, query: str) -> list[tuple[str, str]]:
        """실명·번호 → 토큰, 또는 토큰 → 실값. 로컬 전용."""
        q = query.strip()
        if q.startswith(OPEN):
            hit = self.vault.lookup(q)
            self.audit.log(self.actor, "lookup", status="ok" if hit else "not_found")
            return [(q, hit[1])] if hit else []
        res = []
        for t in TYPES:  # 여권·면허·사업자도 조회되게(전에는 목록이 따로 있어 빠졌다)
            tok = self.vault.find_token(t, q)
            if tok:
                res.append((tok, t))
        self.audit.log(self.actor, "lookup", status="ok" if res else "not_found")
        return res

    def files_local(self) -> list[tuple[str, str, str]]:
        """[(file_id, 실제 상대경로, 가명화 이름)] — 로컬 전용. 제외된 파일은 뺀다."""
        return [(self.file_id(rel), rel, self.pseudo_path(rel)) for rel, _ in self._files()]

    # ── 검토(로컬 설정 창) ──
    def review_preview(self, rel: str) -> list[dict]:
        """문서 검토용: 문단별 원문·탐지 구간·가명화 미리보기. 실값이 들어 있다(로컬 전용)."""
        p = self.config.root / rel
        self.warm_names()
        doc = docs_handler.read(p)
        out = []
        for i, para in enumerate(doc.paragraphs, start=1):
            if not para.text.strip():
                continue
            hits = detect(para.text)
            if self.policy.free_text_names:
                hits = namedetect.merge(hits, namedetect.detect_ko_pii(para.text))
            spans = [(h.start, h.end, h.type) for h in hits]
            for term, t in self.vault.known_terms():
                for mt in re.finditer(re.escape(term), para.text):
                    if all(mt.end() <= s or mt.start() >= e for s, e, _ in spans):
                        spans.append((mt.start(), mt.end(), t))
            # 의심: 흔한 성으로 시작하는 한글 2~4글자 낱말(아직 안 가려짐) — 사람이 보고 판단
            for mt in re.finditer(r"(?<![가-힣])[가-힣]{2,4}(?![가-힣])", para.text):
                w = mt.group(0)
                if w[0] in SURNAMES and all(mt.end() <= s or mt.start() >= e for s, e, _ in spans):
                    spans.append((mt.start(), mt.end(), "의심"))
            out.append({"n": i, "where": para.where, "text": para.text, "spans": sorted(spans),
                        "pseudo": self.engine.scan_text(para.text)})
        return out

    def add_terms(self, terms: list[str], type_: str = "이름") -> int:
        if type_ not in ("이름", "기타"):
            raise ToolError("종류는 이름·기타만 됩니다")
        n = 0
        for t in terms:
            t = t.strip()
            if len(t) >= 2:
                self.vault.tokenize(type_, t, "user")
                n += 1
        self.audit.log(self.actor, "add_terms", saved=n, status="ok")
        return n

    def publish(self, rel: str) -> None:
        p = self.config.root / rel
        self.settings.publish(rel, _sha256(p))
        self.audit.log(self.actor, "publish", file_id=self.file_id(rel), status="ok")

    def unpublish(self, rel: str) -> None:
        self.settings.unpublish(rel)
        self.audit.log(self.actor, "unpublish", file_id=self.file_id(rel), status="ok")

    def scan(self, path: Path, sheet: int = 0) -> dict:
        """처음 보는 표 파일의 열별 처리 방식·탐지 건수. 값은 보여주지 않는다."""
        h = handler_for(path)
        if h is None:
            raise ToolError("scan은 xlsx·csv만 됩니다. 문서는 설정 창의 검토 화면을 쓰세요.")
        sheets = h.read(path)
        sh = sheets[sheet]
        hr = self._header_row(sh)
        cols = []
        for c, plan in self._plans(sh, hr).items():
            vals = [sh.get(r, c) for r in range(hr + 1, sh.max_row + 1)]
            nonempty = [v for v in vals if v not in (None, "")]
            hits: dict[str, int] = {}
            for v in nonempty:
                for x in detect(str(v)):
                    hits[x.type] = hits.get(x.type, 0) + 1
            cols.append({"col": col_letter(c), "header": sh.get(hr, c), "action": plan.action,
                         "rule": plan.rule_matched, "type": plan.type, "nonempty": len(nonempty), "hits": hits})
        return {"sheets": [s.name for s in sheets], "header_row": hr, "rows": sh.max_row - hr, "columns": cols}


def _snippet(text: str, term: str, width: int = 160) -> str:
    """검색어 주변을 잘라 보여준다. 토큰(⟦…⟧) 중간에서 자르지 않는다."""
    if len(text) <= width:
        return text
    i = max(0, text.lower().find(term))
    s = max(0, i - width // 3)
    e = min(len(text), s + width)
    o = text.rfind(OPEN, 0, s)
    if o != -1 and text.find(CLOSE, o) >= s:
        s = o
    o = text.rfind(OPEN, 0, e)
    if o != -1 and text.find(CLOSE, o) >= e:
        e = text.find(CLOSE, o) + 1
    return ("…" if s else "") + text[s:e] + ("…" if e < len(text) else "")
