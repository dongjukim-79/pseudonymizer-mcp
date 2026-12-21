"""가명화 MCP 서버 (stdio).

도구 응답은 모두 Service.respond()의 출력 가드를 통과한 JSON 문자열이다.
실명 조회 도구는 만들지 않는다(절대 규칙 1). 원본을 바꾸는 도구는 모두 승인 대기열에 넣기만 한다(절대 규칙 2).
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from typing import Annotated, Any

from pydantic import Field

from mcp.server.mcpserver import MCPServer

from .config import Config
from .guard import GuardError
from .keys import KeyError_
from .service import Service, ToolError

log = logging.getLogger("pseudonymizer")

INSTRUCTIONS = """\
이 서버는 개인정보를 가명화한 뒤에만 파일 내용을 보여준다.
- ⟦이름_7f3a9c⟧ 같은 토큰은 실명을 가린 값이다. 실명을 추측하거나 요청하지 말고, 수정·작성할 때도 토큰을 그대로 쓴다.
- 새로운 토큰을 지어내지 않는다(매핑표에 없는 토큰은 거부된다).
- 이 서버의 파일을 다른 도구(파일 읽기·문서 변환·PDF·브라우저 등)로 열지 않는다. 그러면 가명화 없이 원본이 그대로 전달된다.
- 수정·생성·이동·태그는 모두 승인 대기열에 들어갈 뿐이다. 원본 반영은 사용자가 로컬 설정 창에서 승인한다.
  사용자가 승인·검토하려 하면 open_settings_window로 창을 열어 준다.
