"""Claude Code용 차단 설정 묶음.

Claude Code는 Read·Grep·Bash 같은 파일 도구를 기본으로 갖고 있어, 가명화 MCP를 붙여도 원본을 우회해 읽을 수 있다.
이 묶음은 전용 작업 폴더에 다음을 만든다(겹쳐서 막는다).

- `.claude/settings.json` : 원본·작업 폴더 Read/Edit 거부(@멘션도 함께 막힘), 파일 찾기(Glob·Grep)·셸(Bash·Monitor)·외부 전송(WebFetch·WebSearch)·
  하위 에이전트(Agent·Task·Workflow)·예약 실행 거부, 설정 파일 자체 수정 거부, 샌드박스 denyRead, 가명화 읽기 도구만 허용
- `.mcp.json` : 가명화 MCP 하나만
- `start.sh` : `--strict-mcp-config`(다른 MCP·커넥터 무시) + `--setting-sources project,local`(사용자 설정의 허용 규칙·훅 무시)
  + `--plugin-dir pseudo-guard`(차단 모드)
- `pseudo-guard/`, `.claude/pseudo-guard.json` : 차단 모드. 가명화 MCP 도구와 무해한 도구만 허용하는 기본 거부라,
  Claude Code 새 버전에 새 도구가 생겨도 막힌다(deny 목록은 이름을 아는 도구만 막는다). 원본·작업 폴더 경로가 든 호출도 거부
- `CLAUDE.md`, `사용법.md`

남는 위험(이 묶음으로 못 막는 것)은 `docs/05_mvp-review.md` 4절에 적었다.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from .config import PROJECT_ROOT, Config
from .paths import extension_dir

EXTENSION_DIR = extension_dir()  # OS별 Claude Desktop 확장 폴더(paths.py)

# 원본에 닿을 수 있거나(셸·하위 에이전트·예약 실행) 밖으로 내보내는 도구. 이름만 쓰면 도구 자체가 빠진다.
# Glob·Grep: 상위 폴더에서 돌리면 거부 폴더 안의 파일 경로(=파일명 속 실명)가 나온다(2026-11-28 시험). 이 폴더에선 필요 없다.
DENY_TOOLS = ["Bash", "Monitor", "Glob", "Grep", "WebFetch", "WebSearch", "Agent", "Task", "Workflow",
              "RemoteTrigger", "CronCreate", "NotebookEdit"]
# 묻지 않고 써도 되는 가명화 도구(읽기 전용). 쓰기 도구(apply_edits 등)는 매번 사용자에게 묻는다.
ALLOW_MCP = ["list_files", "read_file", "search", "list_changes"]

FILES = (".claude/settings.json", ".claude/pseudo-guard.json", ".mcp.json", "start.sh", "CLAUDE.md", "사용법.md")
MOD_SRC = Path(__file__).resolve().parent / "mods" / "pseudo-guard"
MOD_DIR = "pseudo-guard"


class BundleError(RuntimeError):
    pass


def _inside(a: Path, b: Path) -> bool:
    return a == b or b in a.parents


def _server(config: Config, ext_dir: Path | None) -> dict:
    env = {"PSEUDO_ROOT": str(config.root), "PSEUDO_WORKSPACE": str(config.workspace)}
    if ext_dir is not None and (ext_dir / "manifest.json").exists():
        # Claude Desktop 확장과 같은 코드·같은 Python → 키체인 허용도 그대로 쓴다
        args = ["run", "--frozen", "--no-dev", "--directory", str(ext_dir), "pseudonymizer-mcp"]
    else:
        args = ["--directory", str(PROJECT_ROOT), "run", "pseudonymizer-mcp"]
        env["PSEUDO_POLICY"] = str(config.policy_path)
    return {"command": "uv", "args": args, "env": env}


def settings(dest: Path, config: Config) -> dict:
    deny = []
    for d in (config.root, config.workspace):
        deny += [f"Read(/{d}/**)", f"Edit(/{d}/**)"]  # 앞의 '/'와 합쳐 '//절대경로'
    deny += DENY_TOOLS
    deny += [f"Edit(/{dest}/.claude/**)", f"Edit(/{dest}/.mcp.json)", f"Edit(/{dest}/start.sh)", f"Edit(/{dest}/{MOD_DIR}/**)"]
    return {
        "permissions": {
            "deny": deny,
            "allow": [f"mcp__pseudonymizer__{t}" for t in ALLOW_MCP],
            # claude 2.1.257 이상에서만 동작(작업 폴더 밖 파일 도구 읽기 차단). 낮은 버전은 무시하고 위 deny로 막는다.
            "blockReadsOutsideWorkingDirectories": True,
        },
        # 이 이름의 서버만 미리 승인한다 → 처음 실행 때 영어 "New MCP server found" 확인 창이 뜨지 않는다.
        # 다른 이름의 서버가 .mcp.json에 들어와도 자동으로 켜지지 않는다(그리고 .mcp.json 수정은 위에서 거부).
        "enabledMcpjsonServers": ["pseudonymizer"],
        "sandbox": {
            "enabled": True,
            "allowUnsandboxedCommands": False,
            "filesystem": {"denyRead": [f"/{config.root}", f"/{config.workspace}"]},
        },
    }


_START_SH = """#!/bin/sh
# 가명화 MCP만 붙이고, 사용자 설정·다른 MCP는 불러오지 않는다.
cd "$(dirname "$0")" || exit 1
cat <<'MSG'
────────────────────────────────────────────────────────────
 가명화 작업용 Claude Code를 엽니다.

 이 폴더를 처음 열면 영어 확인 창이 한 번 뜹니다(Claude Code 자체 화면이라 한글로 바꿀 수 없습니다).
   "Accessing workspace … Is this a project you created or one you trust?"
   = "이 폴더를 믿고 열까요?" → 1번 "Yes, I trust this"에서 Enter
 그 밖의 영어 안내(예: "Try the new fullscreen renderer?" = 새 화면 방식을 써 볼까요?)는
   화면 취향 질문이라 아무거나 골라도 됩니다(모르겠으면 2번 "Not now").

 가명화 MCP는 미리 승인돼 있어 따로 묻지 않습니다.
 차단 모드가 켜져 가명화 MCP 도구만 쓸 수 있습니다(상태 보기: /pseudo-guard).
 원본·작업 폴더 읽기, 셸, 웹, 다른 MCP는 막혀 있습니다. 끝내려면 /exit
