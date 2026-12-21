"""같은 PC의 '범용 파일 MCP' 경고.

가명화 MCP를 써도, 같은 채팅에 켜진 다른 MCP가 경로로 원본을 읽으면 원본이 그대로 클라우드로 간다
(2026-11-28 시연: 맥에 kordoc·hwp-mcp·PDF 확장·playwright가 켜져 있었다).
"""

from __future__ import annotations

import json
from pathlib import Path

from pseudonymizer.filemcp import scan


def _setup(tmp_path: Path, servers: dict, exts: dict) -> Path:
    cfg = tmp_path / "Claude" / "claude_desktop_config.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")
    sd, md = cfg.parent / "Claude Extensions Settings", cfg.parent / "Claude Extensions"
    sd.mkdir()
    for ext_id, (enabled, manifest, user) in exts.items():
        (sd / f"{ext_id}.json").write_text(json.dumps({"isEnabled": enabled, "userConfig": user}), encoding="utf-8")
        (md / ext_id).mkdir(parents=True)
        (md / ext_id / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return cfg


def test_scan_finds_file_readers(tmp_path):
    root, ws = tmp_path / "home" / "Demo" / "원본", tmp_path / "home" / "Demo" / "작업"
    cfg = _setup(tmp_path, {
        "kordoc": {"command": "npx", "args": ["-y", "kordoc", "mcp"]},
        "fs-home": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", str(tmp_path / "home")]},
        "playwright": {"command": "npx", "args": ["@playwright/mcp@latest"]},
        "mini-gw": {"command": "npx", "args": ["-y", "mcp-remote", "http://100.1.2.3:7801/mcp"]},    # 다른 기기
        "nas": {"command": "/usr/bin/ssh", "args": ["r3090", "python", "server.py"]},                # 다른 기기
        "weather": {"command": "node", "args": ["weather.js"]},
        "erp": {"command": "node", "args": ["server.js"], "env": {"PARSER": "/opt/kordoc/bin"}},     # env 속 도구 이름은 오탐
        "envroot": {"command": "node", "args": ["s.js"], "env": {"ROOT": str(ws)}},                 # env 속 폴더 연결은 잡는다
        "pseudonymizer": {"command": "uv", "args": ["run", "pseudonymizer-mcp"]},
    }, {
        "ant.dir.gh.anthropic.pdf-server-mcp": (True, {"name": "pdf-viewer", "tools": [{"name": "read_pdf_bytes"}]}, {}),
        "local.mcpb.x.off-filesystem": (False, {"name": "filesystem"}, {}),
        "local.mcpb.y.notes": (True, {"name": "notes"}, {"folder": str(ws.parent)}),
    })
    found = {f["name"]: f for f in scan(cfg, root, ws)}
    assert found["fs-home"]["level"] == "high"          # 원본의 상위 폴더를 통째로 연결
    assert found["notes"]["level"] == "high" and found["notes"]["source"] == "extension"
    assert found["kordoc"]["level"] == "medium" and "경로" in found["kordoc"]["why"]
    assert found["playwright"]["level"] == "medium"
    assert found["pdf-viewer"]["level"] == "medium"
    assert found["envroot"]["level"] == "high"
    for name in ("mini-gw", "nas", "weather", "erp", "pseudonymizer", "filesystem"):  # 원격·무관·자기 자신·꺼진 확장
        assert name not in found
    assert [f["level"] for f in scan(cfg, root, ws)][:3] == ["high"] * 3   # 위험한 것부터


def test_scan_without_config(tmp_path):
    assert scan(tmp_path / "없음" / "claude_desktop_config.json", tmp_path / "r", tmp_path / "w") == []


def test_overview_shows_file_tool_warning(svc, cfg, tmp_path):
    from starlette.testclient import TestClient as TC

    from pseudonymizer.ui import UI

    ccfg = _setup(tmp_path, {"kordoc": {"command": "npx", "args": ["kordoc", "mcp"]}}, {})
    ui = UI(cfg, 8799, secret="s", claude_config=ccfg)
    c = TC(ui.app(), base_url="http://127.0.0.1:8799", follow_redirects=False)
    c.get("/?t=s")
    r = c.get("/")
    assert "kordoc" in r.text and "다른 파일 도구" in r.text
