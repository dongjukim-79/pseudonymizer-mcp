# Windows 지원 (2026-11-30, v0.3.0 — 1단계)

교직원 PC는 대부분 Windows다. 엔진(탐지·토큰화·매핑표·복원·감사 로그·승인 대기열)은 OS와 무관하고, 키는 `keyring`이
Windows 자격 증명 관리자에 둔다. uv.lock에 Windows용 패키지가 이미 있다(pyobjc만 macOS 전용 표기). CSV는 CP949도 읽고 쓴다.

**아직 Windows PC에서 실제로 돌려 보지 않았다**(기기 대장에 Windows 기기가 없다). 아래는 코드·테스트(경로·명령 조립)로만 확인한 것이다.

## 1단계에서 고친 것

| 부분 | 내용 |
|---|---|
| 설치 | `manifest.json` `compatibility.platforms`에 `win32` 추가(전에는 Windows Desktop이 설치를 거부) |
| Claude 폴더 | `paths.py`: macOS `~/Library/Application Support/Claude`, Windows `%APPDATA%\Claude`, Linux `~/.config/Claude`. 설정 창의 등록 상태·「다른 파일 도구」·Claude Code 묶음이 이걸 쓴다 |
| 「다른 파일 도구」 | Claude 설정 폴더를 못 찾으면 "없음(안전)"이 아니라 **「점검하지 못했습니다」** 경고 |
| 동기화 폴더 경고 | 원본·작업 폴더가 OneDrive(환경 변수 `OneDrive*` 포함)·iCloud Drive·`Library/CloudStorage`·Dropbox·Google Drive·Box·네이버 MYBOX 안이거나, macOS 「데스크탑 및 문서 폴더」 iCloud 동기화 중이면 빨간 경고(개요·처음 확인). **맥에도 해당** |
| 파일 잠금 | Windows는 Excel이 연 파일을 잠근다 → 승인 실패를 「다른 프로그램(Excel 등)에서 열려 있어… 닫고 다시 승인」으로 안내, 변경은 대기 상태 그대로 |
| 파일 보기 | 「탐색기에서 보기」(`explorer /select,…`) |
| 태그 도구 | Finder 태그가 없는 PC에서는 `set_tags`를 바로 거부(전에는 승인할 때 오류) |
| 바로가기 | Windows: PowerShell(`-EncodedCommand`, 한글·공백 경로 보존)로 `가명화 MCP 설정.lnk`. `pythonw.exe`라 콘솔 창 없음, 폴더는 `--root/--workspace/--policy` 인자(.lnk는 환경 변수를 못 담는다), 바탕화면 위치는 `GetFolderPath('Desktop')`(OneDrive로 옮겨진 바탕화면) |
| 문구 | Finder→탐색기, 키체인→자격 증명 관리자 |
| Claude Code 묶음 | Windows에서는 분명한 안내와 함께 거부(2단계) |

## Windows PC에서 확인할 것 (시연 목록)

1. Claude Desktop(Windows)에서 `.mcpb` 설치가 되는지, 확장이 `uv` 런타임으로 뜨는지(`%APPDATA%\Claude\logs\mcp-server-가명화 MCP (Pseudonymizer).log`)
2. 처음 확인 화면이 자동으로 뜨는지, 「다른 파일 도구」가 Windows 설정 폴더를 읽는지
3. 원본 폴더를 `바탕 화면`(OneDrive 동기화)에 두면 동기화 경고가 뜨는지, `C:\가명화\원본`이면 안 뜨는지
4. 합성 명부 목록·읽기·수정안·승인(Excel로 원본을 열어 둔 채 승인 → 잠금 안내, 닫고 다시 승인 → 성공)
5. 자격 증명 관리자에 `pseudonymizer` 항목이 생기는지, 다시 켜도 같은 키를 쓰는지
6. 바로가기 만들기 → 바탕화면 아이콘으로 콘솔 창 없이 설정 창이 뜨는지, 30분 뒤 스스로 꺼지는지
7. Claude for Excel(Windows) 사본 내보내기·가져오기, 「탐색기에서 보기」
8. CSV를 Excel(Windows)로 저장한 CP949 파일 읽기·승인 후 인코딩 유지

## 2단계 (남은 것)

- 스캔본 OCR: 지금은 macOS Vision 전용 → Windows 내장 OCR(`Windows.Media.Ocr`, 한국어 언어팩 필요) 또는 「검토 후 공개」만
- Claude Code 묶음: `start.cmd`, Windows 경로(드라이브 문자·역슬래시·대소문자 무시)를 이해하는 차단 모드. Claude Code 샌드박스는 Windows 기본 지원이 없는 것으로 알고 있음(확인 필요)