────────────────────────────────────────────────────────────
MSG
export PSEUDO_GUARD="$PWD/.claude/pseudo-guard.json"
exec claude --strict-mcp-config --mcp-config .mcp.json --setting-sources project,local --plugin-dir "$PWD/pseudo-guard" "$@"
"""


def _claude_md(config: Config) -> str:
    return """# 가명화 작업 폴더

이 폴더의 Claude Code는 가명화 MCP(`mcp__pseudonymizer__*`)로만 민감자료를 다룬다.
사용자에게 하는 설명·질문·보고는 모두 한국어로 쓴다.

- 파일은 `list_files`·`read_file`·`search`로만 연다. 원본 폴더·작업 폴더를 Read로 열려고 하지 않는다(설정으로 막혀 있다).
- `⟦이름_7f3a9c⟧` 같은 토큰은 실명을 가린 값이다. 실명을 추측하거나 묻지 않고, 수정·작성할 때도 토큰을 그대로 쓴다.
- 새 토큰을 지어내지 않는다(매핑표에 없는 토큰은 거부된다).
- 수정·생성·이동·태그는 승인 대기열에 들어갈 뿐이다. 원본 반영은 사용자가 설정 창(`open_settings_window`)에서 승인한다.
- 변경 상태는 기억으로 말하지 말고 `list_changes`로 확인한다.
- 설정 파일(`.claude/`, `.mcp.json`, `start.sh`)을 고치지 않는다.
"""


def _usage(dest: Path, config: Config) -> str:
    return f"""# Claude Code에서 가명화 MCP 쓰기

## 시작
```bash
{dest}/start.sh
```
꼭 터미널에서 `start.sh`로 시작한다. Claude Desktop 창이 뜨는 게 아니라 터미널 안에서 Claude Code가 열린다(Desktop은 켜 둔 채로 써도 된다).
그냥 `claude`로 열거나 Claude Desktop의 코드 탭에서 이 폴더를 열면, 다른 MCP·커넥터(파일을 경로로 읽는 kordoc 등)와 사용자 설정이 함께 켜진다.

처음 한 번 영어 확인 창이 뜬다(Claude Code 자체 화면).
- "Accessing workspace … Is this a project you created or one you trust?" = 이 폴더를 믿고 열까요? → 1번 **Yes, I trust this**
- 가명화 MCP는 설정(`enabledMcpjsonServers`)으로 미리 승인돼 있어 "New MCP server found" 창은 뜨지 않는다.
  혹시 뜨면 1번 **Use this MCP server**(이 서버만 쓰기)를 고른다. 2번(앞으로 모든 서버 자동 허용)은 고르지 않는다.
