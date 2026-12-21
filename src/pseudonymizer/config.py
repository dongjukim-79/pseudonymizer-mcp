"""경로 설정. 환경변수로 덮어쓸 수 있다.

- PSEUDO_WORKSPACE: 작업 폴더(기본: 프로젝트 루트/workspace)
- PSEUDO_ROOT: 원본 폴더(기본: workspace/originals)
- PSEUDO_POLICY: 정책 파일(기본: 프로젝트 루트/policy.yaml)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def is_bundle() -> bool:
    """Claude Desktop 확장(.mcpb)으로 설치돼 실행 중인가.

    Desktop은 확장을 `<Claude 설정 폴더>/Claude Extensions/<확장 ID>/`에 푼다. 예전에는 `.git`이 없으면 번들로 봤지만,
    GitHub에서 ZIP으로 받은 소스도 `.git`이 없어 번들로 잘못 판정됐다(2026-12-21 공개 준비 때 발견).
    """
    return _in_extensions_dir(PROJECT_ROOT)


def _in_extensions_dir(root: Path) -> bool:
    return (root / "manifest.json").exists() and root.parent.name == "Claude Extensions"


@dataclass(frozen=True)
class Config:
    workspace: Path
    root: Path
    policy_path: Path

    @property
    def outputs(self) -> Path:
        return self.workspace / "outputs"

    @property
    def backups(self) -> Path:
        return self.workspace / "backups"

    @property
    def vault_path(self) -> Path:
        return self.workspace / "vault" / "vault.sqlite"

    @property
    def settings_path(self) -> Path:
        return self.workspace / "settings.json"

    @property
    def audit_path(self) -> Path:
        return self.workspace / "logs" / "audit.jsonl"

    def ensure_dirs(self) -> None:
        for p in (self.root, self.outputs, self.backups, self.vault_path.parent, self.audit_path.parent):
            p.mkdir(parents=True, exist_ok=True)
        # 매핑표·로그 폴더는 본인만 접근
        for p in (self.vault_path.parent, self.audit_path.parent, self.backups):
            os.chmod(p, 0o700)

    @classmethod
    def from_env(cls) -> "Config":
        if "PSEUDO_WORKSPACE" not in os.environ and is_bundle():
            # .mcpb 확장으로 설치된 경우 기본 작업 폴더가 확장 설치 폴더 안이 되어,
            # 확장을 업데이트·삭제할 때 매핑표가 사라진다. 반드시 바깥 폴더를 받는다.
            raise RuntimeError("확장 설정에서 '작업 폴더'를 지정해야 합니다(PSEUDO_WORKSPACE 없음)")
        ws = Path(os.environ.get("PSEUDO_WORKSPACE", PROJECT_ROOT / "workspace")).expanduser().resolve()
        root = Path(os.environ.get("PSEUDO_ROOT", ws / "originals")).expanduser().resolve()
        policy = Path(os.environ.get("PSEUDO_POLICY", PROJECT_ROOT / "policy.yaml")).expanduser().resolve()
        return cls(workspace=ws, root=root, policy_path=policy)
