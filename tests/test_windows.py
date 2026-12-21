"""Windows 지원 1단계(2026-11-30). 교직원 PC는 대부분 Windows다.

- 설치 허용(manifest), OS별 Claude Desktop 설정 폴더
- 원본·작업 폴더가 클라우드 동기화 폴더(OneDrive·iCloud·Dropbox…) 안이면 경고(맥에도 해당)
- Windows는 Excel이 연 파일을 잠근다 → 승인 실패를 알아듣게 안내
- 탐색기에서 보기, 태그 도구는 macOS 전용임을 알림, Windows 바로가기(.lnk)
Windows 기기가 없어 실제 Windows 동작은 이 테스트(경로·명령 조립)까지만 확인했다.
"""

from __future__ import annotations

import base64
import dataclasses
import json
import shutil

import pytest
from starlette.testclient import TestClient

from pseudonymizer import paths, shortcut, tags as ftags, ui as uimod
from pseudonymizer.config import PROJECT_ROOT
from pseudonymizer.foldername import sync_warnings
from pseudonymizer.service import ToolError

from conftest import fid


def test_manifest_allows_windows():
    m = json.loads((PROJECT_ROOT / "manifest.json").read_text(encoding="utf-8"))
    assert set(m["compatibility"]["platforms"]) >= {"darwin", "win32"}


def test_claude_dir_per_os(tmp_path):
    assert paths.claude_dir("darwin", home=tmp_path) == tmp_path / "Library/Application Support/Claude"
    assert paths.claude_dir("win32", home=tmp_path, env={"APPDATA": str(tmp_path / "Roaming")}) == tmp_path / "Roaming" / "Claude"
    assert paths.claude_dir("win32", home=tmp_path, env={}) == tmp_path / "AppData" / "Roaming" / "Claude"
    assert paths.claude_dir("linux", home=tmp_path) == tmp_path / ".config" / "Claude"


@pytest.mark.parametrize("rel,word", [
    ("OneDrive - 울산대학교/가명화/원본", "OneDrive"),
    ("OneDrive/바탕 화면/원본", "OneDrive"),
    ("Library/Mobile Documents/com~apple~CloudDocs/가명화", "iCloud"),
    ("Library/CloudStorage/GoogleDrive-a/내 드라이브/원본", "클라우드"),
    ("Dropbox/원본", "Dropbox"),
])
def test_sync_folder_warning(tmp_path, rel, word):
    w = sync_warnings(tmp_path / rel, home=tmp_path, env={})
    assert w and word in w[0]


def test_sync_folder_icloud_desktop_and_onedrive_env(tmp_path):
    assert sync_warnings(tmp_path / "가명화/원본", home=tmp_path, env={}) == []
    assert sync_warnings(tmp_path / "Desktop/원본", home=tmp_path, env={}) == []
    (tmp_path / "Library/Mobile Documents/com~apple~CloudDocs/Desktop").mkdir(parents=True)
    w = sync_warnings(tmp_path / "Desktop/원본", home=tmp_path, env={})
    assert w and "iCloud" in w[0]                      # 「데스크탑 및 문서 폴더」 iCloud 동기화
    od = tmp_path / "회사 드라이브"
    assert sync_warnings(od / "원본", home=tmp_path, env={"OneDriveCommercial": str(od)})


def test_settings_window_shows_sync_warning(svc, cfg, tmp_path):
    root = tmp_path / "OneDrive - 학교" / "원본"
    shutil.copytree(cfg.root, root)
    c2 = dataclasses.replace(cfg, root=root)
    u = uimod.UI(c2, 8799, secret="s", claude_config=tmp_path / "c" / "claude_desktop_config.json")
    c = TestClient(u.app(), base_url="http://127.0.0.1:8799", follow_redirects=False)
    c.get("/?t=s")
    for page in ("/", "/welcome"):
        assert "동기화" in c.get(page).text and "OneDrive" in c.get(page).text


