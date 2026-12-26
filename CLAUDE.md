# Pseudonymizer — 생성형 AI용 가역 가명화 엔진 + MCP

이 파일은 이 폴더에서 작업하는 Claude Code 세션의 지침이다. 작업을 시작하기 전에 끝까지 읽고, 상세 내용은 `docs/`를 참고한다.

## 1. 목적

울산대학교 교직원이 Claude Desktop 같은 생성형 AI로 민감자료(사대보험 명부, 급여 엑셀, RAG 문서 등)를 다룰 때 **개인정보 원본이 AI 쪽으로 나가지 않게** 한다.

- 지정한 폴더의 파일을 **로컬에서 가명화**해 AI에는 토큰만 넘긴다.
- AI가 토큰으로 작업한 결과는 **매핑표로 복원**해 사본(복원본)에 쓰고, 사람이 승인하면 원본에 반영한다.
- 최종 형태는 Claude Desktop에 등록하는 **가명화 MCP 서버**다. 나중에 폴더 동기화 앱과 배포 패키지(.mcpb)를 붙인다.

핵심 문장: **원본은 MCP 뒤에, Claude에는 토큰만.**

## 2. 절대 규칙 (어기면 안 되는 것)

1. **MCP 도구 응답에 실명·원본 값이 절대 들어가지 않는다.** 복원된 값은 로컬 파일이나 로컬 조회 창(CLI/localhost)에서만 보여준다. "실명 조회" 기능을 MCP 도구로 만들지 않는다.
2. **원본 파일에 직접 덮어쓰지 않는다.** 결과는 `workspace/outputs/`의 사본에 쓰고, 백업·diff·사람 승인(`pseudo approve`)을 거쳐서만 원본에 반영한다.
3. **1등급 정보는 항상 토큰화**한다(주민등록번호·외국인등록번호·여권·운전면허번호, 계좌·카드번호, 비밀번호·인증정보). **2등급 민감정보** 필드(건강·장애·산재·노조·정치·범죄경력 등)는 기본 차단(drop)이다.
4. **해시는 반드시 비밀키 HMAC**을 쓴다. 키 없는 SHA-256 등은 금지한다(주민번호는 경우의 수가 적어 전수 대입으로 되돌릴 수 있다).
5. **매핑표(vault)는 암호화해 분리 보관**하고, 키는 macOS 키체인(`keyring`)에 둔다. 매핑표를 작업 파일 안에 숨기지 않는다.
6. 복원할 때 **매핑표에 없는 토큰이나 깨진 토큰이 있으면 중단**하고 경고한다(AI가 지어낸 토큰 방지).
7. **이 개발 세션(Claude Code)도 외부 AI다.** 실제 개인정보가 든 파일을 열거나 읽거나 출력하지 않는다. 테스트는 합성 데이터만 쓴다. 합성 주민번호는 **체크섬이 틀리게** 생성해 실존 번호와 겹치지 않게 한다. 사용자가 실제 파일 경로를 주더라도 내용을 읽지 말고, 엔진을 돌리는 명령만 안내한다.
8. 파일명·시트명·문서 속성(작성자 등)에 든 개인정보도 가명화 대상이다.

## 3. 구조

```
            ┌──────── 가명화 엔진 (공통, 내 PC에서 실행) ────────┐
            │ 탐지기: 정규식+체크섬 / 열 이름 규칙 / (2단계) 로컬 LLM │
            │ 토큰화·파생속성·범주화 · 매핑표(vault) · 복원기 · 감사 로그 │
            └──────────────┬──────────────────────┬──────────────┘
                           │                      │
        ① 가명화 MCP (1단계 핵심)          ② 폴더 동기화 앱 (3단계)
   Claude가 도구로 파일을 열면          원본/ → 작업본/(가명화 사본)
   토큰화해서 전달, 수정안은 복원해     AI가 작업본을 고치면 → 복원
   사본에 저장                          → 승인 → 원본 반영
```

- 보안 경계는 **MCP 서버와 Claude Desktop 사이**다. Claude Desktop 안으로 들어간 대화·첨부·도구 결과는 모두 클라우드로 간다.
- 채팅창에 직접 첨부한 파일은 MCP가 거를 수 없다. 그래서 파일은 **지정 폴더**에 넣고 MCP 도구로만 연다.
- 설계 상세: `docs/02_architecture.md`

