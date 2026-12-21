"""바탕화면 바로가기 「가명화 MCP 설정」(macOS: 작은 앱, Windows: .lnk).

Claude Desktop이 꺼져 있어도 설정 창(승인·검토·조회)을 열 수 있게, 확장과 같은 Python으로 `pseudonymizer.cli ui`를 띄운다.
터미널·콘솔 창은 뜨지 않고(macOS AppleScript 앱, Windows pythonw.exe), 설정 창은 30분 동안 쓰지 않으면 스스로 끝난다.
같은 Python을 쓰므로 키체인 「항상 허용」도 그대로 쓴다. 만들 때는 사용자가 처음 확인 화면의 버튼을 눌렀을 때뿐이다.
"""

from __future__ import annotations

import base64
import shlex
import subprocess
import sys
from pathlib import Path, PureWindowsPath
from typing import Callable

from .config import Config

NAME = "가명화 MCP 설정"
IDLE_EXIT = 1800


class ShortcutError(RuntimeError):
    pass


def _applescript_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def command(config: Config, python: str) -> str:
    env = {"PSEUDO_ROOT": str(config.root), "PSEUDO_WORKSPACE": str(config.workspace),
           "PSEUDO_POLICY": str(config.policy_path)}
    envs = " ".join(f"{k}={shlex.quote(v)}" for k, v in env.items())
    # cd /: 앱 위치(바탕화면)의 파일이 파이썬 모듈로 읽히지 않게. 끝의 &: 앱은 바로 끝나고 설정 창만 남는다.
    return (f"cd / && {envs} nohup {shlex.quote(python)} -I -m pseudonymizer.cli ui --idle-exit {IDLE_EXIT}"
            " >/dev/null 2>&1 &")


def _ps(s: str) -> str:
    """PowerShell 작은따옴표 문자열."""
    return "'" + s.replace("'", "''") + "'"


def _win_args(config: Config) -> str:
    # .lnk에는 환경 변수를 넣을 수 없어 폴더는 인자로 넘긴다(Windows 명령줄 규칙: 큰따옴표로 감싼다)
    q = lambda v: '"' + str(v).replace('"', '') + '"'
    return (f"-I -m pseudonymizer.cli ui --idle-exit {IDLE_EXIT} --root {q(config.root)} "
            f"--workspace {q(config.workspace)} --policy {q(config.policy_path)}")


def _powershell(script: str, run: Callable):
    enc = base64.b64encode(script.encode("utf-16-le")).decode()  # 한글·공백·따옴표 경로를 그대로 넘긴다
    return run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
               check=True, capture_output=True, text=True)


def _make_windows(config: Config, dest_dir: Path | None, python: str, run: Callable) -> Path:
    if dest_dir is None:  # 바탕화면이 OneDrive로 옮겨진 경우가 많아 Windows에 직접 묻는다
        r = _powershell("[Console]::OutputEncoding=[Text.Encoding]::UTF8; [Environment]::GetFolderPath('Desktop')", run)
        dest_dir = Path((getattr(r, "stdout", "") or "").strip())
    if not dest_dir or not Path(dest_dir).is_dir():
        raise ShortcutError(f"바탕화면 폴더를 찾지 못했습니다: {dest_dir}")
    out = Path(dest_dir) / f"{NAME}.lnk"
    py = PureWindowsPath(python)
    pyw = py.with_name("pythonw.exe") if py.name.lower() == "python.exe" else py  # 콘솔 창 없는 실행 파일
    script = "\n".join([
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + _ps(str(out)) + ")",
        "$s.TargetPath = " + _ps(str(pyw)),
        "$s.Arguments = " + _ps(_win_args(config)),
        "$s.WorkingDirectory = $env:SystemRoot",
        "$s.Description = " + _ps("가명화 MCP 설정 창 열기"),
        "$s.Save()",
    ])
    try:
        _powershell(script, run)
    except (OSError, subprocess.CalledProcessError) as e:
        raise ShortcutError("바로가기를 만들지 못했습니다(PowerShell 실패).") from e
    return out


def make(config: Config, dest_dir: Path | None = None, python: str | None = None,
         run: Callable = subprocess.run, platform: str | None = None) -> Path:
    """바탕화면에 「가명화 MCP 설정」(macOS .app, Windows .lnk)을 만든다(있으면 새로 만든다). 반환: 바로가기 경로."""
    platform = platform or sys.platform
    if platform.startswith("win"):
        return _make_windows(config, dest_dir, python or sys.executable, run)
    if platform != "darwin":
        raise ShortcutError("바탕화면 바로가기는 macOS와 Windows에서만 만들 수 있습니다.")
    dest_dir = Path(dest_dir or Path.home() / "Desktop")
    if not dest_dir.is_dir():
        raise ShortcutError(f"바탕화면 폴더를 찾지 못했습니다: {dest_dir}")
    out = dest_dir / f"{NAME}.app"
    script = f"do shell script {_applescript_str(command(config, python or sys.executable))}"
    try:
        run(["osacompile", "-o", str(out), "-e", script], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError) as e:
        raise ShortcutError("바로가기를 만들지 못했습니다(osacompile 실패).") from e
    return out
