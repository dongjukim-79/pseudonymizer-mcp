"""Excel용 가명화 사본(내보내기·가져오기).

Claude for Excel은 열린 통합문서를 그대로 읽는다. 원본 대신 토큰 사본을 열어 작업하고,
바뀐 셀만 복원해 승인 대기에 넣는다(2026-11-28 사용자 요청: "사본 방식 만들어").
"""

from __future__ import annotations

import html
import json
import zipfile

import openpyxl
import pytest

from pseudonymizer.cli import main
from pseudonymizer.service import ToolError

from conftest import secrets_of

ROSTER, PAYROLL = "사대보험_명부.xlsx", "급여대장_2026-11.xlsx"


def _xml_text(path) -> str:
    """xlsx 안의 모든 XML(셀·시트명·메모·속성·공유 문자열)을 이어 붙인다."""
    with zipfile.ZipFile(path) as z:  # openpyxl은 한글을 &#49457; 같은 숫자 참조로 쓴다 → 풀어서 비교
        return html.unescape("".join(z.read(n).decode("utf-8", "replace") for n in z.namelist()
                                     if n.endswith((".xml", ".rels", ".vml"))))


def _edit(path, sheet, cell, value):
    wb = openpyxl.load_workbook(path)
    (wb.worksheets[sheet] if isinstance(sheet, int) else wb[sheet])[cell] = value
    wb.save(path)


def test_export_has_no_real_values(svc, data, cfg):
    info = svc.export_copy(ROSTER)
    out = info["path"]
    assert out.parent == cfg.workspace / "excel" and out.exists()
    blob = _xml_text(out)
    for s in secrets_of(data["people"]):
        assert s not in blob, "사본에 실값이 남았다"
    wb = openpyxl.load_workbook(out)
    ws = wb.worksheets[0]
    hdr = [c.value for c in ws[1]]
    assert hdr[:10] == ["성명", "주민등록번호", "연락처", "계좌번호", "부서", "직급", "입사일", "보수월액", "병명", "비고"]
    assert str(ws["A2"].value).startswith("⟦이름_") and str(ws["B2"].value).startswith("⟦주민_")
    assert all(ws.cell(row=r, column=9).value is None for r in range(2, ws.max_row + 1))   # 병명(차단) 비움
    assert "주민등록번호:만나이" in hdr and "주민등록번호:성별" in hdr                     # 파생값은 뒤에 붙인다
    assert ws["H2"].value == data["people"][0].salary                                      # 숫자는 그대로
    assert "⟦이름_" in wb.sheetnames[1]                                                    # 시트명 속 이름
    assert wb.properties.creator in (None, "", "가명화 MCP") and info["export_id"] in (wb.properties.keywords or "")
    meta = json.loads((cfg.workspace / "excel" / ".pseudo" / f"{info['export_id']}.json").read_text(encoding="utf-8"))
    assert meta["source_rel"] == ROSTER and data["people"][0].name not in json.dumps(meta, ensure_ascii=False)


def test_export_keeps_formulas(svc, cfg):
    out = svc.export_copy(PAYROLL)["path"]
    ws = openpyxl.load_workbook(out).worksheets[0]
    assert ws["F2"].value == "=D2+E2"


def test_import_roundtrip_to_approval(svc, data, cfg):
    info = svc.export_copy(ROSTER)
    out = info["path"]
    ws = openpyxl.load_workbook(out).worksheets[0]
    tok = ws["A2"].value
    _edit(out, 0, "F2", "부장")
    _edit(out, 0, "J2", f"{tok} 승진 대상")
    res = svc.import_copy(out)
    assert res["saved"] == 2
    cid = res["change_id"]
    d = {a: (o, n) for a, o, n in svc.diff(cid)}
    assert d["명부!F2"][1] == "부장" and d["명부!J2"][1] == f"{data['people'][0].name} 승진 대상"
    svc.approve(cid)
    src = openpyxl.load_workbook(cfg.root / ROSTER).worksheets[0]
    assert src["F2"].value == "부장" and src["A2"].value == data["people"][0].name       # 다른 셀은 그대로
    assert src["B2"].value == data["people"][0].rrn


