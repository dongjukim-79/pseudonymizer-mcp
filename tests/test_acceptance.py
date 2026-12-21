"""docs/04_mvp-spec.md 합격 기준 1~10."""

from __future__ import annotations

import hashlib
import json

import openpyxl
import pytest

from pseudonymizer import guard
from pseudonymizer.derive import age_at, gender
from pseudonymizer.service import ToolError

from conftest import fid, secrets_of

ROSTER = "사대보험_명부.xlsx"
PAYROLL = "급여대장_2026-11.xlsx"


def read_all(svc, name, sheet=None):
    return json.loads(svc.read_file(fid(svc, name), sheet))


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def row_of(resp, r):
    return next(x for x in resp["rows"] if x["row"] == r)


# 1. read_file 응답에 이름·주민번호·전화·계좌 0건
def test_1_no_real_values_in_read(svc, data):
    texts = [svc.list_files()]
    for f, rel, _ in svc.files_local():
        texts.append(svc.read_file(f))
        texts.append(svc.read_file(f, 1) if rel == ROSTER else "")
    blob = "\n".join(texts)
    leaks = [s for s in secrets_of(data["people"]) if s in blob]
    assert leaks == []
    # 문서 속성 속 작성자 이름도 없어야 한다
    assert data["people"][1].name not in blob


# 2. 같은 사람은 명부와 급여 대장에서 같은 토큰
def test_2_consistent_tokens(svc, data):
    roster = read_all(svc, ROSTER)
    payroll = read_all(svc, PAYROLL)
    r_tokens = {row["A"]: row["B"] for row in roster["rows"]}
    p_tokens = {row["A"]: row["B"] for row in payroll["rows"]}
    assert len(p_tokens) == 20
    for name_tok, rrn_tok in p_tokens.items():
        assert name_tok in r_tokens
        assert r_tokens[name_tok] == rrn_tok  # 하이픈 유무가 달라도 같은 주민 토큰


# 3. 주민번호 → 만 나이·성별
def test_3_derived(svc, data):
    roster = read_all(svc, ROSTER)
    ref = svc.policy.reference_date
    for i, p in enumerate(data["people"], start=2):
        row = row_of(roster, i)
        assert row["B:만나이"] == age_at(p.rrn, ref)
        assert row["B:성별"] == gender(p.rrn)
    assert roster["derived_columns"] == {"B": ["만나이", "성별"]}


# 4. 토큰 수정안 3건 → outputs/ 사본에 실명 복원, 원본 불변
def test_4_apply_edits_restores_to_copy(svc, data, cfg):
    src = cfg.root / ROSTER
    before = sha(src)
    roster = read_all(svc, ROSTER)
    r2, r3 = row_of(roster, 2), row_of(roster, 3)
    edits = [
        {"cell": "F2", "value": "팀장"},
        {"cell": "J3", "value": f"{r2['A']} 후임"},
        {"cell": "A4", "value": r3["A"]},
    ]
    resp = json.loads(svc.apply_edits(fid(svc, ROSTER), edits))
    assert resp["saved"] == 3
    assert sha(src) == before
    out = cfg.outputs / resp["change_id"] / ROSTER
    ws = openpyxl.load_workbook(out)["명부"]
    p = data["people"]
    assert ws["F2"].value == "팀장"
    assert ws["J3"].value == f"{p[0].name} 후임"
    assert ws["A4"].value == p[1].name
    # 응답에 실명 없음
    assert all(s not in json.dumps(resp, ensure_ascii=False) for s in secrets_of(p))


# 5. 매핑표에 없는 토큰 → 거부, 파일 안 씀
@pytest.mark.parametrize("bad", ["⟦이름_ffffff⟧", "⟦이름_7f3a9⟧", "[이름_7f3a9c] 팀장", "⟦주민_" ])
def test_5_unknown_or_broken_token_rejected(svc, cfg, bad):
    read_all(svc, ROSTER)
    with pytest.raises(ToolError):
        svc.apply_edits(fid(svc, ROSTER), [{"cell": "F2", "value": "팀장"}, {"cell": "A3", "value": bad}])
    assert list(cfg.outputs.iterdir()) == []


