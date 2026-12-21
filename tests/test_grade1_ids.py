"""1등급 빈틈 메우기: 여권번호·운전면허번호·비밀번호(인증정보).

CLAUDE.md 절대 규칙 3은 이들을 늘 토큰화한다고 정했지만 탐지기와 열 규칙이 없었다
(2026-11-29 소개 영상 대본 검토에서 발견). 값은 모두 지어낸 형식 예시다.
"""

from __future__ import annotations

import json

import openpyxl
import pytest

from pseudonymizer.detectors import detect
from pseudonymizer.guard import GuardError, check

from conftest import fid

PASSPORT, PASSPORT_NEW = "M00012345", "M001A2345"
LICENSE, LICENSE_REGION = "11-00-000012-34", "서울 00-000012-34"
SECRET = "Qw!0000x"


def types(s):
    return [h.type for h in detect(s)]


@pytest.mark.parametrize("text,kind", [
    (PASSPORT, "여권"), (PASSPORT_NEW, "여권"), (f"여권 {PASSPORT} 만료", "여권"),
    (LICENSE, "면허"), (LICENSE_REGION, "면허"),
    (f"비밀번호: {SECRET}", "비밀"), (f"PW={SECRET}", "비밀"), (f"인증번호 : 004512", "비밀"),
])
def test_detect_new_grade1(text, kind):
    assert types(text) == [kind], text


@pytest.mark.parametrize("text", [
    "비밀번호는 아예 입력하지 마세요", "비밀번호 변경 안내", "M2 맥북", "S10", "M1234",
    "2026-11-27", "공과대학", "팀장",
])
def test_no_false_positive(text):
    assert detect(text) == [], text


def test_existing_kinds_unchanged():
    assert types("110-123-456789") == ["계좌"]       # 3-3-6 묶음은 면허가 아니라 계좌
    assert types("010-1234-5678") == ["전화"]


def test_guard_blocks_new_kinds(svc):
    for s in (PASSPORT, LICENSE, f"비밀번호: {SECRET}"):
        with pytest.raises(GuardError):
            check(f"응답 {s}", svc.vault)


def test_columns_tokenized_or_dropped(svc, cfg):
    p = cfg.root / "출장자_명단.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["성명", "여권번호", "운전면허번호", "비밀번호", "비고"])
    ws.append(["가나다", PASSPORT, LICENSE, SECRET, f"임시 PW={SECRET}"])
    wb.save(p)
    out = svc.read_file(fid(svc, "출장자_명단.xlsx"))
    for v in (PASSPORT, LICENSE, SECRET):
        assert v not in out
    row = json.loads(out)["rows"][0]
    assert str(row["B"]).startswith("⟦여권_") and str(row["C"]).startswith("⟦면허_")
    assert "D" not in row or row["D"] in (None, "")   # 비밀번호 열은 아예 보내지 않는다
    assert "⟦비밀_" in str(row["E"])
