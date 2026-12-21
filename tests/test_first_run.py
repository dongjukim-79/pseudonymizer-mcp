"""처음 실행(.mcpb 설치 직후) — 키체인에 키가 없을 때의 동작.

.mcpb 사용자에게는 `pseudo init`을 돌릴 CLI가 없다. 매핑표가 아직 없으면 키를 새로 만들고,
매핑표가 이미 있는데 키만 없으면 새 키를 만들지 않고 멈춘다(새 키로는 기존 매핑표를 못 연다).
"""

from __future__ import annotations

import json

import pytest

from pseudonymizer import mcp_server
from pseudonymizer.keys import HMAC_USER, SERVICE, KeyError_, load_keys
from pseudonymizer.service import Service


def test_first_run_creates_keys_when_no_vault(cfg, data, memory_keyring):
    assert not cfg.vault_path.exists()
    s = Service(cfg, actor="mcp")
    try:
        assert memory_keyring.get_password(SERVICE, HMAC_USER) is not None
        assert json.loads(s.list_files())["files"]
    finally:
        s.close()


def test_missing_keys_with_existing_vault_refuses(cfg, data, memory_keyring):
    Service(cfg, keys=load_keys(create=True), actor="mcp").close()
    assert cfg.vault_path.exists()
    memory_keyring.store.clear()
    with pytest.raises(KeyError_):
        Service(cfg, actor="mcp")
    assert memory_keyring.get_password(SERVICE, HMAC_USER) is None  # 새 키를 몰래 만들지 않는다


def test_mcp_tool_reports_key_problem_clearly(cfg, data, memory_keyring, monkeypatch):
    Service(cfg, keys=load_keys(create=True), actor="mcp").close()
    memory_keyring.store.clear()
    monkeypatch.setattr(mcp_server, "_service", None)
    out = json.loads(mcp_server._call("list_files"))  # 예외가 아니라 JSON 오류로 돌아와야 한다
    assert "키" in out["error"]
    assert str(cfg.workspace) not in out["error"]


def _audit(cfg) -> list[dict]:
    return [json.loads(l) for l in cfg.audit_path.read_text(encoding="utf-8").splitlines()]


def test_rejections_are_audited_once_with_tool_name(svc, cfg, monkeypatch):
    """거부가 'tool: error, status: ok'로 남던 문제(2026-11-28 시연)."""
    monkeypatch.setattr(mcp_server, "_service", svc)
    fid = next(f for f, rel, _ in svc.files_local() if rel == "사대보험_명부.xlsx")
    json.loads(svc.read_file(fid, 0, 2, 3))
    n0 = len(_audit(cfg))
    out = json.loads(mcp_server._call("apply_edits", fid, [{"bad": 1}], 0))       # 형식 오류
    assert "error" in out
    out = json.loads(mcp_server._call("apply_edits", fid, [{"cell": "J3", "value": "⟦이름_000000⟧"}], 0))
    assert out["error"].startswith("1번째 수정안이 거부됐습니다")                   # "이(가)" 아님
    new = _audit(cfg)[n0:]
    assert [(r["tool"], r["status"]) for r in new] == [("apply_edits", "rejected")] * 2
