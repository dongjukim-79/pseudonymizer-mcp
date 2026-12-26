# 07. GitHub 유사 오픈소스 조사 (2026-11-28)

> 조사 방법: 5개 각도(MCP PII 서버, 가역 프록시·라이브러리, Presidio 계열, 한국어 PII, 로컬 데스크톱 도구)로 검색해 후보 50건을 모으고, 중복을 뺀 37건을 저장소를 직접 열어 확인했다. 별 수·최근 활동은 조사 시점 값이다. 코드를 가져다 쓰기 전에 라이선스를 다시 확인한다.

## 1. 한 줄 결론

우리 프로젝트의 조합을 모두 갖춘 공개 프로젝트는 찾지 못했다. 조합은 다음 다섯 가지다.
- 로컬 가역 가명화
- MCP 서버
- 파일에 쓴 수정안을 복원해 사본에 저장
- 사람 승인 뒤 원본 반영
- 한국 주민등록번호 처리

부분적으로 겹치는 프로젝트는 많다. 가장 가까운 것은 `parkjui92/deident`다. 한국 문서 처리, 가명 사본, 로컬 복원을 갖췄지만 MCP가 아니고 매핑이 평문이다. MCP 쪽에서 가장 가까운 것은 `ovitrac/CloakMCP`다. 결정적 태그, Fernet vault, 로컬 복원을 갖췄지만 비밀정보 중심이고 승인 절차가 없다.

MCP PII 서버 대부분은 `unmask`·`desanitize` 같은 복원 도구가 실값을 MCP 응답으로 돌려준다. 이 점이 우리 절대 규칙 1(MCP 응답에 실명 금지)과 정면으로 다르다.

## 2. 가장 가까운 5개