## 4. 1단계 MVP 범위 (지금 할 일)

대상 형식은 **xlsx, csv**만이다. 상세 명세와 합격 기준은 `docs/04_mvp-spec.md`에 있다.

1. **엔진**
   - 탐지기: 주민·외국인등록번호(형식+체크섬), 여권·운전면허번호, 비밀번호·인증번호(구분 기호 뒤 값), 전화, 이메일, 사업자등록번호(검증 숫자, 2026-12-27), 계좌 패턴, 카드번호(Luhn)
   - 열 이름 규칙: `policy.yaml`에서 열 이름 → 처리 방식(tokenize / derive / generalize / drop / keep)
   - 토큰화: HMAC 기반 결정적 토큰 `⟦종류_6자리hex⟧` (예: `⟦이름_7f3a9c⟧`, `⟦주민_1b20e4⟧`)
   - 파생속성: 주민번호 → 만 나이(기준일 지정), 성별
   - 매핑표: SQLite, 값은 암호화(cryptography Fernet 등), 키는 keyring
   - 복원기 + 감사 로그(JSONL: 시각, 도구, 파일, 건수 — 실값 기록 금지)
2. **MCP 서버** (mcp 2.x `MCPServer`(옛 FastMCP), stdio)
   - `list_files` — 루트 폴더의 파일 목록(파일명도 가명화)
   - `read_file` — 가명화된 시트 내용(셀 주소 포함)
   - `apply_edits` — 토큰이 든 셀 수정안 → 검증 → 복원 → `workspace/outputs/` 사본에 저장 → 응답은 "N건 저장, 변경 ID"만
3. **CLI** (`pseudo`)
   - `pseudo lookup <실명>` → 토큰 확인 (로컬 전용, 결과는 터미널에만)
   - `pseudo diff <변경ID>` / `pseudo approve <변경ID>` → 원본 반영(백업 생성)
   - `pseudo scan <파일>` → 탐지 결과 미리보기(처음 확인용)
4. **테스트**: pytest + 합성 사대보험 명부 생성기(`fixtures/make_fake_roster.py`)

## 5. 기술 스택

- Python 3.12, `uv`로 프로젝트 관리
- `mcp` 2.x(공식 Python SDK, `mcp.server.mcpserver.MCPServer` — 1.x의 FastMCP가 이름이 바뀜), `openpyxl`, `pyyaml`, `cryptography`, `keyring`, `pytest`
- 3단계: `watchdog`(폴더 감시)
- 2단계 로컬 LLM 탐지: DGX Spark의 OpenAI 호환 엔드포인트. 주소와 모델은 하드코딩하지 말고 설정 파일과 환경변수로 받는다. 현재 값은 `dgx-llm` 스킬의 라이브 조회 명령으로 확인한다.

## 6. 제안 디렉터리 구조

```
pseudonymizer/
├── CLAUDE.md                  ← 이 파일
├── README.md
├── pyproject.toml             (만들 것)
├── policy.yaml                (만들 것: 열 이름 규칙)
├── src/pseudonymizer/
│   ├── detectors.py   tokenizer.py   derive.py   vault.py
│   ├── restore.py     audit.py       policy.py
│   ├── handlers/ (xlsx.py, csv.py)
│   ├── mcp_server.py  cli.py
├── tests/
├── fixtures/                  (합성 데이터 생성기만, 실제 데이터 금지)
├── docs/                      (설계 문서)
├── reference/                 (참고자료 출처 링크)
└── workspace/                 (git 제외: originals/ outputs/ backups/ vault/ logs/)
```

## 7. Claude Desktop 등록 (MVP 완성 후)

`~/Library/Application Support/Claude/claude_desktop_config.json`의 `mcpServers`에 추가한다. 경로는 실제 위치에 맞게 바꾼다.

```json
"pseudonymizer": {
  "command": "uv",
  "args": ["--directory", "/path/to/pseudonymizer-mcp", "run", "pseudonymizer-mcp"],
  "env": { "PSEUDO_ROOT": "/path/to/원본" }
}
```

