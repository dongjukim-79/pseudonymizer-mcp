"""1.5단계: 문서 검토 후 공개, 제외, 켜기/끄기, 검색, 새 파일·이동·태그 대기열."""

from __future__ import annotations

import json
import shutil

import openpyxl
import pytest

from pseudonymizer import tags as ftags
from pseudonymizer.config import Config
from pseudonymizer.keys import load_keys
from pseudonymizer.service import Service, ToolError

from conftest import fid, secrets_of

ROSTER = "사대보험_명부.xlsx"
DOCX = "문서/인사위원회_회의록.docx"
HWPX = "문서/출장보고.hwpx"
TXT = "문서/메모.txt"
PDF = "문서/report.pdf"


def files(svc):
    return {f["file_id"]: f for f in json.loads(svc.list_files())["files"]}


def fid_any(svc, rel):
    return svc.file_id(rel)


# ── 검토 후 공개 ──
def test_documents_hidden_until_published(svc, docs, data):
    listing = files(svc)
    st = listing[fid_any(svc, DOCX)]
    assert st["status"] == "pending" and "paragraphs" not in st
    with pytest.raises(ToolError, match="검토"):
        svc.read_file(fid_any(svc, DOCX))
    # 검토 대기 문서는 검색에도 안 나온다
    hits = json.loads(svc.search(data["people"][0].phone[-4:]))["hits"]
    assert all(h["file_id"] != fid_any(svc, DOCX) for h in hits)


def test_review_add_name_then_publish(svc, docs, data):
    p = data["people"]
    prev = svc.review_preview(DOCX)
    joined = "\n".join(x["pseudo"] for x in prev)
    # 명부 속 이름은 명부를 읽은 적이 없어도 가려진다(warm_names)
    assert p[0].name not in joined and p[2].rrn not in joined and p[0].phone not in joined
    assert docs["new_name"] in joined  # 명부에 없는 이름은 아직 그대로 → 사람이 추가해야 함
    assert svc.add_terms([docs["new_name"]]) == 1
    svc.publish(DOCX)
    out = svc.read_file(fid_any(svc, DOCX))
    for s in secrets_of(p) + [docs["new_name"], p[3].name]:  # p[3]은 문서 속성 작성자
        assert s not in out
    body = json.loads(out)
    assert any(x.get("where", "").startswith("표1") for x in body["paragraphs"])


def test_hwpx_txt_pdf_read(svc, docs, data):
    p = data["people"]
    svc.add_terms([docs["new_name"]])
    for rel in (HWPX, TXT, PDF):
        svc.publish(rel)
    h = svc.read_file(fid_any(svc, HWPX))
    assert "출장 결과 보고" in h and p[4].name not in h and p[4].account not in h
    assert any(x.get("where", "").startswith("표1") for x in json.loads(h)["paragraphs"])
    t = svc.read_file(fid_any(svc, TXT))
    assert p[5].phone not in t and "test.user@example.ac.kr" not in t and "⟦이메일_" in t
    pdf = svc.read_file(fid_any(svc, PDF))
    assert "010-4321-8765" not in pdf and "⟦전화_" in pdf and "Contact" in pdf


def test_changed_after_publish_needs_review(svc, docs, cfg):
    svc.publish(TXT)
    assert files(svc)[fid_any(svc, TXT)]["status"] == "published"
    (cfg.root / TXT).write_text("새 내용", encoding="utf-8")
    assert files(svc)[fid_any(svc, TXT)]["status"] == "changed"
    with pytest.raises(ToolError):
        svc.read_file(fid_any(svc, TXT))


# ── 제외·켜기/끄기 ──
def test_exclude_file_and_folder(svc, docs):
    svc.settings.set_excluded(ROSTER, True)
    svc.settings.set_excluded("문서", True)
    listing = json.loads(svc.list_files())
    assert all(not f["name"].startswith("문서/") for f in listing["files"])
    assert fid_any(svc, ROSTER) not in {f["file_id"] for f in listing["files"]}
    assert "문서" not in listing["folders"]
    with pytest.raises(ToolError, match="찾을 수 없"):
        svc.read_file(fid_any(svc, ROSTER))
    svc.settings.set_excluded(ROSTER, False)
    svc.read_file(fid_any(svc, ROSTER))


