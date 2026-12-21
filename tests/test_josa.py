import pytest

from pseudonymizer.josa import fix_after, pick
from pseudonymizer.keys import load_keys
from pseudonymizer.restore import restore_text
from pseudonymizer.vault import Vault


@pytest.mark.parametrize("word,given,want", [
    ("홍길동", "는", "은"), ("김미나", "은", "는"), ("홍길동", "가", "이"), ("김미나", "이", "가"),
    ("홍길동", "를", "을"), ("김미나", "을", "를"), ("홍길동", "와", "과"), ("김미나", "과", "와"),
    ("홍길동", "로", "으로"), ("김미나", "으로", "로"), ("이수할", "으로", "로"),  # ㄹ 받침은 '로'
    ("홍길동", "야", "아"), ("김미나", "이랑", "랑"), ("ABC", "는", "는"), ("2026", "은", "은"),
])
def test_pick(word, given, want):
    assert pick(word, given) == want


def test_fix_after_boundaries():
    assert fix_after("김미나", "은 팀장") == "는 팀장"
    assert fix_after("김미나", "과의 면담") == "와의 면담"
    assert fix_after("홍길동", "로부터") == "으로부터"
    assert fix_after("김미나", "이사로 승진") == "이사로 승진"  # '이사'는 조사가 아니다
    assert fix_after("김미나", " 은") == " 은"              # 띄어 쓴 건 건드리지 않음


def test_restore_fixes_particles(tmp_path):
    v = Vault(tmp_path / "v.sqlite", load_keys(create=True))
    a, b = v.tokenize("이름", "홍길동"), v.tokenize("이름", "김미나")
    assert restore_text(f"{a}는 {b}을 만나 {a}와 {b}과의 일정을 {b}으로 정했다", v) == \
        "홍길동은 김미나를 만나 홍길동과 김미나와의 일정을 김미나로 정했다"
    assert restore_text(f"{a}{b}", v) == "홍길동김미나"