범용 파일시스템 MCP는 `originals/`에 절대 연결하지 않는다. Claude Code에서 쓸 때는 `pseudo claude-code <폴더>`로 만든 차단 설정 묶음의 `start.sh`로만 연다(차단 모드 `pseudo-guard`가 함께 붙는다, `docs/05_mvp-review.md` 4절). 설정 창(`pseudo ui`)의 "등록" 버튼이 같은 내용을 백업 후 써 주고, 원본 폴더에 연결된 다른 MCP가 있으면 경고한다.

## 8. 단계

1. **1단계 MVP**: xlsx·csv, MCP 읽기·쓰기, 매핑표, CLI 조회·승인, 감사 로그 (2026-11-27 완료)
1.5. **설정 창·도구 확장** (2026-11-28, `docs/06`): 로컬 설정 창(`pseudo ui`), 문서 읽기(docx·hwpx·pdf·txt·md)와 검토 후 공개, 검색·새 파일·이동·태그 도구, 승인 대기열, ko-pii 이름·주소 탐지, 조사 교정, 숨은 자리, 로컬 OCR, `pseudo bench`, `.mcpb` 빌드(`scripts/build_mcpb.py`)
1.6. **배포판·Windows** (2026-11-30, v0.3.0): 처음 확인 화면 자동 열기(한 번)·승인 대기 자동 열기·바탕화면 바로가기(`docs/06`), 1등급 보강(여권·면허·비밀번호), Claude Code 차단 모드(`docs/05` 4절), Windows 1단계(`docs/08`, Windows PC 시연은 아직)
2. **2단계**: docx·hwpx(서식 조각 처리), 로컬 LLM으로 자유 서술 속 이름 탐지
3. **3단계**: 폴더 동기화 앱(watchdog), RAG 검색 도구(로컬 임베딩), Claude Desktop 확장(.mcpb) 배포

## 9. 작업 방식

- **사용자에게 하는 설명은 무조건 한국어로 쓴다.** 진행 안내, 중간 보고, 질문, 작업 목록, 마무리 요약까지 예외 없다. 코드·명령어·경로·로그 원문만 원래 언어로 둔다.
  - 특히 **도구 호출 사이에 쓰는 한두 줄 안내**("설치 창을 엽니다", "원인을 찾았습니다")가 영어로 나가기 쉽다. 이것도 한국어로 쓴다(2026-11-28 사용자 지시).
- 문서·주석·커밋 메시지도 한국어로 쓴다.
- 기능마다 테스트를 먼저 쓰고, 단계가 끝나면 `docs/04_mvp-spec.md`의 합격 기준을 전부 돌려 확인한다.
- 설계 결정이 바뀌면 `docs/`의 해당 문서를 함께 고친다.
- 법적 판단은 `docs/01_legal-basis.md` 기준을 따르고, 애매하면 사용자에게 묻는다(최종 판단은 학교 CPO).

## 10. 참고 문서

| 파일 | 내용 |
|---|---|
| `docs/00_background.md` | 프로젝트가 나온 배경과 지금까지의 결정 |
| `docs/01_legal-basis.md` | 무엇을 가려야 하나 — 법령·안내서 기준 등급표 |
| `docs/02_architecture.md` | Claude Desktop 기준 보안 구조, 하지 말 것, 파일 형식별 난이도 |
| `docs/03_pseudonymization-methods.md` | 가명화 기법, 사대보험 명부 적용 예, 흔한 실수 |
| `docs/04_mvp-spec.md` | 1단계 상세 명세와 합격 기준 |
| `docs/05_mvp-review.md` | Claude Desktop 실시연 결과, 고친 문제, 남은 과제, Claude Code에서 쓰기 |
| `docs/06_settings-ui-and-tools.md` | 설정 창, 검토 후 공개, MCP 도구 8개, 변경 대기열 |
| `docs/07_oss-survey.md` | GitHub 유사 오픈소스 조사·비교, 가져다 쓸 점 |
| `docs/08_windows.md` | Windows 지원 현황(1단계), Windows PC 시연 목록, 2단계 과제 |
| `reference/` | 참고자료 공식 출처 링크(원문은 공개 저장소에 넣지 않음) |

안내서 원문은 `reference/README.md`의 공식 출처에서 받는다.

