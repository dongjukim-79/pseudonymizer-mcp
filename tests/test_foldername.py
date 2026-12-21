"""원본·작업 폴더 경로의 폴더 이름 점검.

가명화 MCP는 원본 폴더 경로를 Claude에 보내지 않지만, Claude Desktop 기본 도구("컴퓨터 상태 확인")가
홈 폴더 바로 아래 폴더 이름 목록을 Claude에 보낸다(2026-11-28 시연). 폴더 이름에 사람 이름·번호가 있으면 그대로 나간다.
"""

from __future__ import annotations

from pathlib import Path

from starlette.testclient import TestClient

from pseudonymizer.foldername import check_path
from pseudonymizer.ui import UI

from conftest import fid


def test_flags_name_phone_and_known_value(svc, data, tmp_path):
    svc.read_file(fid(svc, "사대보험_명부.xlsx"), 0, 2, 51)             # 명부를 읽어 매핑표를 채운다
    real = data["people"][0].name                                     # 매핑표에 있는 실명(합성)
    home = tmp_path / "home"
    cases = {
        home / "김민수_급여" / "원본": "김민수_급여",                       # 성+두 글자 → 사람 이름일 수 있음
        home / "자료" / "010-1234-5678 연락처" / "원본": "010-1234-5678 연락처",
        home / f"{real}님 서류" / "원본": f"{real}님 서류",
    }
    for path, comp in cases.items():
        found = check_path(path, svc.vault, home=home)
        assert [f["component"] for f in found] == [comp], (path, found)
        assert found[0]["why"]
    assert check_path(home / "가명화" / "원본", svc.vault, home=home) == []
    assert check_path(home / "Dev" / "workspace", svc.vault, home=home) == []


def test_only_components_below_home(svc, tmp_path):
    home = tmp_path / "김철수"                                         # 홈 폴더 이름 자체는 점검 대상이 아님
    assert check_path(home / "가명화" / "원본", svc.vault, home=home) == []


def test_overview_shows_folder_name_guidance(svc, cfg, tmp_path):
    ui = UI(cfg, 8799, secret="s", claude_config=tmp_path / "claude" / "claude_desktop_config.json")
    c = TestClient(ui.app(), base_url="http://127.0.0.1:8799", follow_redirects=False)
    c.get("/?t=s")
    t = c.get("/").text
    assert "폴더 이름" in t and "연결된 폴더" in t              # 문제가 없어도 안내는 늘 보인다
