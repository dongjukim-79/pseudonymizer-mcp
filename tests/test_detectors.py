from datetime import date

from pseudonymizer.derive import age_at, gender, rrn_checksum_ok
from pseudonymizer.detectors import detect, luhn_ok
from pseudonymizer.tokenizer import broken_token_fragments, find_tokens


def types(s):
    return [h.type for h in detect(s)]


def test_rrn_with_and_without_hyphen():
    assert types("900101-1234567") == ["주민"]
    assert types("9001011234567") == ["주민"]
    assert types("991332-1234567") != ["주민"]  # 13월은 주민번호 아님


def test_phone_email_card_account():
    assert types("010-1234-5678") == ["전화"]
    assert types("01012345678") == ["전화"]
    assert types("02-123-4567") == ["전화"]
    assert types("x.y@ulsan.ac.kr") == ["이메일"]
    assert luhn_ok("4111111111111111")
    assert types("4111-1111-1111-1111") == ["카드"]
    assert types("110-123-456789") == ["계좌"]


def test_no_false_positive_on_common_values():
    for s in ["2026-11-27", "3412350", "공과대학", "2015년", "팀장"]:
        assert detect(s) == [], s


def test_mixed_text():
    t = detect("연락처 010-2222-3333 로 변경, 주민 8501012345678")
    assert [h.type for h in t] == ["전화", "주민"]


def test_derive_age_gender():
    assert gender("850315-1000000") == "남"
    assert gender("850315-2000000") == "여"
    assert gender("050315-3000000") == "남"
    assert gender("050315-4000000") == "여"
    ref = date(2026, 12, 31)
    assert age_at("850315-1000000", ref) == 41
    assert age_at("861231-1000000", ref) == 40   # 기준일이 생일 당일
    assert age_at("870101-2000000", date(2026, 12, 31)) == 39
    assert age_at("050315-3000000", ref) == 21


def test_fake_rrn_checksum_is_wrong():
    import random
    from make_fake_roster import fake_rrn
    rng = random.Random(1)
    for _ in range(200):
        r = fake_rrn(rng, date(1980, 5, 5), True)
        assert not rrn_checksum_ok(r)
        assert types(r) == ["주민"]  # 체크섬이 틀려도 형식이 맞으면 탐지


def test_broken_tokens():
    assert find_tokens("⟦이름_7f3a9c⟧ 팀장")[0][1] == "이름"
    assert broken_token_fragments("⟦이름_7f3a9c⟧") == []
    assert broken_token_fragments("⟦이름_7f3a9⟧")
    assert broken_token_fragments("[이름_7f3a9c]")
    assert broken_token_fragments("⟦이름_7f3a9c")
