"""실제 stdio MCP 연결로 도구 3개를 호출해 본다(서버 프로세스는 메모리 키체인 사용)."""

from __future__ import annotations

import json
import os
import sys

import anyio

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from conftest import secrets_of

BOOT = """
import keyring
from keyring.backend import KeyringBackend
class M(KeyringBackend):
    priority = 1
    def __init__(self): super().__init__(); self.s = {}
    def get_password(self, a, b): return self.s.get((a, b))
    def set_password(self, a, b, p): self.s[(a, b)] = p
    def delete_password(self, a, b): self.s.pop((a, b), None)
keyring.set_keyring(M())
from pseudonymizer.keys import load_keys
load_keys(create=True)
from pseudonymizer.mcp_server import main
main()
"""


def test_stdio_roundtrip(cfg, data):
    env = {**os.environ, "PSEUDO_WORKSPACE": str(cfg.workspace), "PSEUDO_POLICY": str(cfg.policy_path)}
    params = StdioServerParameters(command=sys.executable, args=["-c", BOOT], env=env)
    texts: list[str] = []

    async def run():
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                assert names == {"list_files", "read_file", "search", "apply_edits", "create_file",
                                 "move_file", "set_tags", "list_changes", "open_settings_window"}  # 실명 조회 도구 없음
                lf = (await s.call_tool("list_files", {})).content[0].text
                texts.append(lf)
                files = json.loads(lf)["files"]
                roster = next(f for f in files if f["name"] == "사대보험_명부.xlsx")
                rf = (await s.call_tool("read_file", {"file_id": roster["file_id"]})).content[0].text
                texts.append(rf)
                tok = json.loads(rf)["rows"][0]["A"]
                ae = (await s.call_tool("apply_edits", {"file_id": roster["file_id"],
                                                        "edits": [{"cell": "J2", "value": f"{tok} 확인"}]})).content[0].text
                texts.append(ae)
                bad = (await s.call_tool("apply_edits", {"file_id": roster["file_id"],
                                                         "edits": [{"cell": "J2", "value": "⟦이름_ffffff⟧"}]})).content[0].text
                texts.append(bad)

    anyio.run(run)
    blob = "\n".join(texts)
    assert [x for x in secrets_of(data["people"]) if x in blob] == []
    assert json.loads(texts[2])["saved"] == 1
    assert "거부" in json.loads(texts[3])["error"]
    assert str(cfg.workspace) not in blob  # 실제 경로도 나가지 않음
