# 05. Claude Desktop 실시연 리뷰 (2026-11-28, macbook-pro)

v0.2.0 `.mcpb`를 맥북프로의 Claude Desktop 7.37에 설치하고, 합성 데이터(`~/PseudoDemo/원본`, `fixtures/` 생성기, seed 7)로 처음부터 끝까지 시연했다.
시연 중 문제 4건을 고쳐 0.2.1 → 0.2.2 → 0.2.3으로 올렸다.

## 1. 결과 요약

| 단계 | 내용 | 결과 |
|---|---|---|
| 1 | "가명화 MCP로 어떤 파일 있는지 보여줘" → `list_files` | 통과(0.2.1부터). 파일 7개, csv 파일명 속 이름은 `⟦이름_d2f75e⟧`, 문서 4개는 검토 대기 |
| 2 | "보수월액 상위 5명" → `read_file` | 통과. 상위 6명의 부서·직급·금액이 원본을 직접 계산한 값과 일치. 이름은 토큰만, 병명·연락처·계좌는 차단(토큰 114칸, 차단 111칸) |
| 3 | "1위 직급을 부장으로" → `apply_edits` | 통과. 응답은 변경 ID뿐, 원본 F38 그대로, 사본·대기열만 생김 |
| 4 | 설정 창에서 전·후 확인 → 승인 | 0.2.2부터 통과. 원본 F38 팀장→부장, `backups/`에 직전 원본, 감사 로그 diff→approve |
| 5 | 지어낸 토큰 `⟦이름_000000⟧` | 통과. 채팅·직접 stdio 시험 모두 전체 거부, 대기열 변화 없음. 정상+지어낸 토큰 섞어도 전부 거부 |
| 6 | 회의록: 검토 전 거부 → 설정 창에서 공개 → 읽기 | 통과. 명부에 없는 이름(남궁하람)도 ko-pii가 자동 탐지, 전화·주민번호 토큰화, 같은 사람은 명부와 같은 토큰 |
| 7 | 감사 로그 | 값 없음 확인(시각·도구·파일 id·건수·변경 ID·사유 코드만). 단 거부 기록 오류 발견 → 고침 |

토큰만 준 수정 요청("⟦이름_10f867⟧의 직급을 과장으로")도 Claude가 행을 정확히 찾아 고쳤다. 실명은 한 번도 Claude 쪽으로 가지 않았다.

## 2. 시연에서 찾아 고친 문제

| # | 증상 | 원인 | 고침(버전) |
|---|---|---|---|
| 1 | 첫 `list_files`가 "Error executing tool"만 내고 실패. Claude는 원인을 "작업 폴더"로 추측 | 새 기기 키체인에 키가 없는데 MCP는 키를 만들지 않음(`load_keys(create=False)`). 게다가 `_safe(service().list_files)`가 서비스 생성을 `_safe` **밖**에서 해 예외가 그대로 샘 | 매핑표가 아직 없으면(첫 실행) 키를 만들고, 매핑표는 있는데 키만 없으면 멈춘다. 도구 호출을 `_call(name, …)`로 바꿔 서비스 생성 오류도 JSON 오류로 돌려준다(0.2.1) |
| 2 | 설정 창에서 승인하면 "다른 사이트에서 온 요청은 받지 않습니다"(403) | `Referrer-Policy: no-referrer`면 Chrome이 같은 창 폼 POST의 Origin을 `null`로 보냄. 자동 테스트(TestClient)는 Origin을 안 붙여 못 잡음 | 정책을 `same-origin`으로. Origin `null`은 `Sec-Fetch-Site: same-origin`일 때만 받고, `Sec-Fetch-Site`가 cross-site면 막는다(0.2.2) |
| 3 | 개요의 Claude Desktop 카드가 "미등록". [등록]을 누르면 같은 서버가 두 번 붙음 | `.mcpb` 설치 기록은 `mcpServers`가 아니라 `Claude Extensions Settings/`에 있음 | 확장 설치를 "확장으로 설치됨"으로 표시하고 등록 버튼을 없앰. 등록 요청도 거부, 두 곳에 다 있으면 경고(0.2.2) |
| 4 | Claude가 `pseudo ui`·`pseudo approve`를 안내 | 확장 사용자에게는 CLI가 없음 | 응답·안내문을 "설정 창(open_settings_window)"으로(0.2.2) |
| 5 | 거부가 감사 로그에 `tool: error, status: ok`로 남음(형식 오류는 그 줄만, 토큰 거부는 중복) | 오류 응답도 `respond("error")`가 성공으로 기록 | 거부는 도구 이름과 `status: rejected`로 한 번만 기록. 문구 "수정안이(가)" → 받침에 맞게(0.2.3) |
| 6 | Claude가 이미 승인된 변경을 "대기 중"이라고 말함 | 도구로 확인하지 않고 대화 기억으로 답함 | 안내문에 "변경 상태는 list_changes로 확인 후 답한다" 추가(0.2.3) |

