"""로컬 설정 창: 보안(Host·쿠키·Origin), 토글, 제외, 검토·공개, 승인, Claude Desktop 등록."""

from __future__ import annotations

import json
import re

import pytest
from starlette.testclient import TestClient

from pseudonymizer.ui import UI

from conftest import fid

PORT = 8799
BASE = f"http://127.0.0.1:{PORT}"


@pytest.fixture
def ui(svc, cfg, tmp_path):
    return UI(cfg, PORT, secret="s3cret-token", claude_config=tmp_path / "claude" / "claude_desktop_config.json")


@pytest.fixture
def client(ui):
    c = TestClient(ui.app(), base_url=BASE, follow_redirects=False)
    r = c.get("/?t=s3cret-token")
    assert r.status_code == 303 and "pseudo_ui" in r.headers["set-cookie"]
    assert "samesite=strict" in r.headers["set-cookie"].lower() and "httponly" in r.headers["set-cookie"].lower()
    return c


def test_security_checks(ui):
    c = TestClient(ui.app(), base_url=BASE, follow_redirects=False)
    assert c.get("/").status_code == 401                       # 쿠키 없음
    assert c.get("/?t=wrong").status_code == 401
    evil = TestClient(ui.app(), base_url="http://evil.example:8799")
    assert evil.get("/?t=s3cret-token").status_code == 400     # DNS 리바인딩
    c.get("/?t=s3cret-token")
    r = c.post("/toggle", data={"key": "mcp_enabled"}, headers={"origin": "http://evil.example"})
    assert r.status_code == 403                                 # CSRF
    r = c.get("/")
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store"
    assert "<script" not in r.text


def test_same_origin_post_with_null_origin(client):
    """실제 Chrome: 같은 창의 폼 POST인데 Origin이 "null"로 올 수 있다(2026-11-28 시연에서 승인이 403으로 막힘).
    Sec-Fetch-Site는 페이지가 위조할 수 없는 헤더라, same-origin일 때만 받아 준다."""
    ok = {"origin": "null", "sec-fetch-site": "same-origin"}
    assert client.post("/toggle", data={"key": "mcp_enabled"}, headers=ok).status_code != 403
    for bad in ({"origin": "null"}, {"origin": "null", "sec-fetch-site": "cross-site"},
                {"origin": "http://evil.example", "sec-fetch-site": "same-origin"}):
        assert client.post("/toggle", data={"key": "mcp_enabled"}, headers=bad).status_code == 403
    # 같은 창 POST에 진짜 Origin이 붙도록 no-referrer 대신 same-origin 정책을 쓴다
    assert client.get("/").headers["referrer-policy"] == "same-origin"


def test_extension_install_counts_as_registered(client, ui):
    """.mcpb로 설치하면 mcpServers가 아니라 'Claude Extensions Settings'에 기록된다. 미등록으로 보이면
    사용자가 [등록]을 눌러 같은 서버가 두 번 붙는다(2026-11-28 시연)."""
    d = ui.claude_config.parent / "Claude Extensions Settings"
    d.mkdir(parents=True)
    (d / "local.mcpb.pseudonymizer-contributors.pseudonymizer.json").write_text(
        '{"isEnabled": true, "userConfig": {}}', encoding="utf-8")
    reg = ui.claude_registered()
    assert reg["registered"] and reg["via"] == "extension"
    r = client.get("/")
    assert "확장으로 설치됨" in r.text and 'action="/register"' not in r.text
    assert client.post("/register").status_code != 303 or not ui.claude_config.exists()


def test_pages_render(client, docs):
    for path in ("/", "/files", "/excel", "/changes", "/lookup", "/settings", "/log", f"/review?rel={docs['dir'].name}/메모.txt"):
        r = client.get(path)
        assert r.status_code == 200, path
    assert client.get("/review?rel=../../etc/passwd").status_code == 200  # 오류 화면(경로 밖 거부)
    assert "찾을 수 없" in client.get("/review?rel=../../etc/passwd").text


def test_toggle_and_exclude(client, svc):
    assert client.post("/toggle", data={"key": "mcp_enabled"}).status_code == 303
    assert svc.settings.data["mcp_enabled"] is False
    client.post("/toggle", data={"key": "mcp_enabled"})
    client.post("/exclude", data={"rel": "사대보험_명부.xlsx", "on": "1"})
    assert svc.settings.is_excluded("사대보험_명부.xlsx")
    assert "AI에서 제외" in client.get("/files").text


