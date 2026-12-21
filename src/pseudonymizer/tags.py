"""macOS Finder 태그 읽기·쓰기(xattr com.apple.metadata:_kMDItemUserTags)."""

from __future__ import annotations

import plistlib
import shutil
import subprocess
from pathlib import Path

ATTR = "com.apple.metadata:_kMDItemUserTags"


def available() -> bool:
    return shutil.which("xattr") is not None


def read_tags(path: Path) -> list[str]:
    if not available():
        return []
    r = subprocess.run(["xattr", "-px", ATTR, str(path)], capture_output=True, text=True)
    if r.returncode != 0:
        return []
    try:
        arr = plistlib.loads(bytes.fromhex("".join(r.stdout.split())))
    except Exception:
        return []
    return [str(t).split("\n")[0] for t in arr]


def write_tags(path: Path, tags: list[str]) -> None:
    if not available():
        raise RuntimeError("이 시스템에서는 Finder 태그를 쓸 수 없습니다")
    if not tags:
        subprocess.run(["xattr", "-d", ATTR, str(path)], capture_output=True)
        return
    data = plistlib.dumps(list(tags), fmt=plistlib.FMT_BINARY)
    subprocess.run(["xattr", "-wx", ATTR, data.hex(), str(path)], check=True, capture_output=True)
