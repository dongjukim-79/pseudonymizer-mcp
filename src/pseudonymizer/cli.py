"""로컬 CLI `pseudo`. 실값은 이 터미널에만 나온다(MCP로는 절대 나가지 않음)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import Config
from .claude_code import BundleError
from .keys import KeyError_, backup_keys, load_keys, restore_keys
from .service import Service, ToolError


def _svc() -> Service:
    return Service(Config.from_env(), actor="cli")


def cmd_init(a) -> None:
    cfg = Config.from_env()
    cfg.ensure_dirs()
    keys = load_keys(create=True)
    s = Service(cfg, keys=keys, actor="cli")
    print(f"작업 폴더: {cfg.workspace}")
    print(f"원본 폴더(PSEUDO_ROOT): {cfg.root}")
    print(f"매핑표: {cfg.vault_path} (토큰 {s.vault.count()}개)")
    print(f"키 지문: {keys.fingerprint()[:12]}…  ← 키를 잃으면 복원 불가. `pseudo backup-keys <파일>`로 백업하세요.")


def cmd_files(a) -> None:
    for fid, rel, pseudo in _svc().files_local():
        print(f"{fid}  {rel}  →  {pseudo}")


def cmd_scan(a) -> None:
    res = _svc().scan(Path(a.file), a.sheet)
    print(f"시트: {res['sheets']}  머리글 행: {res['header_row']}  데이터 행: {res['rows']}")
    print(f"{'열':<4}{'머리글':<14}{'처리':<11}{'규칙':<5}{'값 수':>6}  탐지")
    for c in res["columns"]:
        hits = ", ".join(f"{k} {v}" for k, v in c["hits"].items()) or "-"
        act = c["action"] + (f"({c['type']})" if c["type"] else "")
        print(f"{c['col']:<4}{str(c['header'])[:12]:<14}{act:<11}{'예' if c['rule'] else '자동':<5}{c['nonempty']:>6}  {hits}")
    print("\n'자동' 열은 규칙이 없어 셀 속 패턴만 토큰화합니다. 필요하면 policy.yaml에 규칙을 추가하세요.")


def cmd_lookup(a) -> None:
    res = _svc().lookup(a.query)
    if not res:
        print("매핑표에 없습니다.")
    for x, y in res:
        print(f"{x}  {y}")


def cmd_diff(a) -> None:
    rows = _svc().diff(a.change_id)
    print(f"변경 {a.change_id}: {len(rows)}셀")
    for addr, old, new in rows:
        print(f"  {addr}: {old!r} → {new!r}")


def cmd_approve(a) -> None:
    s = _svc()
    if not a.yes:
        for addr, old, new in s.diff(a.change_id):
            print(f"  {addr}: {old!r} → {new!r}")
        if input("원본에 반영할까요? [y/N] ").strip().lower() != "y":
            print("취소했습니다.")
            return
    backup = s.approve(a.change_id)
    print("반영했습니다." + (f" 이전 원본 백업: {backup}" if backup else ""))


def cmd_reject(a) -> None:
    _svc().reject(a.change_id)
    print("거절했습니다.")


def cmd_changes(a) -> None:
    for m in _svc().changes_local()[: a.tail]:
        print(f"{m['change_id']}  {m['status']:<9}{m['kind']:<12}{m.get('target_rel') or m.get('source_rel')}")


def cmd_bench(a) -> None:
    from .bench import report, run
    from .namedetect import external_detector
    det = external_detector()
    print(report(run(n=a.n, name_detector=det)))
    if det is None:
        print("\n(외부 이름 탐지기가 없어 '이름(외부 탐지기)' 행은 생략했습니다)")


def cmd_ui(a) -> None:
    import os

    from . import ui
    # 바로가기(.lnk)는 환경 변수를 못 담아 폴더를 인자로 받는다
    for opt, var in ((a.root, "PSEUDO_ROOT"), (a.workspace, "PSEUDO_WORKSPACE"), (a.policy, "PSEUDO_POLICY")):
        if opt:
            os.environ[var] = opt
    ui.serve(port=a.port, open_browser=not a.no_browser, idle_exit=a.idle_exit)


def cmd_log(a) -> None:
    for rec in _svc().audit.tail(a.tail):
        print(json.dumps(rec, ensure_ascii=False))


def cmd_backup_keys(a) -> None:
    backup_keys(Path(a.path))
    print(f"키를 {a.path}에 저장했습니다(권한 600). 이 파일은 USB 등 별도 위치에 보관하고 작업 폴더에 두지 마세요.")


def cmd_restore_keys(a) -> None:
    keys = restore_keys(Path(a.path), overwrite=a.force)
    print(f"키를 복구했습니다. 지문: {keys.fingerprint()[:12]}…")


def cmd_claude_code(a) -> None:
    from . import claude_code

    cfg = Config.from_env()
    dest = Path(a.folder)
    claude_code.build(dest, cfg, force=a.force)
    print(f"Claude Code용 가명화 작업 폴더를 만들었습니다: {dest.expanduser().resolve()}")
    print(f"원본 폴더(차단): {cfg.root}")
    print(f"작업 폴더(차단): {cfg.workspace}")
    print(f"시작: {dest.expanduser().resolve() / 'start.sh'}   (그냥 claude로 열지 마세요)")


def cmd_excel_export(a) -> None:
    s = _svc()
    info = s.export_copy(a.file)
    print(f"Excel용 가명화 사본: {info['path']}")
    print("  이 사본만 Excel에서 열어 Claude와 작업하세요. 값만 고치고 행·열은 넣거나 지우지 마세요.")
    print(f"  다 고치고 저장한 뒤: pseudo excel-import \"{info['path']}\"")
    for w in info["warnings"]:
        print(f"  주의: {w}")


def cmd_excel_import(a) -> None:
    s = _svc()
    res = s.import_copy(Path(a.copy))
    print(f"바뀐 셀 {res['saved']}개를 승인 대기에 넣었습니다: {res['change_id']}")
    for sh in res["sheets"]:
        print(f"  {sh['sheet']}: {sh['cells']}개")
    if res["ignored"]:
        print(f"  파생값 열 등 원본 표 밖 {res['ignored']}칸은 무시했습니다")
    for w in res["warnings"]:
        print(f"  주의: {w}")
    print(f"  확인: pseudo diff {res['change_id']}   반영: pseudo approve {res['change_id']} (또는 설정 창 「승인 대기」)")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pseudo", description="가명화 엔진 로컬 도구")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="키 생성, 작업 폴더 생성").set_defaults(fn=cmd_init)
    sub.add_parser("files", help="file_id ↔ 실제 파일 (로컬 전용)").set_defaults(fn=cmd_files)
    sp = sub.add_parser("scan", help="열별 처리 방식·탐지 건수 미리보기")
    sp.add_argument("file")
    sp.add_argument("--sheet", type=int, default=0)
    sp.set_defaults(fn=cmd_scan)
    sp = sub.add_parser("lookup", help="실명 → 토큰 / 토큰 → 실명 (터미널 전용)")
    sp.add_argument("query")
    sp.set_defaults(fn=cmd_lookup)
    sp = sub.add_parser("diff", help="변경 내용 확인")
    sp.add_argument("change_id")
    sp.set_defaults(fn=cmd_diff)
    sp = sub.add_parser("approve", help="원본 백업 후 반영")
    sp.add_argument("change_id")
    sp.add_argument("--yes", action="store_true", help="확인 질문 없이 반영")
    sp.set_defaults(fn=cmd_approve)
    sp = sub.add_parser("reject", help="변경 거절")
    sp.add_argument("change_id")
    sp.set_defaults(fn=cmd_reject)
    sp = sub.add_parser("changes", help="변경 대기열 목록")
    sp.add_argument("--tail", type=int, default=30)
    sp.set_defaults(fn=cmd_changes)
    sp = sub.add_parser("bench", help="합성 데이터 탐지 성능(정밀도·재현율)")
    sp.add_argument("--n", type=int, default=300)
    sp.set_defaults(fn=cmd_bench)
    sp = sub.add_parser("ui", help="로컬 설정 창 열기(127.0.0.1)")
    sp.add_argument("--port", type=int, default=8765)
    sp.add_argument("--no-browser", action="store_true")
    sp.add_argument("--idle-exit", type=int, default=None, help="이 초 동안 쓰지 않으면 끝내기(바탕화면 바로가기용)")
    sp.add_argument("--root", help="원본 폴더(PSEUDO_ROOT 대신)")
    sp.add_argument("--workspace", help="작업 폴더(PSEUDO_WORKSPACE 대신)")
    sp.add_argument("--policy", help="정책 파일(PSEUDO_POLICY 대신)")
    sp.set_defaults(fn=cmd_ui)
    sp = sub.add_parser("log", help="감사 로그")
    sp.add_argument("--tail", type=int, default=20)
    sp.set_defaults(fn=cmd_log)
    sp = sub.add_parser("backup-keys", help="키를 파일로 백업")
    sp.add_argument("path")
    sp.set_defaults(fn=cmd_backup_keys)
    sp = sub.add_parser("restore-keys", help="백업 파일에서 키 복구")
    sp.add_argument("path")
    sp.add_argument("--force", action="store_true")
    sp.set_defaults(fn=cmd_restore_keys)
    sp = sub.add_parser("claude-code", help="Claude Code용 차단 설정 묶음(전용 작업 폴더) 만들기")
    sp.add_argument("folder", help="원본·작업 폴더 밖의 빈 폴더")
    sp.add_argument("--force", action="store_true", help="이미 있으면 다시 만들기")
    sp.set_defaults(fn=cmd_claude_code)
    sp = sub.add_parser("excel-export", help="Excel용 가명화 사본 만들기(Claude for Excel용)")
    sp.add_argument("file", help="원본 폴더 기준 경로(예: 사대보험_명부.xlsx)")
    sp.set_defaults(fn=cmd_excel_export)
    sp = sub.add_parser("excel-import", help="고친 가명화 사본을 복원해 승인 대기에 넣기")
    sp.add_argument("copy", help="excel-export로 만든 사본 경로")
    sp.set_defaults(fn=cmd_excel_import)
    a = p.parse_args(argv)
    try:
        a.fn(a)
    except (ToolError, KeyError_, BundleError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