def test_import_multi_sheet_is_one_change(svc, data, cfg):
    out = svc.export_copy(ROSTER)["path"]
    wb = openpyxl.load_workbook(out)
    wb.worksheets[0]["F3"] = "과장"
    wb.worksheets[1]["B2"] = "확인 완료"
    wb.save(out)
    res = svc.import_copy(out)
    assert res["saved"] == 2 and len(res["sheets"]) == 2
    svc.approve(res["change_id"])
    src = openpyxl.load_workbook(cfg.root / ROSTER)
    assert src.worksheets[0]["F3"].value == "과장" and src.worksheets[1]["B2"].value == "확인 완료"


@pytest.mark.parametrize("cell,value,msg", [
    ("F2", "⟦이름_000000⟧", "매핑표에 없는 토큰"),
    ("I2", "허리디스크", "차단"),
])
def test_import_rejects(svc, cfg, cell, value, msg):
    out = svc.export_copy(ROSTER)["path"]
    _edit(out, 0, cell, value)
    with pytest.raises(ToolError, match=msg):
        svc.import_copy(out)
    assert not [m for m in svc.changes_local() if m["status"] == "pending"]


def test_import_refuses_when_original_changed(svc, cfg):
    out = svc.export_copy(ROSTER)["path"]
    _edit(out, 0, "F2", "부장")
    _edit(cfg.root / ROSTER, 0, "F5", "대리")
    with pytest.raises(ToolError, match="원본이 바뀌"):
        svc.import_copy(out)


def test_import_without_changes(svc, cfg):
    out = svc.export_copy(ROSTER)["path"]
    with pytest.raises(ToolError, match="바뀐 셀이 없"):
        svc.import_copy(out)


def test_derived_columns_ignored_on_import(svc, cfg):
    out = svc.export_copy(ROSTER)["path"]
    ws = openpyxl.load_workbook(out).worksheets[0]
    hdr = [c.value for c in ws[1]]
    col = hdr.index("주민등록번호:만나이") + 1
    wb = openpyxl.load_workbook(out)
    wb.worksheets[0].cell(row=2, column=col, value=99)
    wb.worksheets[0]["F2"] = "부장"
    wb.save(out)
    res = svc.import_copy(out)
    assert res["saved"] == 1 and res["ignored"] >= 1


def test_cli_excel_export_import(svc, cfg, capsys):
    assert main(["excel-export", ROSTER]) == 0
    out_line = capsys.readouterr().out
    path = next(p for p in (cfg.workspace / "excel").glob("*.xlsx"))
    assert str(path) in out_line
    _edit(path, 0, "F2", "부장")
    assert main(["excel-import", str(path)]) == 0
    assert "c_" in capsys.readouterr().out


def test_settings_window_excel_flow(svc, cfg, tmp_path, monkeypatch):
    from starlette.testclient import TestClient

    from pseudonymizer import ui as uimod

    opened = []
    monkeypatch.setattr(uimod, "_reveal", lambda p: opened.append(p))
    u = uimod.UI(cfg, 8799, secret="s", claude_config=tmp_path / "c" / "claude_desktop_config.json")
    c = TestClient(u.app(), base_url="http://127.0.0.1:8799", follow_redirects=False)
    c.get("/?t=s")
    assert "Excel용 사본" in c.get("/files").text
    r = c.post("/excel/export", data={"rel": ROSTER})
    assert r.status_code == 303 and "/excel" in r.headers["location"]
    page = c.get("/excel").text
    ex = svc.list_exports()[0]
    assert ex["file"] in page and opened  # 만든 뒤 Finder에서 사본을 보여 준다
    _edit(ex["path"], 0, "F2", "부장")
    r = c.post("/excel/import", data={"eid": ex["export_id"]})
    assert r.status_code == 303 and "/changes" in r.headers["location"]
    assert "부장" in c.get("/changes").text
