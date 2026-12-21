"""테스트 공통: 메모리 키체인, 임시 작업 폴더, 합성 데이터."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import keyring
import pytest
from keyring.backend import KeyringBackend

from pseudonymizer.config import PROJECT_ROOT, Config
from pseudonymizer.keys import load_keys
from pseudonymizer.service import Service

_spec = importlib.util.spec_from_file_location("make_fake_roster", PROJECT_ROOT / "fixtures" / "make_fake_roster.py")
fake = importlib.util.module_from_spec(_spec)
sys.modules["make_fake_roster"] = fake
_spec.loader.exec_module(fake)


_spec2 = importlib.util.spec_from_file_location("make_fake_docs", PROJECT_ROOT / "fixtures" / "make_fake_docs.py")
fake_docs = importlib.util.module_from_spec(_spec2)
sys.modules["make_fake_docs"] = fake_docs
_spec2.loader.exec_module(fake_docs)


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.store: dict[tuple[str, str], str] = {}

    def get_password(self, service, username):
        return self.store.get((service, username))

    def set_password(self, service, username, password):
        self.store[(service, username)] = password

    def delete_password(self, service, username):
        self.store.pop((service, username), None)


@pytest.fixture(autouse=True)
def no_auto_open(monkeypatch):
    """테스트(stdio 서버 시험 포함) 중 설정 창이 브라우저로 뜨지 않게 한다."""
    monkeypatch.setenv("PSEUDO_NO_AUTO_OPEN", "1")


@pytest.fixture(autouse=True)
def memory_keyring():
    old = keyring.get_keyring()
    kr = MemoryKeyring()
    keyring.set_keyring(kr)
    yield kr
    keyring.set_keyring(old)


@pytest.fixture
def cfg(tmp_path, monkeypatch) -> Config:
    ws = tmp_path / "workspace"
    monkeypatch.setenv("PSEUDO_WORKSPACE", str(ws))
    monkeypatch.delenv("PSEUDO_ROOT", raising=False)
    monkeypatch.setenv("PSEUDO_POLICY", str(PROJECT_ROOT / "policy.yaml"))
    c = Config.from_env()
    c.ensure_dirs()
    return c


@pytest.fixture
def data(cfg):
    return fake.generate(cfg.root, seed=7)


@pytest.fixture
def docs(cfg, data):
    return fake_docs.generate(cfg.root, data["people"])


@pytest.fixture
def svc(cfg, data) -> Service:
    s = Service(cfg, keys=load_keys(create=True), actor="mcp")
    yield s
    s.close()


def fid(svc: Service, name: str) -> str:
    for f, rel, _ in svc.files_local():
        if rel == name:
            return f
    raise KeyError(name)


def secrets_of(people) -> list[str]:
    """응답에 나오면 안 되는 합성 실값 목록(여러 표기 포함)."""
    out = []
    for p in people:
        out += [p.name, p.rrn, p.rrn.replace("-", ""), p.phone, p.phone.replace("-", ""), p.account]
    return out
