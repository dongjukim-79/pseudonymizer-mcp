"""Claude Desktop 확장(.mcpb) 만들기.

프로젝트 루트에서 바로 pack하지 않는다(mcpb pack은 .gitignore를 따르지 않아 workspace/·.venv가 들어갈 수 있다).
허용 목록 파일만 build/mcpb에 복사한 뒤 pack하고, 결과 zip 목록을 다시 검사한다.

사용: uv run python scripts/build_mcpb.py   (node/npx 필요)
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "build" / "mcpb"
DIST = ROOT / "dist"
FILES = ["manifest.json", "pyproject.toml", "uv.lock", ".python-version", "README.md", "policy.yaml", "icon.png"]
DIRS = ["src"]
MCPB = "@anthropic-ai/mcpb@2.1.2"


def allowed(name: str) -> bool:
    return name in FILES or any(name.startswith(d + "/") for d in DIRS)


def stage() -> Path:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True)
    for f in FILES:
        if (ROOT / f).exists():
            shutil.copy2(ROOT / f, STAGE / f)
    for d in DIRS:
        shutil.copytree(ROOT / d, STAGE / d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    return STAGE


def check_zip(path: Path) -> list[str]:
    names = [n for n in zipfile.ZipFile(path).namelist() if not n.endswith("/")]
    return [n for n in names if not allowed(n)]


def main() -> int:
    s = stage()
    version = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))["version"]
    DIST.mkdir(exist_ok=True)
    out = DIST / f"pseudonymizer-{version}.mcpb"
    subprocess.run(["npx", "-y", MCPB, "validate", str(s / "manifest.json")], check=True)
    subprocess.run(["npx", "-y", MCPB, "pack", str(s), str(out)], check=True)
    bad = check_zip(out)
    if bad:
        print("번들에 허용 밖 파일이 있습니다:", bad, file=sys.stderr)
        return 1
    print(f"만들었습니다: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
