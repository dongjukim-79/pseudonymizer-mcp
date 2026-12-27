# 가명화 MCP (Pseudonymizer)

**원본은 MCP 뒤에, Claude에는 토큰만.**

생성형 AI(Claude Desktop 등)로 명부·급여 엑셀·회의록 같은 민감자료를 다룰 때, 개인정보를 **내 PC에서 가역 가명화**해 AI에는 토큰만 보내고, AI가 고친 결과는 다시 실명으로 되돌려 **사람이 승인할 때만** 원본에 반영하는 로컬 엔진 + MCP 서버입니다.

[![가명화 MCP 작동 원리 — 원본은 내 PC에, Claude에는 토큰만](docs/readme-demo.gif)](https://dongjukim-79.github.io/pseudonymizer-mcp/how-it-works.html)

▶ **소개 영상(소리·자막): <https://dongjukim-79.github.io/pseudonymizer-mcp/>** (3분) · [작동 원리 영상](https://dongjukim-79.github.io/pseudonymizer-mcp/how-it-works.html) — 위 그림은 작동 원리 영상의 핵심 장면입니다.

<!-- family:start -->
<!-- cards -->
### 이런 도구도 만들었습니다

<p>
<a href="https://github.com/dongjukim-79/uwin-mcp-dist"><img src="https://dongjukim-79.github.io/uou-design-md/assets/family/uwin.png" width="270" alt="업무를 말로 자동화하고 싶다면 — UWIN MCP"></a>
<a href="https://github.com/dongjukim-79/uou-rule-mcp"><img src="https://dongjukim-79.github.io/uou-design-md/assets/family/rule.png" width="270" alt="규정 조문을 바로 찾고 싶다면 — 울산대 규정 MCP"></a>
<a href="https://github.com/dongjukim-79/UOU_Event_Helper"><img src="https://dongjukim-79.github.io/uou-design-md/assets/family/event.png" width="270" alt="행사 서류가 산더미라면 — 행사의 여왕"></a>
<a href="https://github.com/dongjukim-79/uou-parking-helper"><img src="https://dongjukim-79.github.io/uou-design-md/assets/family/park.png" width="270" alt="행사 주차등록이 번거롭다면 — 주차등록 자동화 도우미"></a>
<a href="https://github.com/dongjukim-79/my-ai-secretary-guide"><img src="https://dongjukim-79.github.io/uou-design-md/assets/family/secretary.png" width="270" alt="내 일을 아는 비서가 필요하다면 — AI 비서 만들기"></a>
<a href="https://github.com/dongjukim-79/agent-cluster-kit"><img src="https://dongjukim-79.github.io/uou-design-md/assets/family/cluster.png" width="270" alt="여러 PC의 AI를 묶고 싶다면 — 에이전트 클러스터"></a>
<a href="https://github.com/dongjukim-79/uou-design-md"><img src="https://dongjukim-79.github.io/uou-design-md/assets/family/design.png" width="270" alt="문서를 학교답게 꾸미려면 — UOU 디자인 문법"></a>
<a href="#함께-만든-도구"><img src="https://dongjukim-79.github.io/uou-design-md/assets/family/all.png" width="270" alt="함께 만든 도구 전체 보기"></a>
</p>
<!-- family:end -->

> 상태: **베타(v0.3)**. macOS + Claude Desktop에서 합성 데이터로 시연을 마쳤습니다. Windows는 코드로만 대응했고 실제 PC 확인 전입니다. 실제 개인정보에 쓰기 전에 소속 기관의 개인정보 보호 담당자와 먼저 검토하세요.

## 할 수 있는 일

| 하고 싶은 일 | 가명화 MCP가 하는 일 |
|---|---|
| 사대보험 명부에서 보수월액 상위 5명 찾기 | 이름·주민번호는 `⟦이름_7f3a9c⟧`·`⟦주민_1b20e4⟧` 토큰으로, 만 나이·성별만 계산해 보여 줌. 병명 같은 민감정보 열은 막음 |
| 그 사람 직급 바꾸기 | Claude의 수정안(토큰)을 검증 → 실명으로 복원 → **사본**에 저장 → 설정 창에서 전·후 확인 후 승인하면 백업 남기고 원본 반영 |
| 회의록·스캔 문서 요약 | docx·hwpx·pdf·txt·md·이미지(로컬 OCR)를 사람이 한 번 검토·공개한 뒤에만 Claude가 읽음 |
| Claude for Excel로 작업 | 가명화된 Excel 사본을 만들어 열고, 고친 셀만 복원해 승인 대기로 |
| 여러 파일 맞춰 보기 | 같은 사람은 어느 파일에서든 같은 토큰(비밀키 HMAC) |

MCP 도구는 9개입니다: `list_files`, `read_file`, `search`, `apply_edits`, `create_file`, `move_file`, `set_tags`, `list_changes`, `open_settings_window`. **실명을 돌려주는 도구는 일부러 없고**, 원본을 바꾸는 도구는 모두 승인 대기열에 넣기만 합니다.

## 안전 원칙

1. MCP 응답에 실명·원본 값이 들어가지 않습니다. 모든 응답은 나가기 직전 출력 가드(1등급 번호 패턴 + 매핑표 실값)를 통과합니다.
2. 원본을 직접 덮어쓰지 않습니다. 사본 → 전·후 비교 → 사람 승인 → 백업 후 반영.
3. 주민·외국인등록번호, 여권·운전면허번호, 계좌·카드번호, 비밀번호는 항상 토큰화하고(사업자등록번호도 토큰화), 건강·장애 등 민감정보 열은 기본 차단합니다.
4. 토큰은 비밀키 HMAC으로 만듭니다(키 없는 해시는 전수 대입으로 되돌릴 수 있어 쓰지 않음).
5. 매핑표는 암호화(Fernet)해 작업 폴더에 따로 두고, 키는 OS 키 저장소(macOS 키체인·Windows 자격 증명 관리자)에 둡니다.
6. 복원할 때 매핑표에 없거나 깨진 토큰이 하나라도 있으면 수정안 전체를 거부합니다(AI가 지어낸 사람 방지).
7. 파일명·시트명·셀 메모·머리글·각주 같은 숨은 자리도 가립니다.
8. 모든 호출은 값 없이(시각·도구·건수만) 감사 로그에 남습니다.

**이 도구가 막지 못하는 것**: 채팅창에 파일을 직접 첨부하거나, 같은 채팅에서 파일을 직접 여는 다른 도구(범용 파일시스템 MCP 등)를 켜 두면 가명화를 거치지 않습니다. 설정 창이 이런 도구와 위험한 폴더 이름을 찾아 경고합니다.

## 설치 (Claude Desktop 확장)

필요한 것: [Claude Desktop](https://claude.ai/download), [uv](https://docs.astral.sh/uv/getting-started/installation/)(Python 3.12를 알아서 받습니다).

1. [릴리스](https://github.com/dongjukim-79/pseudonymizer-mcp/releases/latest)에서 `pseudonymizer-<버전>.mcpb`를 내려받습니다.
2. 파일을 더블클릭하거나 Claude Desktop 설정 → 확장 프로그램에 끌어다 놓고 **설치**합니다.
3. **원본 폴더**(가명화할 파일)와 **작업 폴더**(매핑표·사본·로그)를 고릅니다. 둘은 서로 다른 폴더, OneDrive·iCloud 같은 동기화 폴더 밖이 좋습니다.
4. 확장이 **켜져 있는지** 확인합니다. 처음 켤 때 키체인 창이 뜨면 "항상 허용".
5. 처음 확인 화면(내 PC에만 뜨는 창)이 열리면 경고를 확인하고 「확인 완료」.

그다음 채팅에서: "가명화 폴더에 어떤 파일 있어?" → "명부 열어서 보수월액 상위 5명 알려줘" → "1위 직급을 부장으로 바꿔줘" → "설정 창 열어줘"에서 승인.

**키 백업**: 키를 잃으면 매핑표를 풀 수 없어 복원이 불가능합니다. 터미널에서 백업해 작업 폴더 **밖**(USB·암호화 저장소)에 보관하세요. 확장으로 설치했다면(macOS):

```bash
uv run --directory "$HOME/Library/Application Support/Claude/Claude Extensions/local.mcpb.pseudonymizer-contributors.pseudonymizer" pseudo backup-keys ~/pseudonymizer-keys.json
```

## 직접 실행 (개발·터미널)

```bash
git clone https://github.com/dongjukim-79/pseudonymizer-mcp.git
cd pseudonymizer-mcp
uv sync
uv run pytest -q                                   # 테스트
uv run python fixtures/make_fake_roster.py workspace/originals   # 합성 데이터(가짜 주민번호는 체크섬이 틀리게)
uv run pseudo init                                 # 키·작업 폴더 만들기
uv run pseudo ui                                   # 127.0.0.1 설정 창
```

| 명령 | 하는 일 |
|---|---|
| `pseudo scan <파일>` | 열별 처리 방식·탐지 건수 미리보기(값은 안 보임) |
| `pseudo lookup <실명 또는 토큰>` | 실명 ↔ 토큰 (터미널에만) |
| `pseudo changes` · `diff <ID>` · `approve <ID>` · `reject <ID>` | 승인 대기열 |
| `pseudo excel-export` · `excel-import` | Claude for Excel용 가명화 사본 |
| `pseudo claude-code <폴더>` | Claude Code용 차단 설정 묶음(가명화 MCP 도구만 허용) |
| `pseudo bench` | 합성 데이터 탐지 성능(정밀도·재현율) |
| `pseudo log` | 감사 로그 |
| `pseudo backup-keys` · `restore-keys` | 키 백업·복구 |

MCP 서버만 직접 등록하려면 `claude_desktop_config.json`의 `mcpServers`에:

```json
"pseudonymizer": {
  "command": "uv",
  "args": ["--directory", "/path/to/pseudonymizer-mcp", "run", "pseudonymizer-mcp"],
  "env": { "PSEUDO_ROOT": "/path/to/원본", "PSEUDO_WORKSPACE": "/path/to/작업" }
}
```

확장 파일 만들기: `uv run python scripts/build_mcpb.py` (node 필요) → `dist/pseudonymizer-<버전>.mcpb`.

열 이름별 처리 방식(tokenize·derive·generalize·drop·keep)은 [policy.yaml](policy.yaml)에서 바꿉니다.

## 알려진 한계

- 자유 서술(비고란·문서 본문) 속 이름은 매핑표에 있는 이름과 한국어 이름 탐지기(ko-pii)가 찾은 것만 가립니다. 그래서 문서는 사람이 검토한 뒤 공개합니다. "병가" 같은 민감 서술은 탐지하지 못합니다.
- 기존 docx·hwpx 문서는 고치지 않습니다. AI는 고친 내용을 새 문서로 만듭니다.
- xlsx 사본은 openpyxl로 다시 저장하므로 차트·이미지·일부 서식이 빠질 수 있습니다.
- 동명이인은 같은 이름 토큰이 됩니다(주민 토큰으로 구분).
- 설정 창에는 실명이 보입니다. 브라우저 AI 확장이 그 탭을 읽게 하지 마세요.
- OCR은 macOS(Apple Vision)만, Claude Code 묶음은 macOS만 지원합니다.

## 문서

| 문서 | 내용 |
|---|---|
| [docs/00_background.md](docs/00_background.md) | 배경과 결정 |
| [docs/01_legal-basis.md](docs/01_legal-basis.md) | 무엇을 가려야 하나 — 개인정보 보호법·개인정보위 안내서 기준 |
| [docs/02_architecture.md](docs/02_architecture.md) | 보안 경계와 구조 |
| [docs/03_pseudonymization-methods.md](docs/03_pseudonymization-methods.md) | 가명화 기법 |
| [docs/04_mvp-spec.md](docs/04_mvp-spec.md) | 1단계 명세·합격 기준 |
| [docs/05_mvp-review.md](docs/05_mvp-review.md) | Claude Desktop 실시연 리뷰 |
| [docs/06_settings-ui-and-tools.md](docs/06_settings-ui-and-tools.md) | 설정 창·도구·승인 대기열 |
| [docs/07_oss-survey.md](docs/07_oss-survey.md) | 비슷한 오픈소스 조사 |
| [docs/08_windows.md](docs/08_windows.md) | Windows 지원 |
| [CLAUDE.md](CLAUDE.md) | Claude Code로 이 저장소를 개발할 때의 지침 |

## 참고·감사

- [Marker-Inc-Korea/ko-pii](https://github.com/Marker-Inc-Korea/ko-pii) (MIT) — 한국어 이름·주소 탐지, 의존성으로 사용
- [LeeGyeongPil/ko-pii-roundtrip](https://github.com/LeeGyeongPil/ko-pii-roundtrip) — 복원 뒤 조사 교정 아이디어
- [parkjui92/deident](https://github.com/parkjui92/deident) — 숨은 자리 점검 목록
- [back2zion/ko-pii-guard](https://github.com/back2zion/ko-pii-guard) — 합성 벤치·파일명 사례
- 개인정보보호위원회 「생성형 인공지능(AI) 개발·활용을 위한 개인정보 처리 안내서」(2025.8)

## 라이선스와 주의

[MIT](LICENSE) © 2026 Kim DongJu

이 저장소의 법적 판단 부분은 법률 자문이 아닙니다. 기관 업무에 쓰려면 소속 기관의 개인정보 보호책임자(CPO) 검토를 거치세요. 이 저장소에는 합성 데이터만 있습니다 — 실제 개인정보를 이슈·PR에 올리지 마세요.

<!-- family:start -->
## 함께 만든 도구

같은 제작자(Kim DongJu)가 만들어 공개한 도구입니다.

- **[UWIN MCP](https://github.com/dongjukim-79/uwin-mcp-dist)** — UWIN ERP 업무를 AI 앱에 말로 시키는 자동화 도구 — 품의·예산·출장 등 저장까지 · [소개 페이지](https://dongjukim-79.github.io/uwin-mcp-dist/intro.html)
- **[울산대 규정 MCP](https://github.com/dongjukim-79/uou-rule-mcp)** — 울산대학교 현행 규정 전체를 AI에서 조문 근거로 검색·인용하는 MCP 서버 · [소개 페이지](https://dongjukim-79.github.io/uou-rule-mcp/)
- **[행사의 여왕](https://github.com/dongjukim-79/UOU_Event_Helper)** — 학교 행사(세미나·공유회·경진대회)의 행정 산출물을 계획부터 결과보고까지 만드는 로컬 웹앱
- **[주차등록 자동화 도우미](https://github.com/dongjukim-79/uou-parking-helper)** — QR로 모은 행사 참석자 차량번호를 nicepark 웹할인시스템에 일괄 등록하는 프로그램 · [소개 페이지](https://dongjukim-79.github.io/uou-parking-helper/)
- **[나만의 AI 비서 만들기](https://github.com/dongjukim-79/my-ai-secretary-guide)** — 프롬프트 하나를 붙여 넣으면 인터뷰부터 시작해 내 업무 비서를 만들어 주는 안내서 · [소개 페이지](https://dongjukim-79.github.io/my-ai-secretary-guide/)
- **[AI 에이전트 클러스터 시작 꾸러미](https://github.com/dongjukim-79/agent-cluster-kit)** — 여러 대의 컴퓨터에 있는 Claude를 지식 저장소와 작업 위임으로 묶는 설계서와 템플릿
- **[UOU 디자인 문법 (정본)](https://github.com/dongjukim-79/uou-design-md)** — 울산대 업무용 화면·문서·홍보물 디자인 규칙(DESIGN-UOU.md)과 학교 로고 SVG
- **[UOU 디자인 문법 · 울리니 공식형](https://github.com/dongjukim-79/uou-design-ulrinee-classic)** — 정본 디자인 문법 + 공식 마스코트 울리니(공식형)
- **[UOU 디자인 문법 · 울리니 모던형](https://github.com/dongjukim-79/uou-design-ulrinee-modern)** — 모던형 디자인 문법 + 공식 마스코트 울리니
<!-- family:end -->