def test_5b_token_type_mismatch_rejected(svc, cfg):
    roster = read_all(svc, ROSTER)
    rrn_tok = row_of(roster, 2)["B"]
    forged = rrn_tok.replace("주민", "이름")
    with pytest.raises(ToolError):
        svc.apply_edits(fid(svc, ROSTER), [{"cell": "A3", "value": forged}])
    assert list(cfg.outputs.iterdir()) == []


# 6. approve 후 원본이 바뀌고 backups/에 이전본
def test_6_approve(svc, cfg):
    src = cfg.root / ROSTER
    before = src.read_bytes()
    resp = json.loads(svc.apply_edits(fid(svc, ROSTER), [{"cell": "F2", "value": "팀장"}]))
    cid = resp["change_id"]
    diff = svc.diff(cid)
    assert diff[0][0] == "F2" and diff[0][2] == "팀장"
    backup = svc.approve(cid)
    assert backup.read_bytes() == before
    assert backup.parent.parent == cfg.backups
    assert openpyxl.load_workbook(src)["명부"]["F2"].value == "팀장"
    with pytest.raises(ToolError):
        svc.approve(cid)  # 두 번 반영 금지


def test_6b_approve_refuses_if_original_changed(svc, cfg):
    resp = json.loads(svc.apply_edits(fid(svc, ROSTER), [{"cell": "F2", "value": "팀장"}]))
    src = cfg.root / ROSTER
    wb = openpyxl.load_workbook(src)
    wb["명부"]["F3"] = "과장"
    wb.save(src)
    with pytest.raises(ToolError):
        svc.approve(resp["change_id"])


# 7. 감사 로그에 read·apply·approve, 실값 없음
def test_7_audit_log(svc, data, cfg):
    read_all(svc, ROSTER)
    resp = json.loads(svc.apply_edits(fid(svc, ROSTER), [{"cell": "F2", "value": "팀장"}]))
    svc.approve(resp["change_id"])
    svc.lookup(data["people"][0].name)
    log = cfg.audit_path.read_text(encoding="utf-8")
    tools = [json.loads(x)["tool"] for x in log.splitlines()]
    for t in ("read_file", "apply_edits", "approve"):
        assert t in tools
    assert [s for s in secrets_of(data["people"]) if s in log] == []
    assert "⟦" not in log  # 토큰도 쓰지 않는다


# 8. 출력 가드
def test_8_guard_blocks_real_values(svc, data, cfg):
    read_all(svc, ROSTER)
    p = data["people"][0]
    with pytest.raises(guard.GuardError):
        svc.respond("read_file", {"leak": p.name})
    with pytest.raises(guard.GuardError):
        svc.respond("read_file", {"leak": "010-9999-8888"})  # 매핑표에 없어도 패턴으로
    with pytest.raises(guard.GuardError):
        svc.respond("read_file", {"leak": "8001011999999"})
    last = json.loads(cfg.audit_path.read_text(encoding="utf-8").splitlines()[-1])
    assert last["status"] == "guard_blocked"
    assert p.name not in cfg.audit_path.read_text(encoding="utf-8")


def test_8b_mcp_layer_returns_safe_error(svc, data, monkeypatch):
    from pseudonymizer import mcp_server

    monkeypatch.setattr(mcp_server, "_service", svc)
    read_all(svc, ROSTER)
    leak_name = data["people"][0].name
    monkeypatch.setattr(svc, "list_files", lambda: svc.respond("list_files", {"x": leak_name}))
    out = mcp_server._safe(svc.list_files)
    assert leak_name not in out and "출력 가드" in out


