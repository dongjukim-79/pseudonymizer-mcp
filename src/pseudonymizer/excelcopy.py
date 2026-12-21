"""Excel용 가명화 사본 — Claude for Excel처럼 '열린 통합문서를 그대로 읽는' 도구와 함께 쓰기.

내보내기(export_copy): 원본 xlsx → 토큰 사본(서식·수식 유지)
  - 열 규칙대로 토큰화·범주화, 차단 열은 값을 비운다. 파생값(만 나이·성별)은 표 오른쪽 끝에 열을 덧붙인다.
  - 시트명·셀 메모·문서 속성도 가명화하고, 내보내지 않는 숨은 자리(머리글·바닥글·하이퍼링크·정의된 이름·
    데이터 유효성 목록·사용자 지정 속성)는 지운다. 그림·차트·피벗은 openpyxl이 옮기지 못해 빠진다(경고).
  - 쓰기 전에 사본의 모든 글자를 출력 가드로 검사한다(실값·1등급 패턴이 하나라도 있으면 사본을 만들지 않음).
  - 사본은 <작업 폴더>/excel/, 기준값(사본에 쓴 토큰 값 그대로)은 <작업 폴더>/excel/.pseudo/<id>.json.
가져오기(import_copy): 사본에서 기준값과 달라진 셀만 골라 복원 → 승인 대기열(셀 수정 1건, 여러 시트 포함)
  - 매핑표에 없는 토큰, 차단 열 수정, 내보낸 뒤 바뀐 원본은 전부 거부(아무것도 저장하지 않음).
  - 덧붙인 파생값 열과 원본 표보다 오른쪽 열의 변경은 무시하고 건수만 알린다.
  - 행·열 삽입·삭제는 셀 위치가 밀려 모두 '바뀐 셀'로 보인다 → 사본에서는 값만 고치도록 안내한다.
"""

from __future__ import annotations

import json
import re
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import openpyxl
from openpyxl.comments import Comment
from openpyxl.packaging.core import DocumentProperties
from openpyxl.worksheet.datavalidation import DataValidationList

from . import guard
from .changes import new_id, now
from .engine import Stats

if TYPE_CHECKING:
    from .service import Service

MARK = "pseudo-export:"
_ID = re.compile(r"pseudo-export:(e_[0-9A-Za-z_]+)")
_ID_IN_NAME = re.compile(r"_(e_[0-9A-Za-z_]+)\.xlsx$")