def test_review_terms_publish(client, svc, docs, data):
    rel = "문서/인사위원회_회의록.docx"
    page = client.get(f"/review?rel={rel}").text
    assert data["people"][0].name in page            # 로컬 화면엔 원문이 보인다
    assert "<mark" in page
    client.post(f"/terms?rel={rel}", data={"terms": docs["new_name"], "type": "이름"})
    assert svc.vault.find_token("이름", docs["new_name"])
    client.post(f"/publish?rel={rel}")
    assert svc.status(rel, svc.config.root / rel) == "published"
    out = svc.read_file(svc.file_id(rel))
    assert docs["new_name"] not in out


def test_changes_approve_via_ui(client, svc, cfg):
    cid = json.loads(svc.apply_edits(fid(svc, "사대보험_명부.xlsx"), [{"cell": "F2", "value": "팀장"}]))["change_id"]
    page = client.get("/changes").text
    assert cid in page and "팀장" in page
    assert client.post("/approve", data={"cid": cid}).status_code == 303
    assert svc.queue.load(cid)["status"] == "approved"
    assert "승인" in client.get("/changes").text


def test_lookup_page(client, svc, data):
    tok = json.loads(svc.read_file(fid(svc, "사대보험_명부.xlsx")))["rows"][0]["A"]
    r = client.get("/lookup", params={"q": data["people"][0].name})
    assert tok in r.text


def test_policy_save_validates(client, cfg, monkeypatch, tmp_path):
    pol = tmp_path / "policy.yaml"
    pol.write_text(cfg.policy_path.read_text(encoding="utf-8"), encoding="utf-8")
    # 정책 경로를 임시 파일로 바꿔서 테스트(저장소 policy.yaml을 건드리지 않음)
    bad = "columns:\n  - match: [x]\n    action: explode\n"
    import dataclasses
    svc_cfg = dataclasses.replace(cfg, policy_path=pol)
    u = UI(svc_cfg, PORT, secret="x")
    c = TestClient(u.app(), base_url=BASE, follow_redirects=False)
    c.get("/?t=x")
    r = c.post("/policy", data={"policy": bad})
    assert "err=" in r.headers["location"] and "explode" not in pol.read_text(encoding="utf-8")
    good = pol.read_text(encoding="utf-8").replace("reference_date: 2026-12-31", "reference_date: 2027-03-01")
    r = c.post("/policy", data={"policy": good})
    assert "msg=" in r.headers["location"] and "2027-03-01" in pol.read_text(encoding="utf-8")
    assert list((cfg.backups / "policy").iterdir())
    assert str(u.svc.policy.reference_date) == "2027-03-01"


def test_llm_settings_reject_public(client, svc):
    r = client.post("/llm", data={"base_url": "http://8.8.8.8:8000/v1", "model": "m"})
    assert "err=" in r.headers["location"]
    client.post("/llm", data={"base_url": "http://127.0.0.1:9/v1", "model": "m"})
    assert svc.settings.data["llm"]["base_url"] == "http://127.0.0.1:9/v1"


def test_register_claude_desktop(client, ui, cfg):
    p = ui.claude_config
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"mcpServers": {"fs": {"command": "npx", "args": ["server-filesystem", str(cfg.root)]}},
                             "other": 1}), encoding="utf-8")
    assert "원본" in client.get("/").text          # 범용 파일시스템 MCP 경고
    assert client.post("/register").status_code == 303
    new = json.loads(p.read_text(encoding="utf-8"))
    entry = new["mcpServers"]["pseudonymizer"]
    assert entry["args"][-1] == "pseudonymizer-mcp" and entry["env"]["PSEUDO_ROOT"] == str(cfg.root)
    assert new["other"] == 1 and "fs" in new["mcpServers"]   # 기존 설정 유지
    assert [x for x in p.parent.iterdir() if re.search(r"\.bak-\d+$", x.name)]


def test_open_settings_window_hides_url(svc, cfg, monkeypatch):
    """MCP 도구로 설정 창을 열어도 비밀 URL은 응답에 없다."""
    import webbrowser

    from pseudonymizer import mcp_server, ui as ui_mod

    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url))
    monkeypatch.setattr(mcp_server, "_service", svc)
    monkeypatch.setattr(ui_mod, "_embedded", {})
    out = mcp_server._open_settings()
    assert opened and "?t=" in opened[0]
    secret = opened[0].split("?t=")[1]
    assert secret not in out and "127.0.0.1" not in out and json.loads(out)["opened"] is True
    ui_mod._embedded["server"].should_exit = True


def test_bundle_requires_workspace(monkeypatch, tmp_path):
    from pseudonymizer import config as cfgmod

    monkeypatch.setattr(cfgmod, "is_bundle", lambda: True)
    monkeypatch.delenv("PSEUDO_WORKSPACE", raising=False)
    with pytest.raises(RuntimeError, match="작업 폴더"):
        cfgmod.Config.from_env()