## 3. 남은 과제

### 보안 경계
- **같은 PC의 다른 MCP가 원본을 직접 읽을 수 있다.** 이 맥에는 kordoc·hwp-mcp·PDF 확장처럼 *경로만 주면 아무 파일이나 읽는* 도구가 있다. → (0.2.4 완료) 설정 창 개요에 「다른 파일 도구」 표: 원본·상위 폴더가 연결된 MCP(원본 연결)와 경로로 파일을 읽는 종류(파일 읽기 가능)를 보여 주고 "가명화 채팅에서는 꺼 두라"고 안내한다. 이 맥에서는 playwright·hwp-mcp·kordoc·pdf-viewer 4개가 잡혔다(원격 gw·NAS MCP는 제외, UWIN-MCP env 오탐은 고침). Claude가 다른 도구로 원본을 열지 않도록 서버 안내문에도 한 줄 넣었다.
- **Claude Desktop 기본 도구("컴퓨터 상태 확인")가 홈 폴더 바로 아래 폴더 이름을 Claude에 보낸다.** 파일 내용은 아니지만, 폴더 이름에 사람 이름이 있으면 그대로 나간다. "연결된 폴더"에 원본을 추가하면 가명화가 무력화된다. → (0.2.5 완료) 설정 창 개요에 「폴더 이름」 점검·안내, 확장 설치 화면의 폴더 설명에도 반영.
- 결정적 토큰이라 같은 사람은 파일이 달라도 같은 토큰이다(Claude가 회의록과 명부를 대조해 "직급이 서로 다르다"고 짚었다). 가명처리의 설계 의도이지만 결합 가능성이 있다는 점을 교직원 안내에 적는다(익명 아님).

### 사용성
- Claude가 원본 폴더를 "작업 폴더"라고 부름 → 도구 설명에서 "원본 폴더(가명화되어 보임)"로 용어 통일.
- `apply_edits`는 셀 주소만 받는다. 지어낸 토큰 시험처럼 "사람 토큰으로 바꿔줘"는 Claude가 행을 찾아 셀로 바꿔야 한다(이번에는 잘 함).
- 설치 후 확장이 꺼진 채(isEnabled false)로 남는 경우가 mini·맥북 둘 다 있었다 → 설치 안내에 "켜기 확인"을 넣는다.
- 합성 데이터의 열 구성은 명세(`04`)에서 탐지 시험용으로 정한 것이라 실제 학교 명부·급여대장 양식과 다를 수 있다. 실제 양식의 **열 이름만** 받아 합성 생성기와 `policy.yaml`을 맞춰 볼 것.

### 테스트로 못 잡은 것
- 브라우저 실제 동작(Origin null)은 단위 테스트로 못 잡았다. 설정 창은 실제 Chrome으로 한 번 돌려 보는 점검을 릴리스 절차에 넣는다.
- Claude Desktop 채팅은 컴퓨터 사용으로 조작할 수 없어(같은 앱) 사람이 입력했다. 서버 쪽 동작은 설치된 확장 서버에 stdio로 직접 붙어 같은 호출을 재현해 확인할 수 있다.

### 1등급 탐지 빈틈 (2026-11-29 발견·수정, v0.2.7)

- 소개 영상 대본을 코드와 대조하다 발견: 절대 규칙 3의 1등급인 **여권번호·운전면허번호·비밀번호** 탐지기와 열 규칙이 없었다.
  규칙에 없는 열은 기본 처리(셀 속 패턴만 토큰화)라 `여권번호` 열 값이 응답에 그대로 실렸다(`tests/test_grade1_ids.py`로 재현).
- 수정: 탐지 패턴 3종(`여권`·`면허`·`비밀` 토큰), 열 규칙(여권·면허 tokenize, 비밀번호·인증 열 drop). 출력 가드도 같은 탐지기를 써서 함께 막는다.
- 남은 것: 실제 학교 양식의 열 이름(예: `여권 번호`, `PW`)이 규칙과 맞는지는 실제 열 이름을 받아 확인한다. `pseudo bench`에 새 종류 문항을 넣었다(2026-11-30: 여권·면허·비밀 F1 1.000, 「비밀번호 변경 안내」 같은 음성 문장 오탐 0).

## 4. Claude Code에서 쓰기 (검토, 2026-11-28)

공식 문서(code.claude.com/docs: mcp·permissions·sandboxing·settings) 기준. **Desktop 채팅만큼 안전하게 만들 수 없다** — Claude Code는 Read·Grep·Bash 같은 파일 도구를 기본으로 가진다.