- 변경이 승인됐는지·대기 중인지는 기억으로 말하지 말고 list_changes로 확인한 뒤 답한다(사용자가 설정 창에서 이미 처리했을 수 있다).
- status가 pending/changed인 문서는 사용자가 설정 창에서 검토·공개해야 읽을 수 있다. 그렇게 안내한다.
- 사용자가 실명을 알고 싶어 하면 open_settings_window로 로컬 설정 창(「조회」)을 열어 준다. Claude Desktop 확장 사용자에게는 `pseudo` 명령이 없으니 명령어를 안내하지 않는다.
"""

_service: Service | None = None


def service() -> Service:
    global _service
    if _service is None:
        _service = Service(Config.from_env(), actor="mcp")
    return _service


def _call(method: str, *args, **kwargs) -> str:
    """service() 생성(키·매핑표 열기)에서 난 오류도 도구 오류로 돌려주도록, 서비스를 _safe 안에서 만든다."""
    return _safe(lambda: getattr(service(), method)(*args, **kwargs), tool=method)


def _safe(fn, *args, tool: str | None = None, **kwargs) -> str:
    try:
        return fn(*args, **kwargs)
    except ToolError as e:
        svc = service()
        if not e.logged:  # 거부도 어느 도구였는지와 함께 한 번만 남긴다(값은 남기지 않는다)
            svc.audit.log(svc.actor, tool or "unknown", status="rejected", reason="invalid")
        return svc.respond("error", {"error": str(e)}, audit=False)
    except KeyError_ as e:  # 문구에 경로·값이 없다(keys.py)
        log.error("키 오류: %s", e)
        return json.dumps({"error": f"가명화 키 문제로 시작하지 못했습니다. {e}"}, ensure_ascii=False)
    except GuardError:
        return '{"error": "응답에 개인정보로 보이는 값이 있어 출력 가드가 막았습니다. 사용자가 로컬 감사 로그를 확인해야 합니다."}'
    except Exception:  # 예외 문구에 실제 경로·값이 들어갈 수 있어 내보내지 않는다
        log.exception("도구 실행 중 오류")
        return '{"error": "내부 오류가 났습니다. 사용자가 로컬 로그(stderr)를 확인해야 합니다."}'


# ── 설정 창 자동 열기(2026-11-30) ──
# 서버는 Claude Desktop을 켤 때마다 뜨므로 매번 열지 않는다: 처음 확인 전 한 번, 승인 대기가 생겼을 때(2분에 한 번까지).
# PSEUDO_NO_AUTO_OPEN=1이면 열지 않는다(자동 테스트·stdio 시험).
AUTO_GAP = 120.0
_last_auto = 0.0
QUEUED = ("apply_edits", "create_file", "move_file", "set_tags")


def _open(config, path: str = "/") -> None:
    from .ui import open_embedded

    open_embedded(config, path=path)


def _auto_off() -> bool:
    return os.environ.get("PSEUDO_NO_AUTO_OPEN", "") not in ("", "0")


def first_run_open() -> None:
    """처음 확인(「확인 완료」) 전이면 설정 창의 처음 확인 화면을 연다. 실패해도 서버는 그대로 뜬다."""
    if _auto_off():
        return
    try:
        svc = service()
        if not svc.settings.data.get("onboarded"):
            _open(svc.config, "/welcome")
    except Exception:  # 키·폴더 문제는 도구를 부를 때 안내한다
        log.warning("처음 확인 화면을 열지 못했습니다", exc_info=False)


def _queued(method: str, *args) -> str:
    """승인 대기열에 넣는 도구. 대기가 생기면 승인 화면을 연다(꺼 둘 수 있고, 2분에 한 번까지)."""
    global _last_auto
    out = _call(method, *args)
    if _auto_off():
        return out
    try:
        ok = "change_id" in json.loads(out)
        svc = service()
        if ok and svc.settings.data.get("auto_open_approvals", True) and time.monotonic() - _last_auto >= AUTO_GAP:
            _last_auto = time.monotonic()
            _open(svc.config, "/changes")
    except Exception:
        log.warning("승인 화면을 열지 못했습니다", exc_info=False)
    return out


def _open_settings() -> str:
    from .ui import open_embedded

    svc = service()
    svc._gate()
    open_embedded(svc.config)  # URL(비밀값 포함)은 응답에 넣지 않는다
    pend = sum(1 for m in svc.changes_local() if m["status"] == "pending")
    return svc.respond("open_settings_window", {"opened": True, "pending_changes": pend,
                                                "note": "사용자 PC에 설정 창을 열었습니다. 승인·검토는 사용자가 그 창에서 직접 합니다."})


FileId = Annotated[str, Field(description="list_files의 file_id")]
Sheet = Annotated[str | int | None, Field(description="시트 번호(0부터) 또는 응답의 시트 이름. 문서는 무시")]


def build() -> MCPServer:
    mcp = MCPServer("pseudonymizer", instructions=INSTRUCTIONS)

    @mcp.tool(structured_output=False)
    def list_files() -> str:
        """작업 폴더의 파일·폴더 목록(xlsx·csv·docx·hwpx·pdf·txt·md). 파일명 속 개인정보도 토큰으로 가려져 있다.
        status: auto(표)·published(공개된 문서)는 읽을 수 있고, pending·changed는 사용자 검토가 필요하다."""
        return _call("list_files")

    @mcp.tool(structured_output=False)
    def read_file(
        file_id: FileId,
        sheet: Sheet = None,
        start_row: Annotated[int | None, Field(description="표: 시작 행 / 문서: 시작 문단 번호")] = None,
        end_row: Annotated[int | None, Field(description="표: 끝 행(최대 500행) / 문서: 끝 문단(최대 300문단)")] = None,
    ) -> str:
        """가명화된 내용. 표는 {"row": 행번호, "A": 값, ...}(셀 주소 = 열 문자+행번호), 문서는 {"n": 문단번호, "text": ...}.
        민감정보 열은 blocked_columns에 이름만 나온다."""
        return _call("read_file", file_id, sheet, start_row, end_row)

    @mcp.tool(structured_output=False)
    def search(
        query: Annotated[str, Field(description="검색어(공백으로 나누면 모두 포함하는 곳). 토큰을 넣어 특정 인물을 찾을 수 있다")],
        limit: Annotated[int, Field(description="최대 결과 수(기본 20, 최대 100)")] = 20,
    ) -> str:
        """공개된 모든 파일에서 가명화된 내용을 검색한다. 결과는 파일·위치(시트!행 또는 문단)·가명화된 발췌."""
        return _call("search", query, limit)

    @mcp.tool(structured_output=False)
    def apply_edits(
        file_id: FileId,
        edits: Annotated[list[dict], Field(description='수정안 목록: [{"cell": "F3", "value": "팀장"}, ...]. 값에 토큰을 넣을 수 있다.')],
        sheet: Sheet = None,
    ) -> str:
        """xlsx·csv 셀 수정안을 검증·복원해 사본을 만들고 승인 대기열에 넣는다. 원본은 바뀌지 않는다.
        하나라도 잘못된 토큰이 있으면 전부 거부한다."""
        return _queued("apply_edits", file_id, edits, sheet)

    @mcp.tool(structured_output=False)
    def create_file(
        name: Annotated[str, Field(description="파일 이름(확장자 생략 가능). 토큰을 넣을 수 있다")],
        format: Annotated[str, Field(description="md·txt·docx·csv·xlsx")],
        content: Annotated[Any, Field(description="md·txt·docx: 문자열(docx는 '# 제목' 줄이 제목). csv·xlsx: 행 목록 [[...], [...]]")],
        folder: Annotated[str | None, Field(description="list_files의 folders 중 하나(생략하면 최상위)")] = None,
    ) -> str:
        """새 문서를 만들어 승인 대기열에 넣는다. 내용 속 토큰은 로컬에서 실명으로 복원된다."""
        return _queued("create_file", folder, name, format, content)

    @mcp.tool(structured_output=False)
    def move_file(
        file_id: FileId,
        folder: Annotated[str | None, Field(description="옮길 폴더(list_files의 folders 중 하나, 최상위는 빈 문자열)")] = None,
        new_name: Annotated[str | None, Field(description="새 파일 이름(토큰 가능, 확장자는 유지)")] = None,
    ) -> str:
        """파일 이동·이름 변경을 승인 대기열에 넣는다."""
        return _queued("move_file", file_id, folder, new_name)

    @mcp.tool(structured_output=False)
    def set_tags(
        file_id: FileId,
        tags: Annotated[list[str], Field(description="붙일 Finder 태그 전체 목록(기존 태그를 대체). 빈 목록이면 모두 지움")],
    ) -> str:
        """macOS Finder 태그 변경을 승인 대기열에 넣는다(Windows에서는 쓸 수 없다)."""
        return _queued("set_tags", file_id, tags)

    @mcp.tool(structured_output=False)
    def open_settings_window() -> str:
        """사용자 PC에 로컬 설정 창(검토·공개, 승인 대기, AI 제외, 실명 조회)을 연다.
        사용자가 변경을 승인하거나 문서를 검토해야 할 때 부른다. 창 주소와 실명은 AI에 전달되지 않는다."""
        return _safe(_open_settings, tool="open_settings_window")

    @mcp.tool(structured_output=False)
    def list_changes(limit: Annotated[int, Field(description="최근 몇 건(기본 20)")] = 20) -> str:
        """AI가 요청한 변경의 상태(pending 대기·approved 승인·rejected 거절)."""
        return _call("list_changes", limit)

    return mcp


def main() -> None:
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    t = threading.Timer(2.0, first_run_open)  # 연결이 먼저 되도록 잠깐 뒤에
    t.daemon = True
    t.start()
    build().run("stdio")


if __name__ == "__main__":
    main()
