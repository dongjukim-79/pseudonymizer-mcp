"""사업자등록번호 탐지(2026-12-27, Presidio 비교에서 빠진 것으로 확인).

사업자등록번호는 XXX-XX-XXXXX 10자리, 마지막 자리가 가중치(1,3,7,1,3,7,1,3,5) 검증 숫자다.
개인사업자는 사람과 바로 이어지므로 토큰화한다(종류 `사업자`). 검증 숫자가 맞지 않는 3-2-5 묶음은 전처럼 계좌로
본다(어느 쪽이든 가려진다). 시험 값은 실제 세무서 코드가 아닌 `000`으로 시작하게 만든다.
"""

from __future__ import annotations

import json

import openpyxl
import pytest

from pseudonymizer.detectors import brn_ok, detect
from pseudonymizer.tokenizer import normalize

from conftest import fid


def make_brn(first9: str) -> str:
    """검증 숫자를 붙인 10자리(하이픈 포함) — 시험용."""
    w = (1, 3, 7, 1, 3, 7, 1, 3, 5)
    d = [int(c) for c in first9]
    s = sum(a * b for a, b in zip(d, w)) + (d[8] * 5) // 10
    c = (10 - s % 10) % 10
    x = first9 + str(c)
    return f"{x[:3]}-{x[3:5]}-{x[5:]}"


BRN = make_brn("000000012")
BAD = BRN[:-1] + str((int(BRN[-1]) + 1) % 10)   # 검증 숫자만 틀림


def types(s):
    return [h.type for h in detect(s)]


def test_checksum():
    assert brn_ok(BRN.replace("-", "")) and not brn_ok(BAD.replace("-", ""))


@pytest.mark.parametrize("text", [BRN, f"거래처 {BRN} 대표", f"사업자등록번호: {BRN.replace('-', '')}",
                                  f"사업자번호 {BRN.replace('-', '')}"])
def test_detected_as_brn(text):
    assert types(text) == ["사업자"]


def test_wrong_checksum_still_hidden_as_account():
    assert types(BAD) == ["계좌"]


def test_bare_digits_without_context_not_brn():
    assert "사업자" not in types(f"문서번호 {BRN.replace('-', '')}")


def test_same_token_with_or_without_hyphen():
    assert normalize("사업자", BRN) == normalize("사업자", BRN.replace("-", ""))


def test_column_rule_tokenizes(svc, cfg):
    p = cfg.root / "거래처.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["상호", "사업자등록번호", "비고"])
    ws.append(["가나상사", BRN.replace("-", ""), f"대표 사업자 {BRN}"])
    wb.save(p)
    out = svc.read_file(fid(svc, "거래처.xlsx"))
    assert BRN not in out and BRN.replace("-", "") not in out
    row = json.loads(out)["rows"][0]
    assert str(row["B"]).startswith("⟦사업자_") and "⟦사업자_" in str(row["C"])
    assert row["B"] in str(row["C"])   # 하이픈 유무와 상관없이 같은 토큰