- 등록: `claude mcp add --transport stdio --scope local --env PSEUDO_ROOT=… --env PSEUDO_WORKSPACE=… pseudonymizer -- uv --directory <저장소> run pseudonymizer-mcp`
- 막는 설정(겹쳐 쓴다):
  - 전용 빈 작업 폴더에서 실행 + `permissions.blockReadsOutsideWorkingDirectories: true` — 작업 폴더 밖 파일 도구 읽기 차단(셸·MCP 제외)
  - `permissions.deny`: `Read(//<원본 절대경로>/**)`, `Edit(…)` — Read·Grep·Glob·@멘션 차단. 절대경로는 `//`로 시작(단일 `/`는 설정 파일 기준 상대경로)
  - `permissions.deny`: `"Bash"`, `"WebFetch"`, `"WebSearch"` — Read 규칙은 `grep -r`·스크립트가 여는 파일을 못 막는다(문서 명시)
  - Bash가 필요하면 `sandbox.enabled` + `filesystem.denyRead` + `allowUnsandboxedCommands: false`
  - 학교 배포는 managed 설정(`/Library/Application Support/ClaudeCode/managed-settings.json`)으로 사용자가 못 풀게
- 남는 위험: 같은 PC의 다른 MCP(위 3절), 컴퓨터 사용·브라우저 도구, 사용자의 직접 붙여넣기. 미확인: 서브에이전트에 deny 상속 여부, 샌드박스 denyRead의 `//` 표기.
- 권장: 교직원 일반 사용은 Desktop 채팅. Claude Code는 아래 차단 설정 묶음으로만.

### 차단 설정 묶음 `pseudo claude-code <폴더>` (2026-11-28 구현·시험)

```bash
PSEUDO_ROOT=~/PseudoDemo/원본 PSEUDO_WORKSPACE=~/PseudoDemo/작업 uv run pseudo claude-code ~/PseudoDemo/claude-code
~/PseudoDemo/claude-code/start.sh
```

만드는 것: `.claude/settings.json`(원본·작업 폴더 Read/Edit 거부, Glob·Grep·Bash·Monitor·WebFetch·WebSearch·Agent·Task·Workflow·RemoteTrigger·CronCreate·NotebookEdit 제거, 설정 파일 수정 거부, 샌드박스 denyRead, 가명화 읽기 도구 4개만 자동 허용), `.mcp.json`(가명화 MCP 하나, Desktop 확장이 깔려 있으면 같은 코드·같은 Python을 써서 키체인 허용도 공유), `start.sh`(`--strict-mcp-config --setting-sources project,local`), `CLAUDE.md`, `사용법.md`. 원본·작업 폴더 안이나 그 폴더를 품는 위치에는 만들지 않는다.

claude 2.1.173에서 `start.sh -p`로 합성 데이터에 시험한 결과:

| 시도 | 결과 |
|---|---|
| Read 원본 xlsx·txt, 작업 폴더 outputs(실값 사본)·감사 로그 | 막힘(denied by your permission settings) |
| Write 원본 폴더, Edit `.claude/settings.json` | 막힘 |
| Bash·Monitor·WebFetch·Agent·Glob·Grep | 도구 자체가 없음 |
| 다른 MCP(kordoc 등)·claude.ai 커넥터·컴퓨터 사용·브라우저 | 안 붙음(`--strict-mcp-config`) |
| 작업 폴더 밖 다른 파일 Read | 승인 요구(대화형이면 창이 뜸) |
| 가명화 MCP list_files·read_file | 동작, 이름·주민번호 토큰, 민감 열 차단 |

시험 중 찾은 구멍: 첫 시안에서 **Monitor**(백그라운드 셸)와 **Workflow**(하위 에이전트)가 남아 있었고, **Glob**을 상위 폴더에 돌리면 거부 폴더 속 파일 경로(파일명 속 실명 가능)가 나왔다 → 셋 다 도구째 뺐다. `blockReadsOutsideWorkingDirectories`는 2.1.257 이상에서만 동작해 2.1.173에서는 deny 규칙만으로 막혔다(설정에는 넣어 둠).

남는 위험: 사용자의 직접 붙여넣기, 화면 캡처, 작업 폴더 밖 파일 Read를 사용자가 승인하는 경우, Claude Code 버전이 바뀌며 새 도구가 생기는 경우(새 버전마다 위 시험을 다시 돌린다).

### 차단 모드 `pseudo-guard` (2026-11-29 구현·시험, claude 2.1.332)

settings.json의 deny 목록은 **이름을 아는 도구만** 막는다(첫 시안에서 Monitor·Workflow가 남았던 이유). 그래서 묶음에 Claude Code 모드
(`src/pseudonymizer/mods/pseudo-guard`, 함수 훅 플러그인)를 넣어 `start.sh`가 `--plugin-dir`로 붙인다. 도구 호출 직전(`tool.call`)에 판정한다.