| 이름 | 무엇 | 복원 | MCP | 파일 형식 | 한국어 | 별 | 최근 활동 | 라이선스 |
|---|---|---|---|---|---|---|---|---|
| [parkjui92/deident](https://github.com/parkjui92/deident) | 한국 문서의 민감정보를 같은 사람은 같은 가명으로 바꾸고, 서식을 유지한 사본을 만들어 재검사 게이트를 거친다. CLI 순서는 guard, scan, apply, restore | 됨. `_private/mapping.json`(권한 700)으로 `_private/restored/`에만 복원. 매핑은 평문 JSON | 아님 | hwpx, hwp, docx, pptx, xlsx, pdf(일부), md | 한국어 전용 | 2 | 2026-10-12 | MIT |
| [ovitrac/CloakMCP](https://github.com/ovitrac/CloakMCP) | 코드·텍스트 속 비밀정보를 결정적 태그로 바꾸는 로컬 우선 정제기. MCP 도구 6개와 Claude Code 훅 제공 | 됨. Fernet 암호화 vault로 로컬에서 unpack | 맞음 | 소스 코드·텍스트(디렉터리 단위) | 없음 | 8 | 2026-03-04 | MIT |
| [ChoHyeonChan/maskingtape](https://github.com/ChoHyeonChan/maskingtape) | 규칙과 로컬 LLM(Ollama)을 함께 쓰는 한국어 비식별화 엔진. 라이브러리, CLI, MCP, REST, 데스크톱 앱으로 제공 | 안 됨. 일부러 복원 수단을 두지 않았다 | 맞음. `anonymize_file`은 경로와 건수만 반환 | 텍스트, docx, 이미지, pdf(텍스트 추출) | 강함(주민번호 체크섬 포함) | 9 | 2026-11-01 | Apache-2.0 |
| [matinfo-tech/pii-airlock](https://github.com/matinfo-tech/pii-airlock) | Presidio 기반 로컬 scrub/restore 도구. CLI, 게이트웨이, Claude Code·Copilot 훅으로 쓰고 팀 정책 trust 절차가 있다 | 됨. 암호화한 매핑 파일로 응답 복원 | 아님 | text, CSV, JSON, Word, PDF | 언급 없음(미확인) | 4 | 2026-11-21 | MIT |
| [ma2za/pseudonymize](https://github.com/ma2za/pseudonymize) | 의존성 없는 Python 가명화 툴킷. 토큰 모드 여러 개와 원본을 건드리지 않는 atomic safe-copy 출력 제공 | 됨(옵트인). HMAC-SHA256 결정적 모드로 `result.restore()`. 키 저장이나 vault는 없다 | 아님 | TXT, MD, JSON, CSV. extras로 PDF, docx, xlsx, pptx, OCR | 없음 | 3 | 2026-10-13 | Apache-2.0 |

## 3. 범주별 나머지

### MCP PII 서버
- [woladi/pseudonym-mcp](https://github.com/woladi/pseudonym-mcp): TS 서버로 mask/unmask를 제공하고 EU 12개 로케일 체크섬을 쓴다. 매핑은 세션 메모리에만 두고 `unmask`가 실값을 AI에 돌려준다. 별 2, 2026-09-04, MIT.
- [mattwagstaff/mcp-pii-guard-au](https://github.com/mattwagstaff/mcp-pii-guard-au): Presidio 기반이며 호주 TFN·Medicare 체크섬을 쓴다. 감사 로그에 실값을 남기지 않고 도구는 5개로 제한했다. 복원은 세션 메모리 안에서만 된다. 별 1, 2026-03-29, MIT.
- [PasqualePillitteri/claude-privacy-tool](https://github.com/PasqualePillitteri/claude-privacy-tool): Claude Code 훅과 Claude Desktop MCP를 함께 제공하고 config를 자동 등록한다. `desanitize`가 실명을 돌려주고 매핑은 평문(0600)이다. 별 26, 2026-04-23, MIT.
- [rinava/umbryn-mcp](https://github.com/rinava/umbryn-mcp): redact/restore/detect 3개 도구를 fail-closed로 운용한다. `token_map`을 도구 인자로 넘기는 구조다. 별 0, 2026-11-23, MIT.
- [cloakllm/cloakllm-mcp](https://github.com/cloakllm/cloakllm-mcp): sanitize/desanitize/analyze 도구와 감사 로그 디렉터리(환경변수로 지정)를 둔다. 복원한 원문을 AI에 반환한다. 별 0, 2026-10-08, MIT.
- [kofi-sketch/pii-anonymizer-mcp](https://github.com/kofi-sketch/pii-anonymizer-mcp): Node 서버로 탐지기 30여 종과 읽기 전용 scan 모드를 갖췄다. 별 1, 2026-03-17, 라이선스 없음.
- [czangyeob/mcp-pii-tools](https://github.com/czangyeob/mcp-pii-tools): 한국어 PII를 다루지만 탐지를 OpenAI(GPT-4o)에 맡기므로 로컬 원칙에 맞지 않는다. 별 1, 2025-09-10, 라이선스 없음.
- [gbrigandi/mcp-server-conceal](https://github.com/gbrigandi/mcp-server-conceal): 다른 MCP 앞에 끼우는 Rust 프록시로 가짜 값으로 치환한다. 매핑 SQLite는 암호화하지 않았다. 별 18, 2025-07-24, MIT.
- [enkryptai/secure-mcp-gateway](https://github.com/enkryptai/secure-mcp-gateway): 여러 MCP 앞에 두는 관리자용 게이트웨이(가드레일, PII 마스킹)다. 클라우드 정책에 의존할 수 있다. 별 60, 2026-11-20, Apache-2.0.
- [cmalpass/mcp-presidio](https://github.com/cmalpass/mcp-presidio): Presidio 래퍼다. README에 "도구 인자로 원문을 넘기면 이미 LLM에 간 것"이라는 경고가 있다. 별 0, 2025-12-10, MIT.

### 가역 프록시·라이브러리
- [sgasser/pasteguard](https://github.com/sgasser/pasteguard): base URL을 바꿔 끼우는 로컬 프록시로, 플레이스홀더로 가렸다가 응답에서 복원한다. 별 845, 2026-11-27, Apache-2.0.
- [dataiku/kiji-proxy](https://github.com/dataiku/kiji-proxy): Go 프록시로 로컬 모델 탐지와 응답 복원을 하고, 매핑 암호화는 선택 사항이다. 별 459, 2026-11-24, Apache-2.0.
- [crp4222/PrivAiTe](https://github.com/crp4222/PrivAiTe): 에이전트 CLI용 프록시로 스트리밍 응답까지 복원한다. "모델이 값을 지어내면 복원 불가"라는 한계를 README에 적었다. 별 72, 2026-11-22, BSD-3-Clause.
- [lBroth/nullpii](https://github.com/lBroth/nullpii): npm 라이브러리이자 게이트웨이다. 실값은 허용 목록(`restoreTools`)에 든 로컬 파일 도구에만 돌려준다. 별 1, 2026-11-15, Apache-2.0.
- [protectai/llm-guard](https://github.com/protectai/llm-guard): Anonymize와 Deanonymize 스캐너를 짝지어 쓰는 구조이고 vault는 메모리에 둔다. 보관(archived) 상태다. 별 3.2k, 2026-07-08, MIT.
- [langchain-ai/langchain-experimental](https://github.com/langchain-ai/langchain-experimental): PresidioReversibleAnonymizer를 제공하고 퍼지 매칭으로 복원한다. 보관 상태다. 별 103, 2026-05-22, MIT.
- [hongss-byte/HKDeID](https://github.com/hongss-byte/HKDeID): 의료 xlsx를 서식·수식을 유지한 채 비밀키 HMAC으로 가명화하고, 설정은 YAML로 받는다. 복원은 안 된다. 별 1, 2026-07-23, MIT.

### Presidio 계열
- [data-privacy-stack/presidio](https://github.com/data-privacy-stack/presidio) (구 microsoft/presidio): Analyzer와 Anonymizer로 이뤄진 사실상 표준 프레임워크다. **2026-01부터 한국 인식기 5종(주민·외국인등록·사업자등록·여권·운전면허)이 기본으로 들어 있다**(처음 조사 때는 "직접 추가해야 한다"고 적었으나 틀림). 별 12,805, v2.2.366(2026-10), MIT. 상세 비교는 6절.
- [back2zion/ko-pii-guard](https://github.com/back2zion/ko-pii-guard): Presidio에 한국 주민번호·사업자번호·이름 인식기를 붙이고 K-PII-Bench 합성 벤치마크를 공개했다. 별 1, 2026-10-13, Apache-2.0.
- [DochertyDev/Redact-Flow](https://github.com/DochertyDev/Redact-Flow): Presidio 기반 로컬 웹앱으로 가명화, 검토, 복원을 단계별 화면으로 진행한다. 별 1, 2026-07-18, MIT.

### 한국어 PII
- [Marker-Inc-Korea/ko-pii](https://github.com/Marker-Inc-Korea/ko-pii): 한국어 라벨 33개, 라벨별 정책 프로필, tokenize와 Vault 복원, 값 없는 설명 보고서를 제공한다. 별 107, 2026-11-18, MIT.
- [LeeGyeongPil/ko-pii-roundtrip](https://github.com/LeeGyeongPil/ko-pii-roundtrip): TS 라이브러리로 `[이름_1]` 형식 가역 가명과 복원 뒤 조사 교정, 스트리밍 버퍼를 제공한다. 별 0, 2026-11-18, MIT.
- [minBuild/llm-pii-gateway](https://github.com/minBuild/llm-pii-gateway): LiteLLM 게이트웨이로 한국 PII를 가역 마스킹하고, 로그에 PII가 남지 않는지 테스트로 강제한다. 별 0, 2026-07-24, 라이선스 미표기.
- [asdqweasdzxcasd/korean-pii-gateway](https://github.com/asdqweasdzxcasd/korean-pii-gateway): 마스킹·차단 게이트웨이로 Anthropic 네이티브 모드와 JSONL 감사 로그를 갖췄다. 별 0, 2026-08-11, 라이선스 미표기.
- [skan0779/korean-pii](https://github.com/skan0779/korean-pii): 폐쇄망 CPU용 FastAPI 서비스로 KoELECTRA NER과 OCR을 쓴다. 고유식별정보는 단독 탐지만으로 차단한다. 별 3, 2026-04-06, Apache-2.0.
- [LRTK-CODER/DIL-Project](https://github.com/LRTK-CODER/DIL-Project): 개인정보위 가명정보 가이드라인의 기법을 구현한 라이브러리다. 2021년 이후 멈췄고 키 없는 SHA-256을 쓴다. 별 7, 2021-11-07, MIT.

### 로컬 데스크톱·브라우저 도구 및 기타
- [PEACH-Research-Lab/Rescriber](https://github.com/PEACH-Research-Lab/Rescriber): 브라우저 확장으로, 사용자가 항목별로 placeholder 치환을 고르고 답변을 화면에서 복원해 보여 준다. 별 19, 2026-05-26, MIT.
- [Clearform-Labs/Redact](https://github.com/Clearform-Labs/Redact): Chrome 확장으로 붙여넣기 단계에서 차단·경고한다. 복원은 없다. 별 7, 2026-06-03, PolyForm Noncommercial.
- [arx-deidentifier/arx](https://github.com/arx-deidentifier/arx): 표 데이터 통계적 익명화(k-익명성 등) 도구다. 복원은 없다. 별 741, 2025-10-01, Apache-2.0.

## 4. 가져다 쓰거나 참고할 점

1. **숨은 자리 목록과 재검사 게이트(deident)**: deident가 다루는 시트명, 정의된 이름, 셀 메모, 문서 속성, 도형 대체 텍스트, 차트 속 엑셀, 압축 속 압축 목록을 우리 핸들러 점검표로 가져온다. "매핑에 오른 원값이 사본 어디에든 남았는지" 재검사하는 단계는 출력 가드와 문서 검토 공개 단계에 그대로 넣을 만하다. 참조로 쓰이는 자리(시트명 등)에 괄호 없는 가명을 쓰는 규칙도 검토 대상이다.
2. **한국어 탐지 보강(ko-pii)**: MIT라 의존성으로 들일 수 있다. 한국어 이름·주소 탐지기와 33개 라벨 체계를 2단계 자유 서술 탐지의 1차 백엔드로 붙이고, 로컬 LLM은 보조로 둔다.
3. **복원 뒤 조사 교정(ko-pii-roundtrip)**: 토큰 뒤 은/는·이/가를 실명 받침에 맞게 고치는 처리를 `restore.py`에 추가한다. docx·hwpx 서술문을 복원할 때 특히 필요하다.
4. **탐지기 인터페이스(Presidio)**: 우리 `detectors.py`를 Presidio의 `EntityRecognizer` 형태(문맥 단어로 점수 보정)로 맞춰 두면 Presidio 인식기나 `ko-pii-guard` 인식기를 교체해 끼울 수 있다.
5. **감사 로그 무유출 테스트(llm-pii-gateway, mcp-pii-guard-au)**: 합성 데이터로 전 경로를 돌린 뒤 로그·메트릭 파일에 원값 문자열이 없는지 확인하는 pytest를 합격 기준에 넣는다.
6. **팀 공유 정책 trust 절차(pii-airlock)**: 공유된 `policy.yaml`이 들어와도 사용자가 trust를 실행하기 전에는 보호를 강화하는 변경만 적용한다. 동료가 보내 온 정책으로 보호가 약해지는 것을 막는다.
7. **실값 반환 허용 목록(nullpii)**: 실값은 로컬 파일 쓰기에만 쓰고 MCP 응답에는 절대 싣지 않는다는 원칙을 코드 수준의 허용 목록(sink 목록)으로 명시한다.
8. **디렉터리 단위 pack/unpack(CloakMCP)**: 3단계 폴더 동기화 앱(원본 → 작업본)을 설계할 때 참고한다.
9. **safe-copy 출력과 문서 블록 표현(ma2za/pseudonymize)**: atomic 쓰기와, 문서를 블록과 위치 정보로 표현하는 계층을 docx·hwpx 서식 조각 처리에 참고한다.
10. **정규화 후 해시(HKDeID)**: `S0001`과 `1`처럼 같은 값이 다른 토큰으로 갈라지는 문제를 막도록 토큰화 전 정규화 규칙을 점검한다. 수식 보존 처리도 xlsx 핸들러 점검에 참고한다.
11. **합성 벤치마크와 파일명 탐지(ko-pii-guard)**: K-PII-Bench처럼 합성 탐지 벤치를 만들고, `김철수_이력서.pdf` 같은 파일명 사례를 규칙 8 테스트에 넣는다.
12. **문서화 근거로 쓸 인용**:
    - mcp-presidio: "인자로 원문을 넘기면 이미 유출"
    - pii-airlock: "훅은 도구 출력을 못 본다"
    - PrivAiTe: "모델이 지어낸 값은 복원 불가"

    세 가지 모두 우리가 MCP 경계에서 파일 경로만 받고 모르는 토큰이 나오면 복원을 중단하는 이유를 뒷받침한다. `docs/02_architecture.md`에 "다른 방식과 비교" 절로 넣을 만하다.
13. **인증정보 정규식(Clearform Redact)**: API 키, JWT, DB 접속 문자열 패턴을 1등급 "비밀번호·인증정보" 탐지기에 참고한다. 라이선스가 비상업용이므로 코드는 가져오지 말고 패턴만 참고한다.

## 5. 차별점과 빠진 점

### 우리만의 차별점
- **실값이 MCP 응답에 나가지 않는다.** 조사한 MCP 서버 대부분(pseudonym-mcp, cloakllm, claude-privacy-tool, pii-anonymizer, mcp-pii-tools)은 복원 도구가 실명을 AI에 돌려준다. 우리는 복원을 로컬 사본에만 한다.
- **파일에 쓴 수정안을 검증하고 복원한 뒤 사람 승인을 거쳐 원본에 반영한다.** 사본, 백업, diff, `pseudo approve`로 이어지는 흐름을 갖춘 프로젝트는 없었다. 대부분 텍스트 왕복이나 읽기 전용 가명 사본만 만든다.
- **영속 암호화 vault와 OS 키체인 키를 함께 쓴다.** 다른 프로젝트의 매핑은 대부분 메모리 전용이거나 평문 파일(deident, claude-privacy-tool, conceal)이다. 암호화를 선택 사항으로 둔 곳도 있다(kiji, ko-pii). CloakMCP만 Fernet을 쓴다.
- **모르는 토큰이나 깨진 토큰이 나오면 엄격히 중단한다.** langchain은 퍼지 매칭으로 복원하고 PrivAiTe는 지어낸 값을 막지 못한다고 스스로 밝혔다.
- **한국 맥락을 처리한다.** 주민번호 체크섬, 만 나이·성별 파생, hwpx 지원, 2등급 민감정보 차단(drop), 국내 법령 등급표를 모두 갖춘 MCP는 없었다.
- **xlsx·csv 셀 주소 단위로 읽고 쓰며, 파일명과 시트명도 가명화한다.**

### 우리에게 빠졌거나 약한 점

> 2026-12-27 기준 표시: ✅ 이후 해결, 나머지는 그대로.

- ✅ **자유 서술 속 한국어 이름 탐지**(ko-pii, 2026-11-28). 처음 조사 때는 아직 2단계 과제였다. ko-pii, maskingtape, korean-pii(KoELECTRA)는 이미 갖췄다.
- ✅ **OCR**(Apple Vision, 2026-11-28, macOS만). 처음 조사 때는 스캔 PDF와 이미지를 처리하지 못했다. korean-pii, HideMyData, maskingtape는 OCR을 쓴다.
- **채팅창 직접 첨부·붙여넣기 경로 보호**: MCP 밖 경로라 막을 수 없다. 브라우저 확장(Rescriber, Redact)이나 프록시(pasteguard, korean-pii-gateway)가 보완책이 될 수 있다. 다만 Claude Desktop 구독 앱에는 프록시를 끼울 수 없다.
- ✅ **탐지 성능 지표**(`pseudo bench`, 2026-11-28). 처음 조사 때는 공개 벤치마크나 F1 같은 탐지 성능 수치가 없다(ko-pii-guard 참고).
- **재식별 위험 측정**: k-익명성 같은 정량 지표가 없다(ARX 참고).
- ✅ **배포 편의**(`.mcpb`·설정 창 등록, 2026-11-28; GitHub 공개 2026-12-21). 처음 조사 때는 `.mcpb`와 config 자동 등록이 없었다(claude-privacy-tool 설치 스크립트, cloakllm의 uvx 배포 참고).
- **다른 MCP 앞에 끼우는 프록시 모드**: 범용 MCP를 보호하는 기능이 없다(mcp-server-conceal, secure-mcp-gateway 참고).
- **스트리밍 중 쪼개진 토큰 처리**: 지금 구조에서는 필요 없지만, 2단계 이후 텍스트 응답을 복원하게 되면 필요하다(ko-pii-roundtrip, PrivAiTe 참고).

## 6. Presidio와 비교 (2026-12-27)

Presidio는 개인정보를 찾아 가리는 **부품(라이브러리·Docker 서비스)**이고, 가명화 MCP는 Claude Desktop에 붙는 **완성품**이다. 경쟁보다는 보완 관계다.

| 항목 | Presidio | 가명화 MCP |
|---|---|---|
| 형태 | 파이썬 라이브러리·Docker. 화면·MCP 없음 | Claude Desktop 확장(MCP) + 로컬 설정 창 + CLI |
| 한국어 번호 | 주민·외국인등록·사업자등록·여권·운전면허 인식기 기본 | 주민·외국인등록·여권·운전면허·사업자등록(2026-12-27)·계좌·카드·전화·비밀번호 |
| 2020.10 이후 주민번호 | 체크섬이 안 맞아도 잡는다(검증 실패 시 None) | 같다(체크섬 요구 안 함) |
| 한국어 이름·주소 | 영어 위주 NER. 한국어 모델은 직접 구성 | ko-pii + 매핑표 이름 + 사람 검토 |
| 복원 | AES encrypt/decrypt 연산뿐(암호문이 글에 들어감). 매핑표·검증·승인 없음 | HMAC 결정적 토큰 + 암호화 매핑표, 모르는 토큰 거부, 사본·승인 후 반영 |
| 같은 값 = 같은 토큰 | hash 연산은 SHA-256/512 + 솔트(지정하지 않으면 실행마다 다름) | 비밀키 HMAC으로 항상 같은 토큰 |
| 파일 | presidio-structured는 DataFrame·JSON. xlsx·docx·hwpx 파일과 숨은 자리는 직접 | xlsx·csv·docx·hwpx·pdf·이미지, 셀 메모·파일명 등 숨은 자리 |
| AI로 나가는 길 | 범위 밖(호출하는 쪽 책임) | 출력 가드, 실명 조회 도구 없음, 다른 파일 도구 경고 |
| 성숙도 | 대규모 사용, CI, OpenSSF 배지 | 1인 개발 베타 |

가져온 것·가져올 것:
- ✅ **사업자등록번호 탐지**(2026-12-27): Presidio `KrBrnRecognizer`에 있고 우리에게 없던 것. 검증 숫자로 확인, 하이픈 없는 10자리는 `사업자` 문맥이 있을 때만. 벤치 정밀도·재현율 1.000.
- 문맥 단어로 점수 보정(Presidio `context`): 계좌 문맥 규칙처럼 다른 번호에도 넓힐 수 있다.
- 탐지기 교체 구조: 4절 「가져다 쓰거나 참고할 점」 4번 그대로.
- 들이지 않을 것: 실제처럼 보이는 가짜 값으로 바꾸기(`ahds_surrogate`) — 실존 인물과 헷갈리고 복원 검증이 어려워진다.

**라이선스 주의**: mcp-pii-tools, pii-anonymizer-mcp, llm-pii-gateway, korean-pii-gateway는 라이선스가 없어 코드를 가져다 쓸 수 없다. HideMyData는 GPL-3.0, Clearform Redact는 비상업용이라 코드 재사용을 피해야 한다.
