"""Claude Code용 차단 설정 묶음(`pseudo claude-code <폴더>`).

Claude Code는 Read·Grep·Bash 같은 파일 도구를 기본으로 가져 원본을 우회해 읽을 수 있다.
묶음은 원본·작업 폴더 읽기를 막고, 셸·외부 전송·하위 에이전트 도구를 빼고, 가명화 MCP만 붙인다.
(2026-11-28 claude 2.1.173, 2026-11-29 차단 모드 포함 2.1.332에서 합성 데이터로 실제 차단 확인)
"""

from __future__ import annotations

import json
import os

import pytest

from pseudonymizer import claude_code
from pseudonymizer.cli import main


def _settings(dest):
    return json.loads((dest / ".claude" / "settings.json").read_text(encoding="utf-8"))


def test_bundle_blocks_originals_and_tools(cfg, tmp_path):
    dest = tmp_path / "cc"
    claude_code.build(dest, cfg, ext_dir=None)
    s = _settings(dest)
    deny = s["permissions"]["deny"]
    for d in (cfg.root, cfg.workspace):
        for verb in ("Read", "Edit"):
            assert f"{verb}(/{d}/**)" in deny          # '//' 절대경로(단일 '/'는 설정 파일 기준)
        assert f"/{d}" in s["sandbox"]["filesystem"]["denyRead"]
    for tool in ("Bash", "Monitor", "Glob", "Grep", "WebFetch", "WebSearch", "Agent", "Task", "Workflow", "RemoteTrigger", "CronCreate"):
        assert tool in deny
    assert f"Edit(/{dest.resolve()}/.claude/**)" in deny and f"Edit(/{dest.resolve()}/.mcp.json)" in deny
    assert s["sandbox"]["allowUnsandboxedCommands"] is False
    assert all(a.startswith("mcp__pseudonymizer__") for a in s["permissions"]["allow"])
    assert "mcp__pseudonymizer__apply_edits" not in s["permissions"]["allow"]  # 쓰기는 매번 묻는다
    # 영어 "New MCP server found" 확인 창 없이, 이 이름의 서버만 미리 승인(다른 이름은 자동으로 안 켜짐)
    assert s["enabledMcpjsonServers"] == ["pseudonymizer"] and "enableAllProjectMcpServers" not in s


def test_bundle_mcp_and_launcher(cfg, tmp_path):
    dest = tmp_path / "cc"
    claude_code.build(dest, cfg, ext_dir=None)
    m = json.loads((dest / ".mcp.json").read_text(encoding="utf-8"))
    assert list(m["mcpServers"]) == ["pseudonymizer"]
    env = m["mcpServers"]["pseudonymizer"]["env"]
    assert env["PSEUDO_ROOT"] == str(cfg.root) and env["PSEUDO_WORKSPACE"] == str(cfg.workspace)
    start = dest / "start.sh"
    assert os.access(start, os.X_OK)
    t = start.read_text(encoding="utf-8")
    assert "--strict-mcp-config" in t and "--mcp-config .mcp.json" in t and "--setting-sources project,local" in t
    assert "Yes, I trust this" in t and "믿고 열까요" in t   # 영어 신뢰 확인 창을 한국어로 미리 설명
    assert "⟦" in (dest / "CLAUDE.md").read_text(encoding="utf-8")


def test_bundle_prefers_installed_extension(cfg, tmp_path):
    ext = tmp_path / "ext"
    ext.mkdir()
    (ext / "manifest.json").write_text("{}", encoding="utf-8")
    dest = tmp_path / "cc"
    claude_code.build(dest, cfg, ext_dir=ext)
    args = json.loads((dest / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["pseudonymizer"]["args"]
    assert str(ext) in args and "--frozen" in args


@pytest.mark.parametrize("where", ["in_root", "in_workspace", "contains_root"])
def test_bundle_refuses_unsafe_folder(cfg, tmp_path, where):
    dest = {"in_root": cfg.root / "cc", "in_workspace": cfg.workspace / "cc",
            "contains_root": cfg.root.parent}[where]
    with pytest.raises(claude_code.BundleError):
        claude_code.build(dest, cfg, ext_dir=None)


def test_bundle_does_not_overwrite_without_force(cfg, tmp_path):
    dest = tmp_path / "cc"
    claude_code.build(dest, cfg, ext_dir=None)
    with pytest.raises(claude_code.BundleError):
        claude_code.build(dest, cfg, ext_dir=None)
    claude_code.build(dest, cfg, ext_dir=None, force=True)


def test_cli_claude_code(cfg, tmp_path, capsys):
    dest = tmp_path / "cc"
    assert main(["claude-code", str(dest)]) == 0
    assert (dest / "start.sh").exists()
    assert "start.sh" in capsys.readouterr().out


def test_bundle_attaches_guard_mod(cfg, tmp_path):
    """차단 모드(pseudo-guard): 가명화 MCP 도구만 허용하는 기본 거부. settings.json의 deny 목록은
    새 버전의 새 도구를 막지 못한다(2026-11-28 Monitor·Workflow가 남았던 일) → 모드로 한 겹 더."""
    dest = tmp_path / "cc"
    claude_code.build(dest, cfg, ext_dir=None)
    mod = dest / "pseudo-guard"
    assert (mod / ".claude-plugin" / "plugin.json").exists() and (mod / "hooks" / "register.ts").exists()
    assert not list(mod.rglob("*.test.ts"))                     # 테스트 파일은 묶음에 넣지 않는다
    g = json.loads((dest / ".claude" / "pseudo-guard.json").read_text(encoding="utf-8"))
    assert g == {"root": str(cfg.root.resolve()), "workspace": str(cfg.workspace.resolve()),
                 "bundle": str(dest.resolve()), "mcp": "pseudonymizer"}
    t = (dest / "start.sh").read_text(encoding="utf-8")
    assert 'PSEUDO_GUARD="$PWD/.claude/pseudo-guard.json"' in t and '--plugin-dir "$PWD/pseudo-guard"' in t
    assert f"Edit(/{dest.resolve()}/pseudo-guard/**)" in _settings(dest)["permissions"]["deny"]
    # 다시 만들 때(--force) 모드 폴더도 새로 깐다
    (mod / "hooks" / "register.ts").write_text("// 망가짐", encoding="utf-8")
    claude_code.build(dest, cfg, ext_dir=None, force=True)
    assert "verdict" in (mod / "hooks" / "register.ts").read_text(encoding="utf-8")
