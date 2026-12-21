"""비밀키 관리. HMAC 키와 Fernet 암호화 키를 OS 키체인(keyring)에 둔다.

키를 잃으면 매핑표를 복원할 수 없다. `pseudo backup-keys`로 백업해 둔다.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

import keyring
from cryptography.fernet import Fernet

SERVICE = "pseudonymizer"
HMAC_USER = "hmac_key"
FERNET_USER = "fernet_key"


class KeyError_(RuntimeError):
    """키가 없거나 매핑표와 맞지 않을 때."""


@dataclass(frozen=True)
class Keys:
    hmac_key: bytes
    fernet_key: bytes

    def hmac_hex(self, msg: str) -> str:
        return hmac.new(self.hmac_key, msg.encode("utf-8"), hashlib.sha256).hexdigest()

    @property
    def fernet(self) -> Fernet:
        return Fernet(self.fernet_key)

    def fingerprint(self) -> str:
        """매핑표가 어떤 키로 만들어졌는지 확인하는 지문(키 자체는 노출하지 않음)."""
        a = self.hmac_hex("pseudonymizer:fingerprint")[:16]
        b = hashlib.sha256(b"fp:" + self.fernet_key).hexdigest()[:16]
        return f"{a}{b}"


def load_keys(create: bool = False) -> Keys:
    h = keyring.get_password(SERVICE, HMAC_USER)
    f = keyring.get_password(SERVICE, FERNET_USER)
    if h is None or f is None:
        if not create:
            raise KeyError_("키체인에 가명화 키가 없습니다. 매핑표가 이미 있다면 새 키로는 열 수 없으니 "
                            "백업해 둔 키를 `pseudo restore-keys <파일>`로 되살리거나 처음이면 `pseudo init`을 실행하세요.")
        if h is None:
            h = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
            keyring.set_password(SERVICE, HMAC_USER, h)
        if f is None:
            f = Fernet.generate_key().decode()
            keyring.set_password(SERVICE, FERNET_USER, f)
    return Keys(hmac_key=base64.urlsafe_b64decode(h), fernet_key=f.encode())


def backup_keys(path: Path) -> None:
    keys = load_keys()
    data = {
        "service": SERVICE,
        "hmac_key": base64.urlsafe_b64encode(keys.hmac_key).decode(),
        "fernet_key": keys.fernet_key.decode(),
        "fingerprint": keys.fingerprint(),
    }
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fp:
        json.dump(data, fp)


def restore_keys(path: Path, overwrite: bool = False) -> Keys:
    data = json.loads(Path(path).read_text())
    if not overwrite and keyring.get_password(SERVICE, HMAC_USER) is not None:
        raise KeyError_("키체인에 이미 키가 있습니다. 덮어쓰려면 --force를 붙이세요.")
    keyring.set_password(SERVICE, HMAC_USER, data["hmac_key"])
    keyring.set_password(SERVICE, FERNET_USER, data["fernet_key"])
    return load_keys()
