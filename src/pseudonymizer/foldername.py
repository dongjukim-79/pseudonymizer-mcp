"""원본·작업 폴더 경로의 폴더 이름 점검(설정 창 안내용).

가명화 MCP는 원본 폴더의 실제 경로를 Claude에 보내지 않는다. 그러나 Claude Desktop 기본 도구("컴퓨터 상태 확인")는
홈 폴더 바로 아래 폴더 이름 목록을 Claude에 보내고(2026-11-28 시연), 다른 도구·화면 캡처로도 경로가 드러날 수 있다.
그래서 홈 폴더 아래 경로의 폴더 이름마다 사람 이름·번호·매핑표의 실제 값이 들어 있는지 본다.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping

from .detectors import detect, guess_name_segments
from .namedetect import available as ko_pii_available
from .namedetect import detect_ko_pii
from .vault import Vault

# 성으로 시작하는 세 글자지만 흔한 행정 낱말(폴더 이름에 자주 쓰여 오탐이 많다)
_COMMON = {"연락처", "기획처", "총무처", "학생처", "교무처", "사무처", "연구처", "기획팀", "총무팀", "인사팀", "회계팀",
           "전산실", "자료실", "공문서", "계획서", "결과서", "보고서", "신청서", "명세서", "정산서", "증명서", "지출서",
           "기안문", "공지문", "안내문", "경영대", "인문대", "공과대", "자연대", "사범대", "의과대", "음악대", "미술대",
           "전체본", "최종본", "수정본", "원본들", "임시본", "백업본", "장학금", "등록금", "연구비", "인건비"}

_KIND = {"주민": "주민·외국인등록번호", "외국인": "주민·외국인등록번호", "전화": "전화번호", "이메일": "이메일",
         "계좌": "계좌번호", "카드": "카드번호", "사업자": "사업자등록번호"}


def _components(path: Path, home: Path) -> list[str]:
    path, home = Path(path).expanduser().resolve(), Path(home).expanduser().resolve()
    try:
        parts = path.relative_to(home).parts      # 홈 폴더 이름 자체(계정 이름)는 점검하지 않는다
    except ValueError:
        parts = path.parts[1:]
    return [p for p in parts if p]


def _why(comp: str, vault: Vault | None) -> str | None:
    hits = detect(comp)
    if hits:
        kinds = sorted({_KIND.get(h.type, h.type) for h in hits})
        return f"{'·'.join(kinds)}처럼 보이는 값이 있습니다"
    if vault is not None:
        for _t, v in vault.values():
            if len(v) >= 2 and v in comp:
                return "매핑표에 있는 실제 값(이름 등)이 들어 있습니다"
    # ko-pii는 문맥 없이 홀로 쓴 이름(폴더 이름)을 잘 못 잡아, '성+두 글자' 규칙을 함께 쓴다(안전 우선, 오탐 허용)
    if ko_pii_available() and any(h.type == "이름" for h in detect_ko_pii(comp)):
        return "사람 이름일 수 있습니다"
    if any(seg not in _COMMON for _s, _e, seg in guess_name_segments(comp)):
        return "사람 이름일 수 있습니다(성으로 시작하는 세 글자). 이름이 아니면 무시해도 됩니다"
    return None


def check_path(path: Path, vault: Vault | None = None, home: Path | None = None) -> list[dict]:
    out = []
    for comp in _components(path, home or Path.home()):
        why = _why(comp, vault)
        if why:
            out.append({"component": comp, "why": why})
    return out


# ── 클라우드 동기화 폴더(2026-11-30) ──
# 원본·작업 폴더가 동기화 폴더 안이면 가명화와 상관없이 원본·매핑표 파일이 통째로 클라우드에 올라간다.
# Windows는 바탕화면·문서를 OneDrive로 옮기는 경우가 많고, macOS도 「데스크탑 및 문서 폴더」를 iCloud로 동기화할 수 있다.
_SYNC_NAMES = (("onedrive", "OneDrive"), ("dropbox", "Dropbox"), ("google drive", "Google Drive"),
               ("googledrive", "Google Drive"), ("icloud", "iCloud Drive"), ("box sync", "Box"), ("네이버 mybox", "네이버 MYBOX"),
               ("mybox", "네이버 MYBOX"))
_ONEDRIVE_ENV = ("OneDrive", "OneDriveCommercial", "OneDriveConsumer")


def _under(p: Path, d: Path) -> bool:
    return p == d or d in p.parents


def sync_warnings(path: Path, home: Path | None = None, env: Mapping[str, str] | None = None) -> list[str]:
    """동기화 폴더 안이면 이유를 돌려준다(빈 목록 = 문제 없음)."""
    home = Path(home) if home is not None else Path.home()
    env = os.environ if env is None else env
    p = Path(path).expanduser().absolute()
    for k in _ONEDRIVE_ENV:  # Windows: OneDrive가 실제로 쓰는 폴더(이름이 「회사 이름」인 경우도 있다)
        v = env.get(k)
        if v and _under(p, Path(v).expanduser().absolute()):
            return [f"OneDrive 동기화 폴더({v}) 안에 있습니다"]
    parts = [x.lower() for x in p.parts]
    if "cloudstorage" in parts:  # macOS: Google Drive·OneDrive·Dropbox 앱이 쓰는 곳
        return ["클라우드 저장소 동기화 폴더(Library/CloudStorage: Google Drive·OneDrive·Dropbox 등) 안에 있습니다"]
    for low, label in _SYNC_NAMES:
        if any(x == low or x.startswith(low + " ") or x.startswith(low + "-") for x in parts):
            return [f"{label} 동기화 폴더 안에 있습니다"]
    if "mobile documents" in parts:
        return ["iCloud Drive 동기화 폴더 안에 있습니다"]
    cloud_docs = home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    for name, label in (("Desktop", "데스크탑"), ("Documents", "문서")):
        if _under(p, home / name) and (cloud_docs / name).exists():
            return [f"macOS 「{label}」 폴더가 iCloud와 동기화되고 있을 수 있습니다(iCloud Drive의 「데스크탑 및 문서 폴더」)"]
    return []