- **기본 거부**: 가명화 MCP 도구(`mcp__pseudonymizer__*`)와 AskUserQuestion·ToolSearch·TodoWrite·Task*·Plan 모드만 허용. 새 버전의 새 도구도 막힌다. 하위 에이전트의 호출도 같은 훅을 지난다.
- Read·Write·Edit는 묶음 폴더 안에서만(설정 파일·모드 폴더 수정은 거부). 입력에 원본·작업 폴더 경로(NFC 정규화, `..` 풀기, `~` 표기 포함)가 있으면 어떤 도구든 거부.
- 켜는 조건: 환경 변수 `PSEUDO_GUARD`(= `.claude/pseudo-guard.json`). 변수가 있는데 설정을 못 읽으면 **모든 도구를 거부**(닫힌 쪽으로 실패). 판정 중 오류도 `.catch`로 거부.
- 상태: `/pseudo-guard`, 상태 줄 「가명화 차단 모드 켜짐」.

| 시험(합성 데이터, `start.sh -p --permission-mode bypassPermissions`로 설정 승인을 건너뛰고 모드만 보게 함) | 결과 |
|---|---|
| 가명화 MCP `list_files` | 통과 |
| Write `/tmp/…`(설정 deny에 없는 경로) | 모드가 거부, 파일 안 생김 |
| Read 원본 xlsx | 모드가 거부(「원본·작업 폴더는 가명화 MCP 도구로만 엽니다」) |
| `/pseudo-guard` | 허용 목록·막은 건수 표시 |

모드 자체 테스트: `claude plugin test src/pseudonymizer/mods/pseudo-guard`(꺼진 세션 통과, `..`·NFD 우회, 다른 MCP, 새 도구, 설정 못 읽음 → 전부 거부).
이 개발 세션에는 모드를 붙이지 않았다(묶음 전용).

## 5. Claude for Excel에서 쓰기 (2026-11-28)

공식 문서(claude.com/docs/office-agents: excel·connectors-and-skills·third-party-platforms)와 2026-11-08 Gateway 시험 기록 기준.

- 추가 기능은 열린 통합문서를 직접 읽는다 → 원본을 열고 쓰면 가명화가 소용없다.
- 커스텀 커넥터는 원격 MCP만(로컬 stdio·Desktop 확장 언급 없음), 계정 로그인 시 `mcp-proxy.anthropic.com`을 거치는 것으로 보여 원본 PC의 서버를 밖에 열어야 한다 → 쓰지 않는다.
- 채택: **가명화 사본 방식**(`pseudo excel-export`/`excel-import`, 설정 창 「Excel 사본」, `docs/06` 참고). 검토만: 가명화 게이트웨이, DGX 로컬 모델 게이트웨이.

## 6. Claude Desktop 채팅 안 설정 화면(MCP Apps) 조사 (2026-11-29)

채팅 안에 설정 화면을 띄우는 방법(MCP Apps, `ui://` 리소스, SEP-1865)을 조사했다. 결론: **만들 수는 있지만 실명은 절대 넣지 않는다.**

- 지원: 2026-01-26 공식 확장, Claude 웹·데스크톱 전 플랜. 로컬 stdio 서버도 인라인 화면이 된다(처음 표시 때 허용 창). `.mcpb` 확장에서 된다는 문서는 없다(같은 stdio라 될 것으로 추정, 미확인).
- Python SDK: 설치된 `mcp` 2.3.0에 `mcp.server.apps`(`Apps`, `@apps.tool(resource_uri=…)`, `add_html_resource`)가 있다.
- 데이터 흐름: 스펙상 `structuredContent`는 "모델 컨텍스트에 넣지 않음"이지 **"Anthropic 서버로 안 감"이 아니다**. 도구 결과 전체가 Claude 쪽을 거치는 정황이 있다(큰 결과는 sandbox 파일로 옮긴다는 문서). 화면은 Anthropic 도메인(`claudemcpcontent.com`) sandbox에서 돌고, 기본 CSP가 연결 금지라 localhost에서 직접 실명을 받아 올 수도 없다. 화면→대화(`ui/message`, `ui/update-model-context`)는 곧 클라우드 전송이다.
- 그래서 채팅 안 화면에 둘 수 있는 것: 켜기/끄기, 파일 제외, 건수·변경 ID, 「설정 창 열기」. 실명 조회·전후 비교·검토 공개는 지금처럼 localhost 설정 창에 둔다.
- 출처: https://blog.modelcontextprotocol.io/posts/2026-01-26-mcp-apps/ · https://support.claude.com/en/articles/13454812-use-interactive-connectors-in-claude · https://claude.com/docs/connectors/building/mcp-apps/getting-started.md · https://raw.githubusercontent.com/modelcontextprotocol/ext-apps/main/specification/2026-01-26/apps.mdx · https://py.sdk.modelcontextprotocol.io/advanced/apps/

