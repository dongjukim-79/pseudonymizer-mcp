"""ko-pii 연동: 자유 서술 속 새 이름·주소 토큰화, 짧은 낱말 오탐 방지, auto 값의 전역 오염 방지."""

import json

import pytest

from pseudonymizer import guard, namedetect

pytestmark = pytest.mark.skipif(not namedetect.available(), reason="ko-pii 미설치")


def test_free_text_names_and_address(svc):
    t = svc.engine.scan_text("출장자 남궁하람과 선우진 선생, 서울시 강남구 테헤란로 123에서 회의")
    assert "남궁하람" not in t and "선우진" not in t and "테헤란로" not in t
    assert t.count("⟦이름_") == 2 and "⟦주소_" in t


def test_short_word_not_name(svc):
    t = svc.engine.scan_text("한현하 팀장 확인 필요, 010-3758-1614")
    assert "확인 필요" in t and "한현하" not in t


def test_auto_names_do_not_pollute(svc):
    svc.engine.scan_text("출장자 남궁하람과 회의")
    tok = svc.vault.find_token("이름", "남궁하람")
    assert tok
    # auto 값은 전역 치환 목록·출력 가드 목록에 없다
    assert "남궁하람" not in [v for v, _ in svc.vault.known_terms()]
    guard.check(json.dumps({"x": "남궁하람"}, ensure_ascii=False), svc.vault)  # 막지 않음
    # 사람이 확인(추가)하면 전역 치환·가드 대상이 된다
    svc.add_terms(["남궁하람"])
    assert svc.engine.scan_text("남궁하람") == tok
    with pytest.raises(guard.GuardError):
        guard.check("남궁하람", svc.vault)


def test_policy_switch(svc):
    svc.policy.free_text_names = False
    assert "남궁하람" in svc.engine.scan_text("출장자 남궁하람과 회의")
