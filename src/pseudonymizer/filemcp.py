"""같은 PC에서 원본을 직접 읽을 수 있는 다른 MCP 찾기(설정 창 경고용).

가명화 MCP를 써도, 같은 채팅에 켜진 다른 MCP가 경로로 원본을 읽으면 원본이 그대로 클라우드로 간다.
Claude Desktop 설정(`mcpServers`)과 설치된 확장(`Claude Extensions`)을 훑어 두 단계로 알려 준다.

- high   : 원본·작업 폴더 또는 그 상위 폴더가 설정에 들어 있다(폴더째 연결).
- medium : 경로만 주면 아무 파일이나 읽는 종류로 알려진 도구다(문서 변환·파일시스템·브라우저·셸).

다른 기기에서 도는 원격 MCP(mcp-remote, ssh)는 이 PC의 파일을 못 읽으니 뺀다.
목록에 없는 도구도 파일을 읽을 수 있다 — 이 검사는 완전하지 않다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

# (찾을 말, 이유). 이름·명령·인자·확장 manifest(이름·도구 이름)에서 찾는다.
KNOWN: list[tuple[str, str]] = [
    (r"server-filesystem|\bfilesystem\b|read_text_file|read_multiple_files", "지정 폴더의 파일을 마음대로 읽습니다"),
    (r"desktop-commander|\bshell\b|terminal|code-runner|\bexec\b", "명령을 실행해 아무 파일이나 읽을 수 있습니다"),
    (r"kordoc|hwp|markitdown|docling|pandoc|\bexcel\b|xlsx|docx|office", "경로를 주면 문서(한글·워드·엑셀·PDF 등)를 그대로 읽습니다"),
    (r"\bpdf\b|pdf-|read_pdf", "경로를 주면 PDF를 그대로 읽습니다"),
    (r"playwright|puppeteer|browser|chrome", "브라우저로 file:// 경로의 파일을 열 수 있습니다"),
]
SELF = {"pseudonymizer"}


def _is_remote(entry: dict) -> bool:
    cmd = Path(str(entry.get("command", ""))).name
    args = " ".join(map(str, entry.get("args", []) or []))
    return cmd in ("ssh", "mosh") or "mcp-remote" in args or bool(entry.get("url"))


def _strings(x) -> list[str]:
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [s for v in x.values() for s in _strings(v)]
    if isinstance(x, list):
        return [s for v in x for s in _strings(v)]
    return []


def _touches(values: list[str], targets: list[Path]) -> bool:
    """값 중에 원본·작업 폴더이거나 그 상위 폴더인 경로가 있나."""
    for v in values:
        for part in re.split(r"[\s=,;]+", v):
            if not part.startswith(("/", "~")):
                continue
            try:
                p = Path(part).expanduser().resolve()
            except (OSError, RuntimeError):
                continue
            if p == Path("/"):
                return True
            for t in targets:
                if p == t or p in t.parents or t in p.parents:
                    return True
    return False


def _known(text: str) -> str | None:
    for pat, why in KNOWN:
        if re.search(pat, text, re.IGNORECASE):
            return why
    return None


def _check(name: str, source: str, ident: str, values: list[str], targets: list[Path],
           extra: list[str] | None = None) -> dict | None:
    """values: 종류 판단(이름·명령·인자)과 폴더 연결 판단에 쓴다. extra(env 등): 폴더 연결 판단에만 쓴다."""
    if name.lower() in SELF or "pseudonymizer" in ident.lower():
        return None
    if _touches(values + (extra or []), targets):
        return {"name": name, "source": source, "level": "high",
                "why": "원본·작업 폴더(또는 그 상위 폴더)가 연결돼 있어 원본을 그대로 읽습니다"}
    why = _known(" ".join([name, ident] + values))
    if why:
        return {"name": name, "source": source, "level": "medium", "why": why}
    return None


def scan(claude_config: Path, root: Path, workspace: Path) -> list[dict]:
    targets = [Path(root).expanduser().resolve(), Path(workspace).expanduser().resolve()]
    found: list[dict] = []
    try:
        cfg = json.loads(Path(claude_config).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        cfg = {}
    for name, entry in (cfg.get("mcpServers") or {}).items():
        if not isinstance(entry, dict) or _is_remote(entry):
            continue
        vals = _strings({"command": entry.get("command"), "args": entry.get("args")})
        # env는 다른 도구 경로를 담기도 해(예: 내부에서 쓰는 변환기) 종류 판단에는 쓰지 않는다(2026-11-28 UWIN-MCP 오탐)
        r = _check(name, "mcpServers", "", vals, targets, extra=_strings(entry.get("env") or {}))
        if r:
            found.append(r)

    base = Path(claude_config).parent
    for sf in sorted((base / "Claude Extensions Settings").glob("*.json")):
        ext_id = sf.stem
        try:
            st = json.loads(sf.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not st.get("isEnabled", False):
            continue
        try:
            man = json.loads((base / "Claude Extensions" / ext_id / "manifest.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            man = {}
        name = man.get("name") or ext_id
        ident = " ".join([ext_id] + [t.get("name", "") for t in man.get("tools", []) or [] if isinstance(t, dict)])
        r = _check(name, "extension", ident, _strings(st.get("userConfig") or {}), targets)
        if r:
            found.append(r)
    return sorted(found, key=lambda f: f["level"] != "high")