def test_mcp_disabled_and_write_disabled(svc):
    svc.settings.set("allow_write", False)
    svc.read_file(fid(svc, ROSTER))
    with pytest.raises(ToolError, match="쓰기"):
        svc.apply_edits(fid(svc, ROSTER), [{"cell": "F2", "value": "팀장"}])
    with pytest.raises(ToolError, match="쓰기"):
        svc.create_file(None, "a", "md", "x")
    svc.settings.set("mcp_enabled", False)
    with pytest.raises(ToolError, match="꺼 두었"):
        svc.list_files()


def test_settings_change_seen_by_other_process(svc, cfg):
    """설정 창(다른 프로세스)이 바꾼 설정·이름을 MCP가 다음 호출에서 바로 반영."""
    ui = Service(cfg, keys=load_keys(), actor="ui")
    ui.settings.set("mcp_enabled", False)
    with pytest.raises(ToolError):
        svc.list_files()
    ui.settings.set("mcp_enabled", True)
    ui.add_terms(["가나다라마"], "기타")
    out = svc.search("가나다라마")  # 질의 속 용어도 토큰으로 바뀐다
    assert "가나다라마" not in out and "⟦기타_" in out
    ui.close()


# ── 검색 ──
def test_search_by_token_and_name(svc, data):
    p = data["people"]
    roster = json.loads(svc.read_file(fid(svc, ROSTER)))
    tok = roster["rows"][0]["A"]
    res = json.loads(svc.search(tok))
    assert res["total"] >= 1 and any("명부" in h["where"] for h in res["hits"])
    # 사용자가 실명으로 검색해도 토큰으로 바꿔서 찾고, 응답에는 실명이 없다
    out = svc.search(p[0].name)
    assert p[0].name not in out and json.loads(out)["total"] == res["total"]
    blob = json.dumps(res, ensure_ascii=False)
    assert all(s not in blob for s in secrets_of(p))


def test_search_cannot_probe_blocked_or_raw_values(svc, data):
    p = data["people"]
    sick = next(x for x in p if x.disease)
    assert json.loads(svc.search(sick.disease))["total"] == 0  # 차단 열은 검색 안 됨
    assert json.loads(svc.search(p[0].rrn[:6]))["total"] == 0  # 주민번호 앞자리로 찔러보기 불가
    assert json.loads(svc.search(p[0].account.split("-")[-1]))["total"] == 0


# ── 새 파일 ──
def test_create_md_restores_names_and_approves(svc, data, cfg):
    p = data["people"]
    roster = json.loads(svc.read_file(fid(svc, ROSTER)))
    tok = roster["rows"][0]["A"]
    resp = json.loads(svc.create_file(None, f"{tok}_면담", "md", f"# 면담 기록\n{tok} 님과 면담"))
    assert resp["status"] == "pending" and p[0].name not in json.dumps(resp, ensure_ascii=False)
    target = cfg.root / f"{p[0].name}_면담.md"
    assert not target.exists()
    svc.approve(resp["change_id"])
    assert target.read_text(encoding="utf-8") == f"# 면담 기록\n{p[0].name} 님과 면담"
    # AI가 토큰으로만 만든 문서는 바로 공개 상태
    assert files(svc)[svc.file_id(target.name)]["status"] == "published"


def test_create_xlsx_and_docx(svc, data, cfg, docs):
    tok = json.loads(svc.read_file(fid(svc, ROSTER)))["rows"][1]["A"]
    r1 = json.loads(svc.create_file("문서", "상위5", "xlsx", [["성명", "보수월액"], [tok, 7000000]]))
    r2 = json.loads(svc.create_file("문서", "요약", "docx", f"# 요약\n{tok} 승진 대상"))
    svc.approve(r1["change_id"])
    svc.approve(r2["change_id"])
    ws = openpyxl.load_workbook(cfg.root / "문서" / "상위5.xlsx").active
    assert ws["A2"].value == data["people"][1].name and ws["B2"].value == 7000000
    import docx
    d = docx.Document(cfg.root / "문서" / "요약.docx")
    assert any(data["people"][1].name in para.text for para in d.paragraphs)


def test_create_rejects_bad_input(svc, cfg):
    for args in [(None, "../x", "md", "a"), (None, "a/b", "md", "a"), (None, ".hidden", "md", "a"),
                 (None, "a", "exe", "a"), (None, "a", "md", "⟦이름_ffffff⟧"), ("없는폴더", "a", "md", "a"),
                 (None, "a", "csv", "문자열")]:
        with pytest.raises(ToolError):
            svc.create_file(*args)
    assert svc.changes_local() == []
    with pytest.raises(ToolError, match="이미"):
        svc.create_file(None, "사대보험_명부", "xlsx", [["a"]])


