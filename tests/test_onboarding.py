"""배포판 첫 사용 흐름(2026-11-30 사용자 요청: "설정 창이 같이 보였으면", "바탕화면 바로가기").

- 처음 한 번만 설정 창(처음 확인 화면)을 자동으로 연다. 서버는 Claude Desktop을 켤 때마다 뜨므로 매번 열지 않는다.
- 승인 대기가 생기면 승인 화면을 연다(2분에 한 번까지, 설정에서 끌 수 있다).
- 바탕화면 바로가기: Claude Desktop 없이도 설정 창을 여는 작은 앱.
"""

from __future__ import annotations

import json
import shlex

import pytest
from starlette.testclient import TestClient

from pseudonymizer import mcp_server, shortcut, ui as uimod

from conftest import fid

BASE = "http://127.0.0.1:8799"


@pytest.fixture
def client(svc, cfg, tmp_path):
    u = uimod.UI(cfg, 8799, secret="s", claude_config=tmp_path / "c" / "claude_desktop_config.json")
    c = TestClient(u.app(), base_url=BASE, follow_redirects=False)
    c.get("/?t=s")
    return c


@pytest.fixture
def opened(monkeypatch, svc):
    calls = []
    monkeypatch.setattr(mcp_server, "_service", svc)
    monkeypatch.setattr(mcp_server, "_open", lambda config, path="/": calls.append(path))
    monkeypatch.setattr(mcp_server, "_last_auto", 0.0)
    monkeypatch.delenv("PSEUDO_NO_AUTO_OPEN", raising=False)
    return calls


def test_login_link_can_go_to_a_page(svc, cfg):
    u = uimod.UI(cfg, 8799, secret="s")
    c = TestClient(u.app(), base_url=BASE, follow_redirects=False)
    assert c.get("/?t=s&next=/changes").headers["location"] == "/changes"
    for bad in ("//evil.example/x", "https://evil.example", "changes", "/\\evil"):
        assert c.get("/", params={"t": "s", "next": bad}).headers["location"] == "/"


def test_welcome_page_and_onboard(client, svc):
    home = client.get("/").text
    assert 'href="/welcome"' in home                     # 확인 전에는 첫 화면에 안내 줄
    page = client.get("/welcome").text
    for s in ("처음", "폴더", "다른 파일 도구", "바로가기", "승인 대기"):
        assert s in page, s
    assert client.post("/onboard").status_code == 303
    assert svc.settings.data["onboarded"] is True
    assert 'href="/welcome"' not in client.get("/").text.split("<nav>")[1].split("</header>")[1]


def test_toggle_auto_open_approvals(client, svc):
    assert svc.settings.data["auto_open_approvals"] is True   # 기본 켜짐
    client.post("/toggle", data={"key": "auto_open_approvals"})
    assert svc.settings.data["auto_open_approvals"] is False


def test_first_run_opens_welcome_once(opened, svc, monkeypatch):
    mcp_server.first_run_open()
    assert opened == ["/welcome"]
    svc.settings.set("onboarded", True)
    mcp_server.first_run_open()
    assert opened == ["/welcome"]                        # 확인한 뒤로는 열지 않는다
    svc.settings.set("onboarded", False)
    monkeypatch.setenv("PSEUDO_NO_AUTO_OPEN", "1")
    mcp_server.first_run_open()
    assert opened == ["/welcome"]


def test_pending_change_opens_approvals(opened, svc, monkeypatch):
    f = fid(svc, "사대보험_명부.xlsx")
    out = json.loads(mcp_server._queued("apply_edits", f, [{"cell": "F2", "value": "팀장"}], None))
    assert "change_id" in out and opened == ["/changes"]
    mcp_server._queued("apply_edits", f, [{"cell": "F3", "value": "팀장"}], None)
    assert opened == ["/changes"]                        # 2분 안에는 다시 열지 않는다
    monkeypatch.setattr(mcp_server, "_last_auto", 0.0)
    mcp_server._queued("apply_edits", f, [{"cell": "F2", "value": "⟦이름_000000⟧"}], None)
    assert opened == ["/changes"]                        # 거부된 수정안은 열지 않는다
    svc.settings.set("auto_open_approvals", False)
    mcp_server._queued("apply_edits", f, [{"cell": "F4", "value": "팀장"}], None)
    assert opened == ["/changes"]


def test_shortcut_app(cfg, tmp_path):
    ran = []
    out = shortcut.make(cfg, dest_dir=tmp_path, python="/x/파이썬 venv/bin/python",
                        run=lambda argv, **kw: ran.append(argv))
    assert out == tmp_path / "가명화 MCP 설정.app"
    argv = ran[0]
    assert argv[:3] == ["osacompile", "-o", str(out)]
    script = argv[argv.index("-e") + 1]
    assert "-m pseudonymizer.cli ui" in script and "--idle-exit" in script
    assert "'/x/파이썬 venv/bin/python'" in script         # 공백 든 경로도 따옴표로
    assert f"PSEUDO_ROOT={shlex.quote(str(cfg.root))}" in script and f"PSEUDO_WORKSPACE={shlex.quote(str(cfg.workspace))}" in script
    assert script.startswith('do shell script "') and script.endswith('"')
    inner = script[len('do shell script "'):-1]
    assert '"' not in inner.replace('\\"', "")             # AppleScript 문자열 안 따옴표는 모두 이스케이프


def test_shortcut_button(client, monkeypatch, tmp_path):
    made = []
    monkeypatch.setattr(shortcut, "make", lambda config, **kw: made.append(config) or tmp_path / "가명화 MCP 설정.app")
    r = client.post("/shortcut")
    assert r.status_code == 303 and made and "msg=" in r.headers["location"]
