# 04. 1단계 MVP 명세

## 범위

- 형식: **xlsx, csv**
- 구성: 엔진 + MCP 서버(stdio) + CLI + 합성 데이터 생성기 + 테스트
- 제외(2단계 이후): docx·hwpx, 로컬 LLM 탐지, 폴더 감시, RAG, 웹 조회 창, .mcpb 패키징

## 폴더 규칙

`PSEUDO_ROOT`(기본: `workspace/originals`) 아래만 다룬다.

```
workspace/
├── originals/   원본 (MCP가 읽기만 함, AI는 직접 접근 불가)
├── outputs/     복원된 사본 (apply_edits 결과)
├── backups/     approve 직전 원본 백업
├── vault/       매핑표 SQLite (값 암호화)
└── logs/        audit.jsonl
```

`workspace/`는 통째로 `.gitignore`에 넣는다.

## policy.yaml

```yaml
reference_date: 2026-12-31        # 만 나이 계산 기준일
default_action: tokenize           # 규칙에 없는 열이 개인정보로 탐지되면
columns:
  - match: ["성명", "이름", "name"]
    action: tokenize
    type: 이름
  - match: ["주민등록번호", "주민번호", "생년월일번호"]
    action: tokenize
    type: 주민
    derive: [만나이, 성별]
  - match: ["연락처", "휴대폰", "전화", "계좌", "계좌번호", "주소", "이메일"]
    action: drop
  - match: ["입사일", "취득일"]
    action: generalize
    to: year
  - match: ["병명", "질병", "장애", "산재", "노조"]
    action: drop                    # 2등급 민감정보: 기본 차단
  - match: ["보수월액", "급여", "기본급"]
    action: keep
  - match: ["비고", "사유", "메모"]
    action: scan_text               # 셀 안 텍스트를 정규식 탐지 후 치환
blocked_paths: []                   # 연구보안 등 폴더째 반출 금지 경로
```

열 이름 매칭은 공백 제거·대소문자 무시·부분 일치로 한다. `keep` 열도 셀 값에 1등급 패턴이 보이면 토큰화한다(안전 우선).

## 탐지기 (detectors.py)

| 종류 | 규칙 |
|---|---|
| 주민·외국인등록번호 | `\d{6}-?\d{7}` + 생년월일 유효성 + 체크섬(2020년 10월 이후 발급분은 체크섬이 없을 수 있으므로 형식만 맞아도 탐지) |
| 휴대전화·전화 | `01[016789]-?\d{3,4}-?\d{4}`, 지역번호 패턴 |
| 이메일 | 표준 패턴 |
| 여권번호 | 영문 1자(M·S·R·O·D·G) + 숫자 8자리, 또는 숫자 3 + 영문 1 + 숫자 4(2021.12 이후). 열 `여권번호`는 tokenize(2026-11-29 추가) |
| 운전면허번호 | 지역번호(11~28)·지역명 + `\d{2}-\d{6}-\d{2}`. 열 `운전면허번호`·`면허번호`는 tokenize(2026-11-29 추가) |
| 비밀번호·인증번호 | `비밀번호:`·`PW=`·`인증번호:`처럼 구분 기호 뒤의 값만(설명 문장 속 낱말은 제외). 열 `비밀번호`·`패스워드`·`인증번호`·`인증코드`·`otp`는 drop(2026-11-29 추가) |
| 카드번호 | 13~19자리 + Luhn |
| 사업자등록번호 | `\d{3}-\d{2}-\d{5}` + 검증 숫자(가중치 1,3,7,1,3,7,1,3,5). 하이픈 없는 10자리는 앞 15자 안에 `사업자`가 있을 때만. 열 `사업자등록번호`·`사업자번호`는 tokenize(종류 `사업자`, 2026-12-27 추가 — 개인사업자는 사람과 이어진다). 검증 숫자가 틀린 3-2-5 묶음은 계좌로 가린다 |
| 계좌번호 | 하이픈 포함 10~14자리 숫자 패턴(오탐 허용, 안전 우선) |

## 매핑표 (vault.py)

SQLite 테이블 `tokens(token TEXT PRIMARY KEY, type TEXT, value_enc BLOB, value_hmac TEXT UNIQUE, created_at TEXT)`.

- `value_hmac`: 같은 값의 재사용 검색용
- `value_enc`: Fernet 암호화
- 키 2개(HMAC 키, 암호화 키)는 `keyring`(서비스명 `pseudonymizer`)에 저장. 처음 실행할 때 생성.
- 키 백업과 복구 절차를 README에 적는다(키를 잃으면 복원 불가).

## MCP 도구 (mcp_server.py)

| 도구 | 입력 | 출력 | 비고 |
|---|---|---|---|
| `list_files` | (없음) | 파일 목록: 가명화된 파일명, 형식, 시트 수, 행 수 | 파일명 속 이름도 토큰화 |
| `read_file` | 파일 id, 시트, 행 범위 | 가명화된 표(셀 주소 포함), 차단된 열 이름 목록 | 실값 0건 |
| `apply_edits` | 파일 id, 수정안 목록 `[{cell, value}]` | `{"saved": N, "change_id": "…", "output": "가명화된 사본 이름"}` | 값에 토큰 허용. 검증 → 복원 → `outputs/`에 저장 |