# ── 이동·태그 ──
def test_move_file(svc, cfg, docs):
    src_id = fid(svc, ROSTER)
    resp = json.loads(svc.move_file(src_id, "문서", "명부_보관"))
    assert resp["target"] == "문서/명부_보관.xlsx"
    assert (cfg.root / ROSTER).exists()
    svc.approve(resp["change_id"])
    assert not (cfg.root / ROSTER).exists() and (cfg.root / "문서" / "명부_보관.xlsx").exists()


def test_move_keeps_review_status(svc, cfg, docs):
    svc.publish(TXT)
    resp = json.loads(svc.move_file(fid_any(svc, TXT), "", None))
    svc.approve(resp["change_id"])
    assert files(svc)[svc.file_id("메모.txt")]["status"] == "published"


@pytest.mark.skipif(not ftags.available(), reason="xattr 없음")
def test_set_tags(svc, cfg, data):
    tok = json.loads(svc.read_file(fid(svc, ROSTER)))["rows"][0]["A"]
    resp = json.loads(svc.set_tags(fid(svc, ROSTER), ["인사", f"담당 {tok}"]))
    assert ftags.read_tags(cfg.root / ROSTER) == []
    svc.approve(resp["change_id"])
    assert ftags.read_tags(cfg.root / ROSTER) == ["인사", f"담당 {data['people'][0].name}"]
    # 목록에는 태그 속 이름도 토큰으로
    out = svc.list_files()
    assert data["people"][0].name not in out and f"담당 {tok}" in out


def test_reject_and_list_changes(svc, data):
    tok = json.loads(svc.read_file(fid(svc, ROSTER)))["rows"][0]["A"]
    cid = json.loads(svc.create_file(None, tok, "txt", "x"))["change_id"]
    svc.reject(cid)
    with pytest.raises(ToolError):
        svc.approve(cid)
    out = svc.list_changes()
    assert data["people"][0].name not in out
    assert json.loads(out)["changes"][0]["status"] == "rejected"


def test_approve_refuses_stale_move(svc, cfg):
    resp = json.loads(svc.move_file(fid(svc, ROSTER), None, "새이름"))
    shutil.copy(cfg.root / "급여대장_2026-11.xlsx", cfg.root / ROSTER)
    with pytest.raises(ToolError, match="바뀌었"):
        svc.approve(resp["change_id"])


def test_audit_has_no_values_after_everything(svc, data, docs, cfg):
    svc.add_terms([docs["new_name"]])
    svc.publish(DOCX)
    svc.read_file(svc.file_id(DOCX))
    tok = json.loads(svc.read_file(fid(svc, ROSTER)))["rows"][0]["A"]
    svc.search(tok)
    svc.create_file(None, "x", "md", tok)
    log = cfg.audit_path.read_text(encoding="utf-8")
    assert [s for s in secrets_of(data["people"]) + [docs["new_name"]] if s in log] == []
    assert "⟦" not in log


# ── 숨은 자리 ──
def test_hidden_places(svc, docs, data):
    p = data["people"]
    roster = json.loads(svc.read_file(fid(svc, ROSTER)))
    cm = {c["cell"]: c["text"] for c in roster["comments"]}
    assert "F3" in cm and "I4" not in cm  # 차단 열 메모는 숨김
    assert p[0].name not in cm["F3"] and p[0].phone not in cm["F3"] and "팀장 확인 필요" in cm["F3"]
    blob = json.dumps(roster, ensure_ascii=False)
    assert p[1].name not in blob and "진단서" not in blob  # 메모 작성자·차단 열 메모
    svc.add_terms([docs["new_name"]])
    for rel in (DOCX, HWPX):
        svc.publish(rel)
    d = json.loads(svc.read_file(fid_any(svc, DOCX)))
    wheres = {x.get("where") for x in d["paragraphs"]}
    assert {"머리글", "바닥글"} <= wheres
    h = json.loads(svc.read_file(fid_any(svc, HWPX)))
    assert any("각주" in x["text"] for x in h["paragraphs"])
    allout = json.dumps([d, h], ensure_ascii=False)
    for s in (p[6].name, p[6].phone, p[7].name):
        assert s not in allout