# 9. 2등급 열은 이름만 "차단됨", 값 없음
def test_9_sensitive_column_blocked(svc, data):
    roster = read_all(svc, ROSTER)
    blocked = {b["header"]: b for b in roster["blocked_columns"]}
    assert blocked["병명"]["status"] == "차단됨"
    assert {"연락처", "계좌번호"} <= set(blocked)
    blob = json.dumps(roster, ensure_ascii=False)
    for p in data["people"]:
        if p.disease:
            assert p.disease not in blob
    for row in roster["rows"]:
        assert "I" not in row and "C" not in row and "D" not in row
    with pytest.raises(ToolError):
        svc.apply_edits(fid(svc, ROSTER), [{"cell": "I2", "value": "없음"}])


# 10. 비고란 속 전화번호·주민번호 토큰화
def test_10_free_text_patterns(svc, data):
    roster = read_all(svc, ROSTER)
    notes = {r["row"]: r.get("J") for r in roster["rows"]}
    checked = 0
    for i, p in enumerate(data["people"], start=2):
        if p.phone in p.note or p.rrn in p.note:
            assert "⟦전화_" in notes[i] or "⟦주민_" in notes[i]
            checked += 1
        if p.note.startswith(p.name):  # 매핑표에 있는 이름은 비고란에서도 치환
            assert notes[i].startswith("⟦이름_")
    assert checked >= 3


# 기타: 파일명·시트명 속 이름, 입사일 범주화, 차단 경로
def test_names_in_filenames_and_sheets(svc, data):
    listing = json.loads(svc.list_files())
    names = [f["name"] for f in listing["files"]]
    assert any(n.startswith("⟦이름_") and n.endswith("_개인정보.csv") for n in names)
    roster = read_all(svc, ROSTER)
    assert roster["sheets"][1]["name"].startswith("⟦이름_")
    memo = read_all(svc, ROSTER, 1)
    assert data["people"][0].name not in json.dumps(memo, ensure_ascii=False)


def test_generalize_hire_date(svc, data):
    roster = read_all(svc, ROSTER)
    for i, p in enumerate(data["people"], start=2):
        assert row_of(roster, i)["G"] == f"{p.hired.year}년"


def test_blocked_paths(svc, cfg):
    (cfg.root / "보안과제").mkdir()
    import shutil
    shutil.copy(cfg.root / ROSTER, cfg.root / "보안과제" / "a.xlsx")
    svc.policy.blocked_paths = ["보안과제"]
    assert all("a.xlsx" not in rel for _, rel, _ in svc.files_local())


def test_csv_roundtrip(svc, data, cfg):
    csvname = f"{data['people'][2].name}_개인정보.csv"
    src = cfg.root / csvname
    before = src.read_bytes()
    r = json.loads(svc.read_file(fid(svc, csvname)))
    tok = row_of(r, 2)["A"]
    resp = json.loads(svc.apply_edits(fid(svc, csvname), [{"cell": "D2", "value": f"{tok} 승진"}]))
    out = (cfg.outputs / resp["change_id"] / csvname).read_bytes()
    assert out.startswith(b"\xef\xbb\xbf")  # 원래 인코딩(BOM) 유지
    assert f"{data['people'][0].name} 승진".encode() in out
    assert src.read_bytes() == before


def test_formula_kept_in_copy(svc, cfg):
    resp = json.loads(svc.apply_edits(fid(svc, PAYROLL), [{"cell": "C2", "value": "기획처"}]))
    ws = openpyxl.load_workbook(cfg.outputs / resp["change_id"] / PAYROLL).active
    assert ws["F2"].value == "=D2+E2"


# 회귀: 파일 ID가 숫자만으로 나와 출력 가드가 전화번호로 막던 문제(2026-12-21)
def test_file_id_never_looks_like_phone(svc, monkeypatch):
    from pseudonymizer.detectors import detect

    monkeypatch.setattr(type(svc.keys), "hmac_hex", lambda self, msg: "0212345678" + "0" * 54)
    fid_ = svc.file_id("사대보험_명부.xlsx")
    assert not any(c.isdigit() for c in fid_[2:]) and detect(json.dumps({"file_id": fid_})) == []
    assert json.loads(svc.respond("list_files", {"files": [{"file_id": fid_}]}))  # 가드를 통과한다
