"""OS별 Claude Desktop 폴더(설정 파일·확장이 있는 곳).

- macOS: ~/Library/Application Support/Claude
- Windows: %APPDATA%\\Claude (보통 C:\\Users\\<이름>\\AppData\\Roaming\\Claude)
- Linux: ~/.config/Claude
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Mapping

EXT_ID = "local.mcpb.pseudonymizer-contributors.pseudonymizer"  # manifest author.name에서 나온다 — 바꾸면 기존 설치와 따로 깔린다


def claude_dir(platform: str | None = None, home: Path | None = None, env: Mapping[str, str] | None = None) -> Path:
    platform = platform or sys.platform
    home = Path(home) if home is not None else Path.home()
    env = os.environ if env is None else env
    if platform == "darwin":
        return home / "Library" / "Application Support" / "Claude"
    if platform.startswith("win"):
        appdata = env.get("APPDATA")
        return (Path(appdata) if appdata else home / "AppData" / "Roaming") / "Claude"
    return home / ".config" / "Claude"


def claude_config() -> Path:
    return claude_dir() / "claude_desktop_config.json"


def extension_dir() -> Path:
    return claude_dir() / "Claude Extensions" / EXT_ID