def _norm(v: object) -> object:
    """기준값 저장·비교용(JSON에 넣을 수 있는 값)."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return int(v) if isinstance(v, float) and v.is_integer() else v
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return str(v)


def _same(a: object, b: object) -> bool:
    a, b = _norm(a), _norm(b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return float(a) == float(b)
    return a == b


def _dirs(svc: "Service") -> tuple[Path, Path]:
    d = svc.config.workspace / "excel"
    m = d / ".pseudo"
    m.mkdir(parents=True, exist_ok=True)
    return d, m


def _source(svc: "Service", rel: str) -> Path:
    from .service import ToolError

    root = svc.config.root.resolve()
    p = (root / rel).resolve()
    if root not in p.parents or not p.is_file():
        raise ToolError("원본 폴더에서 파일을 찾을 수 없습니다")
    if p.suffix.lower() != ".xlsx":
        raise ToolError("Excel용 사본은 xlsx만 만듭니다")
    if svc._hidden(p.relative_to(root).as_posix()):
        raise ToolError("AI에서 제외했거나 차단 경로에 있는 파일입니다")
    return p


def _clear_hidden_spots(wb, ws) -> None:
    for hf in (ws.oddHeader, ws.oddFooter, ws.evenHeader, ws.evenFooter, ws.firstHeader, ws.firstFooter):
        for part in (hf.left, hf.center, hf.right):
            part.text = None
    for row in ws.iter_rows():
        for cell in row:
            if cell.hyperlink is not None:
                cell.hyperlink = None
    ws.data_validations = DataValidationList()
    if hasattr(ws, "defined_names"):
        ws.defined_names.clear()


def export_copy(svc: "Service", rel: str) -> dict:
    from .service import ToolError, _sha256

    p = _source(svc, rel)
    rel = p.relative_to(svc.config.root.resolve()).as_posix()
    sheets = svc._load_table(p)
    plans_all = []
    for sh in sheets:  # 1차: 모든 시트의 토큰화 열을 매핑표에 등록(비고란·다른 시트의 같은 이름 치환용)
        hr = svc._header_row(sh)
        plans = svc._plans(sh, hr)
        plans_all.append((hr, plans))
        for r in range(hr + 1, sh.max_row + 1):
            for c, plan in plans.items():
                svc.engine.first_pass(plan, sh.get(r, c))

    eid = "e_" + new_id()[2:]
    wb = openpyxl.load_workbook(p)  # 수식·서식 그대로
    stats = Stats()
    texts: list[str] = []
    meta_sheets, used_titles = [], set()
    eng = svc.engine
    for si, (ws, sh, (hr, plans)) in enumerate(zip(wb.worksheets, sheets, plans_all)):
        maxc = max(sh.max_col, ws.max_column or 0)
        baseline: dict[str, object] = {}
        for row in ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=maxc):
            for cell in row:
                v = cell.value
                if v is None:
                    continue
                plan = plans.get(cell.column) or svc.policy.plan_for(None)
                if cell.row <= hr:  # 제목·머리 행
                    nv = eng.scan_text(v, stats) if isinstance(v, str) else v
                elif plan.action == "drop":
                    nv = None
                    stats.dropped += 1
                elif isinstance(v, str) and v.startswith("="):
                    nv = eng.scan_text(v, stats)  # 수식 속 글자(이름 등)만 토큰으로
                elif isinstance(v, (datetime, date)) and plan.action not in ("tokenize", "generalize"):
                    nv = v
                else:
                    nv = eng.cell(plan, v, stats).get("")
                cell.value = nv
                if isinstance(nv, str):
                    texts.append(nv)
                if nv is not None:
                    baseline[cell.coordinate] = _norm(nv)
        # 파생값 열을 표 오른쪽 끝에 덧붙인다(원본 열 위치·수식은 그대로)
        derived = [(c, k) for c, plan in plans.items() if plan.derive for k in plan.derive]
        for j, (c, k) in enumerate(derived):
            dc = maxc + 1 + j
            hdr = sh.get(hr, c)
            ws.cell(row=hr, column=dc, value=f"{eng.scan_text(str(hdr)) if hdr is not None else ''}:{k}")
            for r in range(hr + 1, sh.max_row + 1):
                v = sh.get(r, c)
                if v not in (None, ""):
                    ws.cell(row=r, column=dc, value=eng.cell(plans[c], v, Stats()).get(k))
        # 셀 메모: 차단 열은 내용째 지우고, 나머지는 가명화. 작성자는 지운다.
        for row in ws.iter_rows():
            for cell in row:
                if cell.comment is None:
                    continue
                plan = plans.get(cell.column)
                if plan is not None and plan.action == "drop":
                    cell.comment = None
                else:
                    t = eng.scan_text(cell.comment.text or "", stats)
                    texts.append(t)
                    cell.comment = Comment(t, "가명화 MCP")
        _clear_hidden_spots(wb, ws)
        title = eng.label(ws.title)[:31] or f"Sheet{si + 1}"
        while title in used_titles:
            title = (title[:28] + f"_{si}")[:31]
        used_titles.add(title)
        ws.title = title
        texts.append(title)
        meta_sheets.append({"index": si, "name": title, "header_row": hr, "max_col": maxc, "derived": len(derived),
                            "blocked": [c for c, plan in plans.items() if plan.action == "drop"], "cells": baseline})
    for n in list(wb.defined_names):
        del wb.defined_names[n]
    wb.properties = DocumentProperties(creator="가명화 MCP", lastModifiedBy="가명화 MCP", keywords=MARK + eid,
                                       title=None, description="가명화 MCP가 만든 Excel용 사본. 원본에 반영하려면 가져오기를 하세요.")
    try:
        from openpyxl.packaging.custom import CustomPropertyList

        wb.custom_doc_props = CustomPropertyList()
    except ImportError:  # pragma: no cover
        pass

    try:
        guard.check("\n".join(texts), svc.vault)
    except guard.GuardError as e:
        svc.audit.log(svc.actor, "excel_export", status="guard_blocked", reason=",".join(e.reasons))
        raise ToolError("사본에 실값으로 보이는 글자가 남아 만들지 않았습니다(열 규칙을 확인하세요)") from None

    out_dir, meta_dir = _dirs(svc)
    stem = eng.label(p.stem)
    out = out_dir / f"{stem}_가명화_{eid}.xlsx"
    wb.save(out)
    warnings = []
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
    if any(n.startswith("xl/drawings/") for n in names):
        warnings.append("원본의 그림·차트는 사본에 옮기지 않았습니다")
    if any(n.startswith("xl/pivotTables/") for n in names):
        warnings.append("원본의 피벗 표는 사본에 옮기지 않았습니다")
    meta = {"export_id": eid, "source_rel": rel, "source_sha256": _sha256(p), "file": out.name, "created": now(),
            "sheets": meta_sheets, "imports": []}
    (meta_dir / f"{eid}.json").write_text(json.dumps(meta, ensure_ascii=False, default=str), encoding="utf-8")
    svc.audit.log(svc.actor, "excel_export", status="ok", rows=sum(len(s["cells"]) for s in meta_sheets),
                  cells_tokenized=stats.tokenized, cells_dropped=stats.dropped)
    return {"export_id": eid, "path": out, "sheets": len(meta_sheets), "warnings": warnings}


def _meta_for(svc: "Service", wb, path: Path) -> dict:
    from .service import ToolError

    m = _ID.search(wb.properties.keywords or "") or _ID_IN_NAME.search(path.name)
    if not m:
        raise ToolError("가명화 MCP가 만든 Excel용 사본이 아닙니다(내보내기 표시를 찾지 못함)")
    _, meta_dir = _dirs(svc)
    mp = meta_dir / f"{m.group(1)}.json"
    if not mp.exists():
        raise ToolError("이 사본의 기준 정보가 작업 폴더에 없습니다(다른 PC에서 만든 사본이거나 지워짐)")
    return json.loads(mp.read_text(encoding="utf-8"))


def import_copy(svc: "Service", path: Path) -> dict:
    from .service import ToolError, _sha256

    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise ToolError("사본 파일을 찾을 수 없습니다")
    try:
        wb = openpyxl.load_workbook(path)
    except Exception as e:
        raise ToolError("사본을 열 수 없습니다(xlsx로 저장했는지 확인하세요)") from e
    meta = _meta_for(svc, wb, path)
    src = svc.config.root / meta["source_rel"]
    if not src.exists() or _sha256(src) != meta["source_sha256"]:
        raise ToolError("사본을 만든 뒤 원본이 바뀌었습니다. 새로 내보내서 다시 작업하세요.")
    orig = openpyxl.load_workbook(src)

    plan_sheets, all_cells, ignored = [], [], 0
    for ms in meta["sheets"]:
        title = ms["name"]
        if title in wb.sheetnames:
            ws = wb[title]
        elif ms["index"] < len(wb.worksheets):
            ws = wb.worksheets[ms["index"]]
        else:
            raise ToolError(f"사본에서 시트 '{title}'를 찾을 수 없습니다(시트를 지우거나 이름을 바꾸지 마세요)")
        base, maxc, blocked = ms["cells"], ms["max_col"], set(ms["blocked"])
        real_ws = orig.worksheets[ms["index"]]
        edits, seen = [], set()

        def check(coord: str, r: int, c: int, value: object) -> None:
            nonlocal ignored
            if _same(value, base.get(coord)):
                return
            if c > maxc:
                ignored += 1  # 덧붙인 파생값 열·원본 표 오른쪽
                return
            if c in blocked:
                raise ToolError(f"{title}!{coord}: 차단된 열(민감정보)은 바꿀 수 없습니다. 그 셀을 되돌리고 다시 가져오세요.")
            real = svc._restore(value, "excel_import", None, f"{title}!{coord}")
            o = real_ws.cell(row=r, column=c).value
            if isinstance(real, str) and isinstance(o, (int, float)) and not isinstance(o, bool):
                try:
                    real = int(real) if re.fullmatch(r"-?\d+", real.strip()) else float(real)
                except ValueError:
                    pass
            edits.append((r, c, real, coord))

        for row in ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=max(ws.max_column or 0, maxc)):
            for cell in row:
                seen.add(cell.coordinate)
                check(cell.coordinate, cell.row, cell.column, cell.value)
        for coord, old in base.items():  # 사본에서 지워진 셀(행 삭제 등)
            if coord not in seen and old is not None:
                cc = ws[coord]
                check(coord, cc.row, cc.column, None)
        if edits:
            plan_sheets.append((ms["index"], real_ws.title, edits))
            all_cells += [f"{real_ws.title}!{coord}" for *_, coord in edits]
    extra = [n for n in wb.sheetnames if n not in {s["name"] for s in meta["sheets"]}]
    if not plan_sheets:
        raise ToolError("기준과 비교해 바뀐 셀이 없습니다" + (f"(파생값 열 등 {ignored}칸은 무시)" if ignored else ""))

    cid, cdir = svc.queue.create("edit_cells", {
        "source_rel": meta["source_rel"], "source_sha256": meta["source_sha256"], "output_file": src.name,
        "sheet_index": plan_sheets[0][0], "via": "excel_copy", "export_id": meta["export_id"],
        "sheets": [{"sheet_index": si, "sheet": name, "cells": [coord for *_, coord in ed]} for si, name, ed in plan_sheets],
        "cells": all_cells})
    for si, _name, ed in plan_sheets:
        tws = orig.worksheets[si]
        for r, c, v, _coord in ed:
            tws.cell(row=r, column=c, value=v)
    orig.save(cdir / src.name)
    meta["imports"].append({"change_id": cid, "at": now()})
    _, meta_dir = _dirs(svc)
    (meta_dir / f"{meta['export_id']}.json").write_text(json.dumps(meta, ensure_ascii=False, default=str), encoding="utf-8")
    n = sum(len(ed) for *_, ed in plan_sheets)
    svc.audit.log(svc.actor, "excel_import", status="ok", saved=n, change_id=cid)
    warnings = [f"사본에 새로 생긴 시트는 가져오지 않았습니다: {len(extra)}개"] if extra else []
    return {"change_id": cid, "saved": n, "ignored": ignored, "warnings": warnings,
            "sheets": [{"sheet": name, "cells": len(ed)} for _si, name, ed in plan_sheets]}


def list_exports(svc: "Service") -> list[dict]:
    out_dir, meta_dir = _dirs(svc)
    res = []
    for mp in sorted(meta_dir.glob("e_*.json"), reverse=True):
        try:
            m = json.loads(mp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        m["path"] = out_dir / m["file"]
        res.append(m)
    return res