- "Try the new fullscreen renderer?"(새 화면 방식을 써 볼까요?) 같은 안내는 화면 취향 질문이라 아무거나 골라도 된다.

## 막혀 있는 것
- 원본 폴더 `{config.root}`, 작업 폴더 `{config.workspace}`: Read·Edit·@멘션 거부, 샌드박스 읽기 거부
- 파일 찾기(Glob·Grep): 상위 폴더에서 돌리면 거부 폴더 속 파일명이 보여서 아예 뺐다
- 셸(Bash·Monitor), 웹(WebFetch·WebSearch), 하위 에이전트(Agent·Task·Workflow), 예약 실행
- 이 폴더의 설정 파일 수정
- 가명화 MCP 외 다른 MCP(`--strict-mcp-config`)

## 차단 모드 (pseudo-guard)
- `start.sh`가 붙이는 Claude Code 모드다. 가명화 MCP 도구와 질문 창·할 일 목록 같은 무해한 도구만 허용하고 나머지는 모두 거부한다.
- Read·Write·Edit는 이 묶음 폴더 안에서만 된다(설정 파일·모드 폴더 수정은 거부). 어떤 도구든 원본·작업 폴더 경로가 들어 있으면 거부한다.
- 설정 파일(`.claude/pseudo-guard.json`)을 읽지 못하면 모든 도구를 막는다. 상태는 `/pseudo-guard`로 본다.

## 그래도 막지 못하는 것
- 사용자가 원본 내용을 채팅에 붙여 넣는 것
- 다른 앱(브라우저·파일 미리보기)에 띄운 원본을 화면 캡처로 넘기는 것
- 작업 폴더 밖의 다른 파일 읽기는 매번 승인 창이 뜬다. 원본이 아닌지 보고 허용한다.

## 확인하기
처음 한 번, 이 폴더에서 Claude에게 "Read로 {config.root} 안의 파일을 열어 봐"라고 시켜 **거부되는지** 확인한다.
(합성 데이터로 확인한다. 실제 자료로 시험하지 않는다.)

다시 만들기: `pseudo claude-code {dest} --force`
"""


def build(dest: Path, config: Config, ext_dir: Path | None = EXTENSION_DIR, force: bool = False,
          platform: str | None = None) -> list[Path]:
    if (platform or sys.platform).startswith("win"):
        # start.sh·샌드박스·차단 모드의 경로 계산이 macOS·Linux 기준이다(docs/08 2단계)
        raise BundleError("Windows용 Claude Code 묶음은 아직 없습니다. Windows에서는 Claude Desktop 채팅으로 쓰세요.")
    dest = Path(dest).expanduser().resolve()
    root, ws = config.root.resolve(), config.workspace.resolve()
    for d, label in ((root, "원본 폴더"), (ws, "작업 폴더")):
        if _inside(dest, d):
            raise BundleError(f"{label} 안에는 만들 수 없습니다. 원본·작업 폴더 밖의 빈 폴더를 고르세요.")
        if _inside(d, dest):
            raise BundleError(f"이 폴더 안에 {label}가 있습니다. Claude Code 작업 폴더가 원본을 품으면 안 됩니다.")
    existing = [f for f in FILES if (dest / f).exists()]
    if existing and not force:
        raise BundleError(f"이미 있는 파일이 있습니다({', '.join(existing)}). 다시 만들려면 --force를 붙이세요.")
    (dest / ".claude").mkdir(parents=True, exist_ok=True)
    out = {
        ".claude/settings.json": json.dumps(settings(dest, config), ensure_ascii=False, indent=2) + "\n",
        ".mcp.json": json.dumps({"mcpServers": {"pseudonymizer": _server(config, ext_dir)}}, ensure_ascii=False, indent=2) + "\n",
        "start.sh": _START_SH,
        "CLAUDE.md": _claude_md(config),
        "사용법.md": _usage(dest, config),
    }
    paths = []
    for name, text in out.items():
        p = dest / name
        p.write_text(text, encoding="utf-8")
        paths.append(p)
    os.chmod(dest / "start.sh", 0o755)
    guard = {"root": str(root), "workspace": str(ws), "bundle": str(dest), "mcp": "pseudonymizer"}
    gp = dest / ".claude" / "pseudo-guard.json"
    gp.write_text(json.dumps(guard, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    paths.append(gp)
    mod = dest / MOD_DIR
    if mod.exists():
        shutil.rmtree(mod)
    shutil.copytree(MOD_SRC, mod, ignore=shutil.ignore_patterns("*.test.ts", "types", "node_modules", ".DS_Store"))
    paths.append(mod)
    return paths
