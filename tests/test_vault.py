import pytest

from pseudonymizer.keys import KeyError_, Keys, load_keys
from pseudonymizer.vault import Vault


def test_deterministic_and_encrypted(tmp_path):
    k = load_keys(create=True)
    v = Vault(tmp_path / "v.sqlite", k)
    t1 = v.tokenize("이름", "홍길동")
    t2 = v.tokenize("이름", " 홍길동 ")
    assert t1 == t2 and t1.startswith("⟦이름_")
    assert v.tokenize("주민", "900101-1234567") == v.tokenize("주민", "9001011234567")
    assert v.lookup(t1) == ("이름", "홍길동")
    raw = (tmp_path / "v.sqlite").read_bytes()
    assert "홍길동".encode() not in raw  # 값은 암호화돼 있다
    assert b"9001011234567" not in raw


def test_hmac_requires_key():
    a = Keys(b"a" * 32, b"x" * 44)
    b = Keys(b"b" * 32, b"x" * 44)
    assert a.hmac_hex("이름\x1f홍길동") != b.hmac_hex("이름\x1f홍길동")


def test_wrong_key_refused(tmp_path):
    from cryptography.fernet import Fernet
    k = load_keys(create=True)
    Vault(tmp_path / "v.sqlite", k).close()
    other = Keys(b"z" * 32, Fernet.generate_key())
    with pytest.raises(KeyError_):
        Vault(tmp_path / "v.sqlite", other)