공통: 모든 도구 응답은 반환 직전에 **출력 가드**(응답 문자열에 매핑표 실값이 있는지 + 1등급 패턴이 있는지 검사)를 통과해야 한다. 걸리면 응답을 막고 로그에 남긴다.

## CLI (cli.py, 명령 `pseudo`)

- `pseudo init` — 키 생성, workspace 폴더 생성
- `pseudo scan <파일>` — 열별 처리 방식과 탐지 건수 미리보기(값은 마스킹해서 표시)
- `pseudo lookup <실명|토큰>` — 실명 → 토큰 / 토큰 → 실명 (터미널에만 출력)
- `pseudo diff <change_id>` — 원본 대비 변경 셀 목록(실명으로, 터미널에만)
- `pseudo approve <change_id>` — 원본 백업 후 반영
- `pseudo log [--tail N]` — 감사 로그

## 감사 로그 (audit.jsonl)

`{"ts", "actor": "mcp|cli", "tool", "file_id", "rows", "cells_tokenized", "cells_dropped", "change_id"}` — 실값과 토큰-실명 쌍은 쓰지 않는다.

## 합성 데이터 (fixtures/make_fake_roster.py)

- 사대보험 명부 50행: 성명, 주민등록번호, 연락처, 계좌번호, 부서, 직급, 입사일, 보수월액, 비고
- 이름: 흔한 성 + 무작위 2음절 조합
- 주민번호: 형식은 맞지만 **체크섬이 틀리게** 생성(실존 번호와 겹치지 않게)
- 비고란 일부에 "김○○ 선생 병가" 같은 자유 서술을 섞어 탐지 테스트에 쓴다
- 두 번째 파일(급여 대장)에 같은 인물 일부를 넣어 토큰 일관성 테스트에 쓴다

## 합격 기준 (모두 자동 테스트로)

1. `read_file` 응답 전체에서 합성 원본의 이름·주민번호·전화·계좌가 **0건**이다.
2. 같은 사람은 명부와 급여 대장에서 **같은 토큰**이다.
3. 주민번호 → 만 나이·성별 파생값이 기준일 기준으로 정확하다.
4. 토큰이 든 셀 수정안 3건 → `outputs/` 사본에 실명으로 복원 반영, **원본은 바이트 단위로 불변**이다.
5. 매핑표에 없는 토큰(`⟦이름_ffffff⟧`)이 든 수정안 → **거부**되고 아무 파일도 쓰지 않는다.
6. `approve` 후 원본이 바뀌고 `backups/`에 이전본이 있다.
7. 감사 로그에 read·apply·approve가 기록되고, 로그 어디에도 실값이 없다.
8. 출력 가드: 테스트용으로 실값을 응답에 넣으면 가드가 막는다.
9. 2등급 열(병명 등)은 `read_file` 응답에 열 이름만 "차단됨"으로 나오고 값은 없다.
10. 비고란 속 전화번호·주민번호는 토큰화된다(이름 탐지는 2단계).

## 구현 메모 (2026-11-27)

- MCP SDK는 2.x(`MCPServer`)를 쓴다. 도구 응답은 출력 가드를 통과한 JSON 문자열 하나다.
- `read_file` 행 형식: `{"row": 2, "A": "⟦이름_…⟧", "B": "⟦주민_…⟧", "B:만나이": 45, "B:성별": "남", …}`. 한 번에 최대 500행, 남으면 `more`로 안내.
- 규칙에 없는 열은 `auto_scan`(셀 속 패턴만 토큰화). 여러 규칙이 걸리면 `drop > tokenize > generalize > scan_text > keep` 순으로 엄격한 쪽.
- `apply_edits` 거부 조건: 매핑표에 없는 토큰, 깨진 토큰(괄호 불일치·`[이름_…]` 같은 흔적), 토큰 종류 위조, 차단 열 수정, 같은 셀 중복. 하나라도 걸리면 아무 파일도 쓰지 않는다.
- `approve`는 사본을 만든 뒤 원본이 바뀌었으면(sha256 불일치) 거부한다.
- CLI 추가: `pseudo files`(file_id ↔ 실제 파일), `pseudo backup-keys`/`restore-keys`.
- 오류 응답에도 실제 경로·예외 문구를 넣지 않는다(파일명 속 실명 유출 방지).
- 테스트: `tests/test_acceptance.py`(합격 기준 1~10), `tests/test_mcp_stdio.py`(실제 stdio 연결).

## 완료 후

- Claude Desktop에 등록(`CLAUDE.md` 7절)하고 합성 데이터로 실제 대화 시연: "보수월액 상위 5명을 찾아 직급을 '팀장'으로 바꿔줘" → 사본 확인 → approve.
- 시연 결과와 발견한 문제를 `docs/05_mvp-review.md`로 남긴다.