def test_missing_claude_dir_is_not_shown_as_safe(svc, cfg, tmp_path):
    u = uimod.UI(cfg, 8799, secret="s", claude_config=tmp_path / "없는폴더" / "claude_desktop_config.json")
    c = TestClient(u.app(), base_url="http://127.0.0.1:8799", follow_redirects=False)
    c.get("/?t=s")
    assert "점검하지 못했습니다" in c.get("/").text


def test_locked_original_gives_clear_message(svc, cfg, monkeypatch):
    cid = json.loads(svc.apply_edits(fid(svc, "사대보험_명부.xlsx"), [{"cell": "F2", "value": "팀장"}]))["change_id"]
    real = shutil.copyfile

    def locked(src, dst, *a, **k):
        if str(dst).startswith(str(cfg.root)):
            raise PermissionError(13, "The process cannot access the file")
        return real(src, dst, *a, **k)

    monkeypatch.setattr(shutil, "copyfile", locked)
    with pytest.raises(ToolError, match="열려 있"):
        svc.approve(cid)
    assert svc.queue.load(cid)["status"] == "pending"   # 다시 승인할 수 있다


def test_set_tags_refused_without_finder_tags(svc, monkeypatch):
    monkeypatch.setattr(ftags, "available", lambda: False)
    with pytest.raises(ToolError, match="태그"):
        svc.set_tags(fid(svc, "사대보험_명부.xlsx"), ["확인"])


def test_reveal_uses_explorer_on_windows(monkeypatch, tmp_path):
    import subprocess
    import sys

    calls = []
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: calls.append(argv))
    monkeypatch.setattr(sys, "platform", "win32")
    uimod._reveal(tmp_path / "a b.xlsx")
    assert calls == [["explorer", f"/select,{tmp_path / 'a b.xlsx'}"]]


def test_windows_shortcut_lnk(cfg, tmp_path):
    ran = []
    out = shortcut.make(cfg, dest_dir=tmp_path, python="C:\\가명화 확장\\.venv\\Scripts\\python.exe",
                        run=lambda argv, **kw: ran.append(argv), platform="win32")
    assert out == tmp_path / "가명화 MCP 설정.lnk"
    argv = ran[0]
    assert argv[:4] == ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand"]
    ps = base64.b64decode(argv[4]).decode("utf-16-le")
    assert "WScript.Shell" in ps and "pythonw.exe" in ps          # 콘솔 창 없이
    assert "-I -m pseudonymizer.cli ui --idle-exit 1800" in ps
    assert f"--root \"{cfg.root}\"" in ps and f"--workspace \"{cfg.workspace}\"" in ps
    assert f"'{out}'" in ps


def test_windows_shortcut_finds_desktop(cfg, tmp_path):
    desk = tmp_path / "OneDrive" / "바탕 화면"
    desk.mkdir(parents=True)

    class R:
        stdout = str(desk) + "\r\n"

    ran = []
    out = shortcut.make(cfg, python="C:\\p\\python.exe", platform="win32",
                        run=lambda argv, **kw: ran.append(argv) or R())
    assert out == desk / "가명화 MCP 설정.lnk"                  # OneDrive로 옮겨진 바탕화면도 찾는다


def test_cli_ui_accepts_folders(monkeypatch, tmp_path):
    from pseudonymizer import cli

    got = {}
    monkeypatch.setattr(uimod, "serve", lambda **kw: got.update(kw, root=__import__("os").environ["PSEUDO_ROOT"]))
    cli.main(["ui", "--no-browser", "--root", str(tmp_path / "원본"), "--workspace", str(tmp_path / "작업")])
    assert got["root"] == str(tmp_path / "원본") and got["open_browser"] is False


def test_claude_code_bundle_refused_on_windows(cfg, tmp_path):
    from pseudonymizer import claude_code

    with pytest.raises(claude_code.BundleError, match="Windows"):
        claude_code.build(tmp_path / "cc", cfg, ext_dir=None, platform="win32")
