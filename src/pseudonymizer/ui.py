"""로컬 설정 창 (`pseudo ui`). 127.0.0.1 전용, 실명이 보이는 화면이다.

보안:
- 127.0.0.1에만 연다.
- 실행할 때마다 새 비밀값을 만들어 첫 URL(?t=…)로 넘기고, 이후에는 HttpOnly·SameSite=Strict 쿠키로 확인한다.
- Host 헤더가 127.0.0.1/localhost가 아니면 거부한다(DNS 리바인딩 방지). POST는 Origin도 확인한다(CSRF 방지).
- 자바스크립트를 쓰지 않는다(순수 폼). CSP로 외부 리소스·스크립트를 막는다.
- 이 탭을 브라우저 AI 확장이 읽게 하지 않는다(화면에 실명이 있다).
"""

from __future__ import annotations

import hmac
import html
import json
import secrets
import shutil
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from starlette.routing import Route

from . import tags as ftags
from .config import PROJECT_ROOT, Config, is_bundle
from .paths import claude_config as claude_config_path

FILER = "탐색기" if sys.platform.startswith("win") else "Finder"   # 파일 보기 버튼 이름
KEYSTORE = "자격 증명 관리자" if sys.platform.startswith("win") else "키체인"
from .handlers import docs_handler, is_document, is_tabular
from .llm_detect import LLMError, endpoint, suggest_names
from .policy import Policy
from .service import Service, ToolError, _sha256

COOKIE = "pseudo_ui"
TYPE_CLASS = {"주민": "t-rrn", "전화": "t-phone", "이메일": "t-mail", "카드": "t-card", "계좌": "t-acct", "이름": "t-name", "기타": "t-etc", "주소": "t-name", "의심": "t-sus"}
STATUS = {"auto": ("자동", "ok"), "published": ("공개", "ok"), "pending": ("검토 대기", "warn"),
          "changed": ("변경됨 · 재검토", "warn"), "excluded": ("AI에서 제외", "off")}
KIND = {"edit_cells": "셀 수정", "create_file": "새 파일", "move": "이동·이름 변경", "tag": "태그"}

CSS = """
:root{--bg:#f6f5f2;--card:#fff;--ink:#1d1d1f;--mute:#6b6b70;--line:#e4e2dd;--acc:#2f5d8a;--ok:#2e7d4f;--warn:#a6620c;--bad:#b3261e;--off:#8a8a8f}
@media (prefers-color-scheme:dark){:root{--bg:#18181a;--card:#222225;--ink:#ececee;--mute:#9a9aa0;--line:#38383c;--acc:#7fb0e0;--ok:#6cc08b;--warn:#e0a458;--bad:#ef8a80;--off:#8a8a8f}}
*{box-sizing:border-box}body{margin:0;font:15px/1.55 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo",sans-serif;background:var(--bg);color:var(--ink)}
header{display:flex;align-items:center;gap:24px;padding:14px 28px;border-bottom:1px solid var(--line);background:var(--card);position:sticky;top:0}
header b{font-size:16px}nav a{color:var(--mute);text-decoration:none;margin-right:18px}nav a.on{color:var(--ink);font-weight:600}
main{max-width:1180px;margin:0 auto;padding:24px 28px 60px}h1{font-size:22px;margin:4px 0 18px}h2{font-size:17px;margin:28px 0 10px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px}
.card .k{color:var(--mute);font-size:13px}.card .v{font-size:20px;font-weight:600;margin:4px 0 10px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
th,td{text-align:left;padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:top}th{font-size:13px;color:var(--mute);font-weight:500}
tr:last-child td{border-bottom:0}.mono{font-family:ui-monospace,Menlo,monospace;font-size:13px}
.badge{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;border:1px solid currentColor}
.ok{color:var(--ok)}.warn{color:var(--warn)}.bad{color:var(--bad)}.off{color:var(--off)}.mute{color:var(--mute)}
button,.btn{font:inherit;padding:6px 14px;border-radius:7px;border:1px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer;text-decoration:none;display:inline-block}
button.pri{background:var(--acc);border-color:var(--acc);color:#fff}button.danger{color:var(--bad)}
form.inline{display:inline}input[type=text],textarea,select{font:inherit;padding:7px 10px;border:1px solid var(--line);border-radius:7px;background:var(--card);color:var(--ink)}
textarea{width:100%}.flash{padding:10px 14px;border-radius:8px;margin-bottom:16px;border:1px solid var(--line);background:var(--card)}
.flash.err{border-color:var(--bad);color:var(--bad)}.two{display:grid;grid-template-columns:1fr 1fr;gap:0}
.two>div{padding:8px 12px;border-bottom:1px solid var(--line);white-space:pre-wrap;word-break:break-all}.two>div:nth-child(odd){border-right:1px solid var(--line)}
mark{border-radius:3px;padding:0 2px;background:#ffe9a8;color:#1d1d1f}mark.t-name,mark.t-etc{background:#cfe3ff}mark.t-rrn,mark.t-card,mark.t-acct{background:#ffc9c4}
.note{color:var(--mute);font-size:13px}.mt{margin-top:10px}.mb{margin-bottom:14px}.my{margin:10px 0}.mr{margin-right:14px}.pad0{padding:0}
.prebox{white-space:pre-wrap;max-height:320px;overflow:auto}.card form{margin-top:8px}
mark.t-sus{background:transparent;outline:1px dashed var(--warn);color:inherit}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
"""


def esc(x) -> str:
    return html.escape("" if x is None else str(x))


class UI:
    def __init__(self, config: Config, port: int, secret: str | None = None, claude_config: Path | None = None):
        self.config = config
        self.port = port
        self.secret = secret or secrets.token_urlsafe(24)
        self.last_seen = time.monotonic()  # 바로가기로 띄운 창은 오래 안 쓰면 스스로 끈다(serve idle_exit)
        self.svc = Service(config, actor="ui")
        self.claude_config = claude_config or claude_config_path()

    # ── 보안 ──
    def _allowed_host(self, req: Request) -> bool:
        host = req.headers.get("host", "")
        return host in (f"127.0.0.1:{self.port}", f"localhost:{self.port}")

    def _authed(self, req: Request) -> bool:
        c = req.cookies.get(COOKIE, "")
        return bool(c) and hmac.compare_digest(c, self.secret)

    def _origin_ok(self, req: Request) -> bool:
        # Sec-Fetch-Site는 브라우저가 붙이고 페이지가 바꿀 수 없다. 있으면 같은 출처(또는 주소창 직접 입력)만 받는다.
        site = req.headers.get("sec-fetch-site")
        if site is not None and site not in ("same-origin", "none"):
            return False
        o = req.headers.get("origin")
        if o == "null":  # Chrome은 사정에 따라 같은 창 폼 POST에도 Origin을 null로 보낸다
            return site == "same-origin"
        return o is None or o in (f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}")

    async def guard(self, req: Request, handler):
        if not self._allowed_host(req):
            return PlainTextResponse("잘못된 Host", status_code=400)
        self.last_seen = time.monotonic()
        t = req.query_params.get("t")
        if t and hmac.compare_digest(t, self.secret):
            nxt = req.query_params.get("next", "/")
            # 이 창 안의 경로만(//다른사이트, http://…, 역슬래시 우회 거부)
            if not (nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt):
                nxt = "/"
            r = RedirectResponse(nxt, status_code=303)
            r.set_cookie(COOKIE, self.secret, httponly=True, samesite="strict")
            return r
        if req.url.path == "/app.css":
            return Response(CSS, media_type="text/css")
        if not self._authed(req):
            return PlainTextResponse("터미널에 나온 주소(…?t=…)로 다시 여세요.", status_code=401)
        if req.method == "POST" and not self._origin_ok(req):
            return PlainTextResponse("다른 사이트에서 온 요청은 받지 않습니다", status_code=403)
        self.svc.reload_policy()
        try:
            resp = await handler(req)
        except ToolError as e:
            resp = self.page(req, "오류", f'<div class="flash err">{esc(e)}</div>')
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'self'; form-action 'self'; frame-ancestors 'none'"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "same-origin"  # no-referrer면 Chrome이 같은 창 POST의 Origin을 null로 보낸다
        return resp

    # ── 공통 화면 ──
    def page(self, req: Request, title: str, body: str, nav: str = "") -> HTMLResponse:
        flash = req.query_params.get("msg")
        err = req.query_params.get("err")
        fl = (f'<div class="flash">{esc(flash)}</div>' if flash else "") + (f'<div class="flash err">{esc(err)}</div>' if err else "")
        links = [("/", "개요"), ("/files", "파일"), ("/excel", "Excel 사본"), ("/changes", "승인 대기"), ("/lookup", "조회"), ("/settings", "설정"), ("/log", "로그")]
        navh = "".join(f'<a href="{h}" class="{"on" if h == nav else ""}">{t}</a>' for h, t in links)
        doc = (f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>{esc(title)} · 가명화 MCP</title>'
               f'<link rel="stylesheet" href="/app.css"></head><body><header><b>가명화 MCP</b><nav>{navh}</nav></header>'
               f'<main>{fl}{body}</main></body></html>')
        return HTMLResponse(doc)

    @staticmethod
    def back(path: str, **q) -> RedirectResponse:
        return RedirectResponse(path + ("?" + urlencode(q) if q else ""), status_code=303)

    # ── 개요 ──
    async def home(self, req: Request):
        s = self.svc.settings.data
        files = self.svc.all_files()
        sts = [self.svc.status(rel, p) for rel, p in files]
        pending_changes = [m for m in self.svc.changes_local() if m["status"] == "pending"]
        reg = self.claude_registered()

        def toggle(key, label, on, desc):
            st = '<span class="ok">켜짐</span>' if on else '<span class="off">꺼짐</span>'
            return (f'<div class="card"><div class="k">{label}</div><div class="v">{st}</div><div class="note">{desc}</div>'
                    f'<form method="post" action="/toggle" class="inline"><input type="hidden" name="key" value="{key}">'
                    f'<button>{"끄기" if on else "켜기"}</button></form></div>')

        if reg["via"] == "extension":
            reg_html = '<span class="ok">확장으로 설치됨</span>' + ("" if reg["enabled"] else ' <span class="off">(꺼짐)</span>')
            reg_form = '<div class="note">Claude Desktop 설정 → 확장에서 켜고 끄며 폴더를 바꿉니다. 따로 등록하지 마세요(두 번 붙습니다).</div>'
        else:
            reg_html = '<span class="ok">등록됨</span>' if reg["registered"] else '<span class="warn">미등록</span>'
            reg_form = (f'<form method="post" action="/register" class="inline"><button>{"다시 등록" if reg["registered"] else "등록"}</button></form>'
                        '<div class="note">설정 파일을 백업한 뒤 고칩니다. Claude Desktop을 다시 시작해야 적용됩니다.</div>')
        warn = "".join(f'<div class="note bad">⚠ {esc(w)}</div>' for w in reg["warnings"])
        intro = ('' if s.get("onboarded") else
                 '<div class="flash">처음 쓰시나요? <a href="/welcome">처음 확인</a>에서 폴더·다른 파일 도구를 점검하고 바탕화면 바로가기를 만드세요.</div>')
        body = f"""{intro}<h1>개요</h1><div class="grid">
{toggle("mcp_enabled", "가명화 MCP", s.get("mcp_enabled", True), "끄면 Claude가 어떤 도구도 쓸 수 없습니다.")}
{toggle("allow_write", "AI 쓰기(수정·생성·이동·태그)", s.get("allow_write", True), "켜 두어도 원본은 승인해야 바뀝니다.")}
<div class="card"><div class="k">민감정보 가리기</div><div class="v ok">항상 켜짐</div><div class="note">주민·외국인번호·계좌·카드·전화는 늘 토큰화, 2등급 민감정보 열은 차단합니다. 끌 수 없습니다.</div></div>
<div class="card"><div class="k">Claude Desktop</div><div class="v">{reg_html}</div>{warn}
{reg_form}</div>
</div>
<h2>현황</h2><div class="grid">
<div class="card"><div class="k">파일</div><div class="v">{len(files)}</div><div class="note">제외 {sts.count("excluded")}건</div></div>
<div class="card"><div class="k">검토 대기 문서</div><div class="v {"warn" if sts.count("pending") + sts.count("changed") else ""}">{sts.count("pending") + sts.count("changed")}</div><a class="btn" href="/files">파일 화면</a></div>
<div class="card"><div class="k">승인 대기 변경</div><div class="v {"warn" if pending_changes else ""}">{len(pending_changes)}</div><a class="btn" href="/changes">승인 대기 화면</a></div>
<div class="card"><div class="k">매핑표</div><div class="v">{self.svc.vault.count()}개</div><div class="note mono">키 지문 {esc(self.svc.keys.fingerprint()[:12])}…</div></div>
</div>
{self._file_tools_html()}
{self._folder_name_html()}
<p class="note">원본 폴더: <span class="mono">{esc(self.config.root)}</span></p>"""
        return self.page(req, "개요", body, "/")

    async def toggle(self, req: Request):
        form = await req.form()
        key = form.get("key")
        if key not in ("mcp_enabled", "allow_write", "auto_open_approvals"):
            raise ToolError("알 수 없는 설정")
        cur = self.svc.settings.data.get(key, True)
        self.svc.settings.set(key, not cur)
        self.svc.audit.log("ui", "settings", status="ok", reason=f"{key}={'on' if not cur else 'off'}")
        return self.back("/welcome" if form.get("back") == "/welcome" else "/", msg="바꿨습니다.")

    # ── 다른 파일 도구 경고 ──
    def file_tools(self) -> list[dict]:
        from .filemcp import scan

        return scan(self.claude_config, self.config.root, self.config.workspace)

    # ── 처음 확인 ──
    async def welcome(self, req: Request):
        s = self.svc.settings.data
        auto = s.get("auto_open_approvals", True)
        done = s.get("onboarded")
        sub = lambda h: h.replace("<h2>", "<h3>").replace("</h2>", "</h3>")  # 번호 붙은 절 밑의 작은 제목으로
        body = f"""<h1>가명화 MCP를 처음 쓰기 전에</h1>
<p class="note">이 창은 내 PC(127.0.0.1)에서만 열립니다. 여기 보이는 실명·경로는 Claude에 전달되지 않습니다.
이 화면은 「확인 완료」를 누를 때까지 Claude Desktop을 켤 때 한 번씩 열립니다.</p>
<h2>1. 원본·작업 폴더</h2><p class="note">원본 {esc(self.config.root)} · 작업 {esc(self.config.workspace)}</p>
{sub(self._folder_name_html())}
<h2>2. 다른 파일 도구</h2>
<p class="note">가명화 채팅에서는 파일을 경로로 읽는 다른 도구(커넥터·확장)를 꺼 두세요. 켜져 있으면 원본이 가명화 없이 전달될 수 있습니다.</p>
{sub(self._file_tools_html())}
<h2>3. 승인 대기 자동 열기</h2>
<div class="card"><div class="k">Claude가 수정안을 만들면 승인 화면 열기</div><div class="v">{'<span class="ok">켜짐</span>' if auto else '<span class="off">꺼짐</span>'}</div>
<div class="note">2분에 한 번까지만 엽니다. 원본은 이 창에서 승인해야 바뀝니다.</div>
<form method="post" action="/toggle" class="inline"><input type="hidden" name="key" value="auto_open_approvals"><input type="hidden" name="back" value="/welcome"><button>{"끄기" if auto else "켜기"}</button></form></div>
<h2>4. 바탕화면 바로가기</h2>
<p class="note">「가명화 MCP 설정」을 바탕화면에 만듭니다. Claude Desktop이 꺼져 있어도 이 창을 열 수 있습니다(Dock으로 끌어다 놓아도 됩니다). 30분 동안 쓰지 않으면 창이 스스로 닫힙니다.</p>
<form method="post" action="/shortcut" class="inline"><button>바탕화면에 바로가기 만들기</button></form>
<h2>5. 쓰는 법</h2>
<ul class="note"><li>파일은 원본 폴더에 넣고, 채팅에서 "가명화 MCP로 … 열어 줘"라고 부탁합니다. 채팅창에 파일을 직접 첨부하지 않습니다.</li>
<li>부탁할 때도 실명 대신 토큰(⟦이름_…⟧)으로 말하고, 누구인지는 이 창의 「조회」에서 봅니다.</li>
<li>{'처음 쓸 때 키체인 창이 뜨면 「항상 허용」을 누릅니다.' if KEYSTORE == '키체인' else '가명화 키는 Windows 자격 증명 관리자에 저장됩니다(따로 누를 것은 없습니다).'}</li></ul>
<form method="post" action="/onboard" class="inline"><button class="pri">{"다시 확인 완료" if done else "확인 완료"}</button></form>"""
        return self.page(req, "처음 확인", body)

    async def onboard(self, req: Request):
        self.svc.settings.set("onboarded", True)
        self.svc.audit.log("ui", "settings", status="ok", reason="onboarded")
        return self.back("/", msg="확인을 마쳤습니다. 앞으로는 Claude Desktop을 켤 때 이 창이 저절로 열리지 않습니다.")

    async def make_shortcut(self, req: Request):
        from . import shortcut

        try:
            path = shortcut.make(self.config)
        except shortcut.ShortcutError as e:
            return self.back("/welcome", err=str(e))
        self.svc.audit.log("ui", "shortcut", status="ok")
        return self.back("/welcome", msg=f"바탕화면에 「{path.stem}」을 만들었습니다.")

    def _file_tools_html(self) -> str:
        if not self.claude_config.parent.is_dir():  # 못 찾았는데 "없음"으로 보이면 안전하다고 오해한다
            return ('<h2>다른 파일 도구</h2><p class="note bad">⚠ Claude Desktop 설정 폴더를 찾지 못해 점검하지 못했습니다'
                    f' (<span class="mono">{esc(self.claude_config.parent)}</span>). 가명화 채팅에서는 파일을 읽는 다른 커넥터·확장을 직접 꺼 두세요.</p>')
        found = self.file_tools()
        if not found:
            return ('<h2>다른 파일 도구</h2><p class="note ok">원본을 경로로 읽을 수 있는 것으로 알려진 다른 MCP가 보이지 않습니다. '
                    '(목록에 없는 도구도 파일을 읽을 수 있으니, 가명화 채팅에서는 쓰지 않는 커넥터를 꺼 두세요.)</p>')
        where = {"mcpServers": "Claude Desktop 설정 파일", "extension": "Claude Desktop 확장"}
        lvl = {"high": '<span class="badge bad">원본 연결</span>', "medium": '<span class="badge warn">파일 읽기 가능</span>'}
        rows = "".join(f"<tr><td class=\"mono\">{esc(f['name'])}</td><td>{lvl[f['level']]}</td><td>{esc(f['why'])}</td>"
                       f"<td>{esc(where[f['source']])}</td></tr>" for f in found)
        return (f'<h2>다른 파일 도구 <span class="warn">{len(found)}개</span></h2>'
                '<p class="note">이 도구들은 가명화를 거치지 않고 원본 파일을 읽을 수 있습니다. 같은 채팅에 켜져 있으면 원본이 그대로 Claude로 갑니다. '
                '<b>가명화 작업을 하는 채팅에서는 입력창의 도구 메뉴에서 꺼 두세요.</b> 「원본 연결」은 설정에서 원본·상위 폴더를 빼야 합니다.</p>'
                '<table><tr><th>이름</th><th>위험</th><th>이유</th><th>등록된 곳</th></tr>' + rows + "</table>")

    # ── 원본 폴더 이름 안내 ──
    def _folder_name_html(self) -> str:
        from .foldername import check_path, sync_warnings

        sync = [(label, w) for label, p in (("원본 폴더", self.config.root), ("작업 폴더", self.config.workspace))
                for w in sync_warnings(p)]
        sync_html = ("" if not sync else
                     '<h2>동기화 폴더 <span class="warn">확인 필요</span></h2><p class="note bad">⚠ '
                     + " · ".join(f"{esc(label)}: {esc(w)}" for label, w in sync)
                     + '. 동기화 폴더 안의 파일은 가명화와 상관없이 원본·매핑표가 통째로 클라우드에 올라갑니다. '
                       '동기화되지 않는 곳(예: <span class="mono">C:\\가명화\\원본</span>, <span class="mono">~/가명화/원본</span>)으로 옮긴 뒤 '
                       'Claude Desktop 설정 → 확장에서 폴더를 다시 지정하세요.</p>')

        found, seen = [], set()
        for label, p in (("원본 폴더", self.config.root), ("작업 폴더", self.config.workspace)):
            for f in check_path(p, self.svc.vault):
                if f["component"] not in seen:
                    seen.add(f["component"])
                    found.append((label, f))
        if found:
            rows = "".join(f'<tr><td>{esc(label)}</td><td class="mono">{esc(f["component"])}</td><td>{esc(f["why"])}</td></tr>'
                           for label, f in found)
            head = (f'<h2>폴더 이름 <span class="warn">{len(found)}곳 확인</span></h2>'
                    '<p class="note bad">아래 폴더 이름에 개인정보가 있을 수 있습니다. 이름을 바꾸거나(예: <span class="mono">~/가명화/원본</span>) '
                    '중립적인 이름의 폴더로 옮긴 뒤 Claude Desktop 설정 → 확장에서 폴더를 다시 지정하세요.</p>'
                    '<table><tr><th>경로</th><th>폴더 이름</th><th>이유</th></tr>' + rows + "</table>")
        else:
            head = '<h2>폴더 이름</h2><p class="note ok">원본·작업 폴더 경로의 폴더 이름에서 개인정보로 보이는 것을 찾지 못했습니다.</p>'
        return sync_html + head + (
            '<ul class="note">'
            '<li><b>폴더 이름에 사람 이름·번호를 넣지 마세요.</b> 가명화 MCP는 파일 이름을 가리지만, 원본 폴더의 경로는 가리지 않습니다. '
            'Claude Desktop 기본 도구(「컴퓨터 상태 확인」)는 홈 폴더 바로 아래 폴더 이름 목록을 Claude에 보냅니다.</li>'
            '<li><b>원본 폴더를 Claude Desktop의 「연결된 폴더」·프로젝트 파일·채팅 첨부로 넣지 마세요.</b> '
            '그러면 가명화 없이 원본이 그대로 갑니다. Claude Code 작업 폴더로도 열지 말고 <span class="mono">pseudo claude-code</span> 묶음을 쓰세요.</li>'
            '<li>권장: <span class="mono">~/가명화/원본</span>, <span class="mono">~/가명화/작업</span>처럼 내용을 짐작할 수 없는 이름. '
            '사람별·부서별 하위 폴더 이름도 같은 이유로 중립적으로 짓습니다(하위 폴더·파일 이름은 MCP가 토큰으로 바꾸지만, 화면 캡처 등으로 드러날 수 있습니다).</li>'
            '</ul>')

    # ── Claude Desktop 등록 ──
    def server_entry(self) -> dict:
        env = {"PSEUDO_ROOT": str(self.config.root)}
        if self.config.workspace != (PROJECT_ROOT / "workspace").resolve():
            env["PSEUDO_WORKSPACE"] = str(self.config.workspace)
        return {"command": shutil.which("uv") or "uv",
                "args": ["--directory", str(PROJECT_ROOT), "run", "pseudonymizer-mcp"], "env": env}

    def extension_state(self) -> dict | None:
        """.mcpb 확장으로 설치됐으면 {"enabled": bool}. 설치 기록은 mcpServers가 아니라 확장 설정 폴더에 있다."""
        d = self.claude_config.parent / "Claude Extensions Settings"
        for f in sorted(d.glob("*pseudonymizer*.json")) if d.is_dir() else []:
            try:
                return {"enabled": bool(json.loads(f.read_text(encoding="utf-8")).get("isEnabled", False))}
            except (OSError, json.JSONDecodeError):
                return {"enabled": False}
        return None

    def claude_registered(self) -> dict:
        warnings = []
        ext = self.extension_state()
        if ext is None and is_bundle():
            ext = {"enabled": True}  # 확장 안에서 돌고 있다
        base = ({"registered": True, "via": "extension", "enabled": ext["enabled"]} if ext
                else {"registered": False, "via": None, "enabled": False})
        try:
            cfg = json.loads(self.claude_config.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {**base, "warnings": []}
        except json.JSONDecodeError:
            return {**base, "warnings": ["Claude Desktop 설정 파일이 올바른 JSON이 아닙니다"]}
        servers = cfg.get("mcpServers", {}) or {}  # 원본에 닿는 다른 MCP는 file_tools()가 따로 알린다
        if ext and "pseudonymizer" in servers:
            warnings.append("확장과 mcpServers에 가명화 MCP가 두 번 등록돼 있습니다. mcpServers의 'pseudonymizer'를 빼세요.")
        if ext:
            return {**base, "warnings": warnings}
        return {"registered": "pseudonymizer" in servers, "via": "config" if "pseudonymizer" in servers else None,
                "enabled": "pseudonymizer" in servers, "warnings": warnings}

    async def register(self, req: Request):
        if self.claude_registered()["via"] == "extension":
            raise ToolError("확장(.mcpb)으로 이미 설치돼 있어 따로 등록하지 않습니다(두 번 붙습니다).")
        p = self.claude_config
        cfg = {}
        if p.exists():
            try:
                cfg = json.loads(p.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                raise ToolError("Claude Desktop 설정 파일이 올바른 JSON이 아니어서 고치지 않았습니다") from None
            shutil.copy2(p, p.with_name(p.name + f".bak-{datetime.now():%Y%m%d%H%M%S}"))
        cfg.setdefault("mcpServers", {})["pseudonymizer"] = self.server_entry()
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".cdc.")
        with open(fd, "w", encoding="utf-8") as fp:
            json.dump(cfg, fp, ensure_ascii=False, indent=2)
        Path(tmp).replace(p)
        self.svc.audit.log("ui", "register_claude", status="ok")
        return self.back("/", msg="Claude Desktop에 등록했습니다. Claude Desktop을 완전히 종료했다가 다시 여세요.")

    # ── 파일 ──
    def _rel_param(self, rel: str | None) -> str:
        valid = {r for r, _ in self.svc.all_files()} | set(self.svc.all_folders())
        if not rel or rel not in valid:
            raise ToolError("파일을 찾을 수 없습니다")
        return rel

    async def files(self, req: Request):
        rows = []
        for f in self.svc.all_folders():
            ex = self.svc.settings.is_excluded(f) or self.svc.policy.is_blocked_path(f)
            rows.append((f + "/", "폴더", "excluded" if ex else None, f, None))
        for rel, p in self.svc.all_files():
            rows.append((rel, p.suffix.lstrip(".").lower(), self.svc.status(rel, p), rel, p))
        rows.sort(key=lambda r: r[0])
        trs = []
        for disp, fmt, st, rel, p in rows:
            badge = ""
            if st:
                lbl, cls = STATUS[st]
                badge = f'<span class="badge {cls}">{lbl}</span>'
            ex_self = rel in self.svc.settings.data["excluded"]
            inherited = (st == "excluded") and not ex_self
            policy_block = self.svc.policy.is_blocked_path(rel)
            if policy_block:
                ctl = '<span class="note">policy.yaml에서 차단</span>'
            elif inherited:
                ctl = '<span class="note">상위 폴더가 제외됨</span>'
            else:
                ctl = (f'<form method="post" action="/exclude" class="inline"><input type="hidden" name="rel" value="{esc(rel)}">'
                       f'<input type="hidden" name="on" value="{"0" if ex_self else "1"}"><button>{"제외 해제" if ex_self else "AI에서 제외"}</button></form>')
            act = ""
            if p is not None and is_document(p) and st != "excluded":
                act = f'<a class="btn" href="/review?rel={quote(rel)}">{"검토" if st in ("pending", "changed") else "다시 보기"}</a>'
            if p is not None and p.suffix.lower() == ".xlsx" and st != "excluded":
                act = (f'<form method="post" action="/excel/export" class="inline"><input type="hidden" name="rel" value="{esc(rel)}">'
                       '<button title="Claude for Excel에서 열 가명화 사본">Excel용 사본</button></form>')
            pseudo = esc(self.svc.pseudo_path(rel.rstrip("/"))) if st != "excluded" else '<span class="mute">—</span>'
            tg = ", ".join(ftags.read_tags(p)) if p is not None else ""
            trs.append(f'<tr><td class="mono">{esc(disp)}</td><td>{esc(fmt)}</td><td>{badge}</td>'
                       f'<td class="mono">{pseudo}</td><td>{esc(tg)}</td><td><div class="row">{act}{ctl}</div></td></tr>')
        body = (f'<h1>파일</h1><p class="note">원본 폴더 <span class="mono">{esc(self.config.root)}</span>. '
                "문서(docx·hwpx·pdf·txt·md)는 검토하고 공개해야 AI가 읽을 수 있습니다. 제외한 파일·폴더는 AI에게 존재 자체가 보이지 않습니다.</p>"
                '<table><tr><th>실제 경로</th><th>형식</th><th>상태</th><th>AI가 보는 이름</th><th>태그</th><th></th></tr>'
                + "".join(trs) + "</table>")
        return self.page(req, "파일", body, "/files")

    async def exclude(self, req: Request):
        form = await req.form()
        rel = self._rel_param(form.get("rel"))
        on = form.get("on") == "1"
        self.svc.settings.set_excluded(rel, on)
        self.svc.audit.log("ui", "exclude", file_id=self.svc.file_id(rel), status="on" if on else "off")
        return self.back("/files", msg="제외했습니다." if on else "제외를 풀었습니다.")

    # ── Excel용 가명화 사본 ──
    async def excel(self, req: Request):
        exps = self.svc.list_exports()
        trs = []
        for m in exps:
            imps = m.get("imports", [])
            last = imps[-1]["change_id"] if imps else ""
            exists = m["path"].exists()
            trs.append(f'<tr><td class="mono">{esc(m["file"])}</td><td class="mono">{esc(m["source_rel"])}</td><td class="mono">{esc(m["created"][:16])}</td>'
                       f'<td>{len(imps)}회{" · " + esc(last) if last else ""}</td><td><div class="row">'
                       + (f'<form method="post" action="/excel/reveal" class="inline"><input type="hidden" name="eid" value="{esc(m["export_id"])}"><button>{FILER}에서 보기</button></form>'
                          f'<form method="post" action="/excel/import" class="inline"><input type="hidden" name="eid" value="{esc(m["export_id"])}"><button class="pri">가져오기</button></form>'
                          if exists else '<span class="note">사본 파일이 없습니다</span>')
                       + "</div></td></tr>")
        body = ("<h1>Excel 사본</h1>"
                '<p class="note">Claude for Excel은 <b>열린 통합문서를 그대로 읽습니다.</b> 원본 명부를 열고 Claude 패널을 쓰면 실명이 그대로 갑니다. '
                "아래 순서로 가명화 사본에서만 작업하세요.</p>"
                '<ol class="note"><li>「파일」에서 xlsx 옆 <b>Excel용 사본</b>을 누릅니다(작업 폴더 <span class="mono">excel/</span>에 토큰 사본이 생깁니다).</li>'
                "<li>그 사본을 Excel로 열고 Claude for Excel과 작업한 뒤 저장합니다. <b>값만 고치고 행·열은 넣거나 지우지 마세요.</b> 덧붙은 「…:만나이」 같은 파생값 열은 가져오지 않습니다.</li>"
                "<li>여기서 <b>가져오기</b>를 누르면 바뀐 셀만 실명으로 되돌려 「승인 대기」에 넣습니다. 전·후를 보고 승인하면 원본에 반영됩니다.</li></ol>"
                '<p class="note">매핑표에 없는 토큰, 차단 열 수정, 내보낸 뒤 바뀐 원본은 가져오기를 전부 거부합니다. 그림·차트·피벗 표는 사본에 옮기지 않습니다.</p>'
                + ('<table><tr><th>사본</th><th>원본</th><th>만든 때</th><th>가져오기</th><th></th></tr>' + "".join(trs) + "</table>"
                   if trs else '<p class="mute">아직 만든 사본이 없습니다.</p>'))
        return self.page(req, "Excel 사본", body, "/excel")

    def _export_by_id(self, eid: str | None) -> dict:
        for m in self.svc.list_exports():
            if m["export_id"] == eid:
                return m
        raise ToolError("사본 기록을 찾을 수 없습니다")

    async def excel_export(self, req: Request):
        form = await req.form()
        rel = self._rel_param(form.get("rel"))
        info = self.svc.export_copy(rel)
        _reveal(info["path"])
        msg = "가명화 사본을 만들고 Finder에서 보여 드렸습니다. 이 사본만 Excel로 여세요."
        if info["warnings"]:
            msg += " 주의: " + " · ".join(info["warnings"])
        return self.back("/excel", msg=msg)

    async def excel_reveal(self, req: Request):
        form = await req.form()
        _reveal(self._export_by_id(form.get("eid"))["path"])
        return self.back("/excel", msg=f"{FILER}에서 사본을 보여 드렸습니다.")

    async def excel_import(self, req: Request):
        form = await req.form()
        m = self._export_by_id(form.get("eid"))
        res = self.svc.import_copy(m["path"])
        msg = f"바뀐 셀 {res['saved']}개를 승인 대기에 넣었습니다({res['change_id']})."
        if res["ignored"]:
            msg += f" 파생값 열 등 {res['ignored']}칸은 무시했습니다."
        return self.back("/changes", msg=msg)

    # ── 검토 ──
    @staticmethod
    def _highlight(text: str, spans: list) -> str:
        out, pos = [], 0
        for s, e, t in spans:
            if s < pos:
                continue
            out.append(esc(text[pos:s]))
            out.append(f'<mark class="{TYPE_CLASS.get(t, "")}" title="{esc(t)}">{esc(text[s:e])}</mark>')
            pos = e
        out.append(esc(text[pos:]))
        return "".join(out)

    async def review(self, req: Request, candidates: list[str] | None = None, cand_err: str | None = None):
        rel = self._rel_param(req.query_params.get("rel"))
        p = self.config.root / rel
        if not is_document(p):
            raise ToolError("문서 형식만 검토합니다(표는 열 규칙으로 자동 처리)")
        st = self.svc.status(rel, p)
        lbl, cls = STATUS[st]
        paras = self.svc.review_preview(rel)
        nspans = sum(len(x["spans"]) for x in paras)
        grid = "".join(f'<div>{self._highlight(x["text"], x["spans"])}</div><div class="mono">{esc(x["pseudo"])}</div>' for x in paras)
        cand_html = ""
        if candidates is not None:
            if candidates:
                boxes = "".join(f'<label class="mr"><input type="checkbox" name="term" value="{esc(c)}" checked> {esc(c)}</label>' for c in candidates)
                cand_html = (f'<form method="post" action="/terms?rel={quote(rel)}" class="card"><div class="k">로컬 LLM이 찾은 이름 후보 — 맞는 것만 남기고 추가</div>'
                             f'<div class="my">{boxes}</div><input type="hidden" name="type" value="이름"><button class="pri">선택한 이름 추가</button></form>')
            else:
                cand_html = '<div class="flash">로컬 LLM이 새 이름 후보를 찾지 못했습니다.</div>'
        if cand_err:
            cand_html = f'<div class="flash err">{esc(cand_err)}</div>'
        base, model = endpoint(self.svc.settings.data)
        llm_btn = (f'<form method="post" action="/suggest?rel={quote(rel)}" class="inline"><button>로컬 LLM으로 이름 후보 찾기</button></form>'
                   if base and model else '<span class="note">로컬 LLM은 설정 화면에서 주소를 넣으면 쓸 수 있습니다.</span>')
        pub = (f'<form method="post" action="/publish?rel={quote(rel)}" class="inline"><button class="pri">검토 완료 · AI에 공개</button></form>'
               if st in ("pending", "changed") else
               f'<form method="post" action="/unpublish?rel={quote(rel)}" class="inline"><button class="danger">공개 취소</button></form>')
        body = f"""<h1>문서 검토 <span class="badge {cls}">{lbl}</span></h1>
<p class="mono">{esc(rel)} → AI에게는 <b>{esc(self.svc.pseudo_path(rel))}</b></p>
<p class="note">왼쪽은 원문(이 화면에만 보임), 오른쪽은 AI가 받게 될 내용입니다. 표시된 구간 {nspans}곳.
<mark class="t-rrn">번호류</mark> <mark class="t-name">이름·지정 용어</mark> <mark>연락처</mark> <mark class="t-sus">이름일 수도 있음(점선, 아직 안 가려짐)</mark>. 놓친 이름이 있으면 아래에 추가하세요.</p>
{cand_html}
<div class="card"><form method="post" action="/terms?rel={quote(rel)}">
<div class="k">가릴 이름·용어 추가 (쉼표나 줄바꿈으로 구분, 2글자 이상)</div>
<textarea name="terms" rows="2" placeholder="예: 홍길동, 김민수"></textarea>
<div class="row mt"><select name="type"><option value="이름">이름</option><option value="기타">기타(사번·별명·과제명 등)</option></select>
<button>추가하고 미리보기 갱신</button></div></form>
<div class="row mt">{llm_btn} {pub}</div></div>
<h2>미리보기</h2><div class="two card pad0"><div><b>원문</b></div><div><b>AI가 받는 내용</b></div>{grid}</div>"""
        return self.page(req, "검토", body, "/files")

    async def terms(self, req: Request):
        rel = self._rel_param(req.query_params.get("rel"))
        form = await req.form()
        raw = form.getlist("term") or [x for chunk in str(form.get("terms", "")).replace(",", "\n").split("\n") for x in [chunk.strip()] if x]
        n = self.svc.add_terms(raw, str(form.get("type", "이름")))
        return self.back("/review", rel=rel, msg=f"{n}개를 매핑표에 추가했습니다. 이제 이 이름은 모든 파일에서 토큰으로 바뀝니다.")

    async def suggest(self, req: Request):
        rel = self._rel_param(req.query_params.get("rel"))
        base, model = endpoint(self.svc.settings.data)
        text = "\n".join(para.text for para in docs_handler.read(self.config.root / rel).paragraphs)
        known = {t for t, _ in self.svc.vault.known_terms()}
        try:
            names = [n for n in suggest_names(text, base, model) if n not in known]
        except LLMError as e:
            return await self.review(req, cand_err=str(e))
        self.svc.audit.log("ui", "llm_suggest", file_id=self.svc.file_id(rel), saved=len(names), status="ok")
        return await self.review(req, candidates=names)

    async def publish(self, req: Request):
        rel = self._rel_param(req.query_params.get("rel"))
        self.svc.publish(rel)
        return self.back("/files", msg="공개했습니다. 이제 AI가 가명화된 내용으로 읽을 수 있습니다.")

    async def unpublish(self, req: Request):
        rel = self._rel_param(req.query_params.get("rel"))
        self.svc.unpublish(rel)
        return self.back("/files", msg="공개를 취소했습니다.")

    # ── 승인 대기 ──
    def _preview(self, m: dict) -> str:
        out = self.svc.output_path(m["change_id"])
        if m["kind"] != "create_file" or out is None or not out.exists():
            return ""
        try:
            if is_tabular(out):
                from .handlers import handler_for
                rows = handler_for(out).read(out)[0].rows[:15]
                return "<table>" + "".join("<tr>" + "".join(f"<td>{esc(v)}</td>" for v in r) + "</tr>" for r in rows) + "</table>"
            text = "\n".join(p.text for p in docs_handler.read(out).paragraphs)
            return f'<pre class="card prebox">{esc(text[:5000])}</pre>'
        except Exception:
            return '<p class="note">미리보기를 만들 수 없습니다.</p>'

    async def changes(self, req: Request):
        allc = self.svc.changes_local()
        pend = [m for m in allc if m["status"] == "pending"]
        done = [m for m in allc if m["status"] != "pending"][:30]
        blocks = []
        for m in pend:
            try:
                d = self.svc.diff(m["change_id"])
            except Exception:
                d = []
            stale = ""
            if m["kind"] in ("edit_cells", "move"):
                src = self.config.root / m["source_rel"]
                if not src.exists() or _sha256(src) != m.get("source_sha256"):
                    stale = '<div class="flash err">변경을 만든 뒤 원본이 바뀌어 승인할 수 없습니다. 거절하세요.</div>'
            target = m.get("target_rel") or m.get("source_rel")
            rows = "".join(f'<tr><td class="mono">{esc(a)}</td><td>{esc(o)}</td><td><b>{esc(n)}</b></td></tr>' for a, o, n in d)
            blocks.append(f"""<div class="card mb"><div class="row"><b>{KIND[m["kind"]]}</b>
<span class="mono">{esc(target)}</span><span class="note mono">{esc(m["change_id"])}</span></div>{stale}
<table class="my"><tr><th>위치</th><th>이전</th><th>이후</th></tr>{rows}</table>{self._preview(m)}
<div class="row"><form method="post" action="/approve" class="inline"><input type="hidden" name="cid" value="{esc(m["change_id"])}"><button class="pri">승인 · 원본 반영</button></form>
<form method="post" action="/reject" class="inline"><input type="hidden" name="cid" value="{esc(m["change_id"])}"><button class="danger">거절</button></form></div></div>""")
        hist = "".join(f'<tr><td class="mono">{esc(m["change_id"])}</td><td>{KIND[m["kind"]]}</td><td class="mono">{esc(m.get("target_rel") or m.get("source_rel"))}</td>'
                       f'<td><span class="badge {"ok" if m["status"] == "approved" else "off"}">{"승인" if m["status"] == "approved" else "거절"}</span></td></tr>' for m in done)
        body = ("<h1>승인 대기</h1><p class=\"note\">AI가 요청한 변경입니다. 승인해야만 원본이 바뀌고, 셀 수정은 승인 직전 원본을 backups/에 남깁니다.</p>"
                + ("".join(blocks) or '<p class="mute">대기 중인 변경이 없습니다.</p>')
                + (f"<h2>처리한 변경</h2><table><tr><th>변경 ID</th><th>종류</th><th>대상</th><th>결과</th></tr>{hist}</table>" if hist else ""))
        return self.page(req, "승인 대기", body, "/changes")

    async def approve(self, req: Request):
        cid = str((await req.form()).get("cid", ""))
        self.svc.approve(cid)
        return self.back("/changes", msg="승인했습니다. 원본에 반영됐습니다.")

    async def reject(self, req: Request):
        cid = str((await req.form()).get("cid", ""))
        self.svc.reject(cid)
        return self.back("/changes", msg="거절했습니다.")

    # ── 조회 ──
    async def lookup(self, req: Request):
        q = req.query_params.get("q", "").strip()
        res = ""
        if q:
            hits = self.svc.lookup(q)
            res = ("<table>" + "".join(f'<tr><td class="mono">{esc(a)}</td><td>{esc(b)}</td></tr>' for a, b in hits) + "</table>"
                   if hits else '<p class="mute">매핑표에 없습니다.</p>')
        body = f"""<h1>조회</h1><p class="note">실명 → 토큰, 토큰 → 실명. 결과는 이 화면에만 보입니다. 채팅창에는 토큰만 붙여 넣으세요.</p>
<form method="get" action="/lookup" class="row"><input type="text" name="q" value="{esc(q)}" size="40" placeholder="홍길동 또는 ⟦이름_7f3a9c⟧"><button class="pri">조회</button></form>
<div class="mt">{res}</div>"""
        return self.page(req, "조회", body, "/lookup")

    # ── 설정 ──
    async def settings(self, req: Request):
        pol = self.config.policy_path.read_text(encoding="utf-8")
        llm = self.svc.settings.data.get("llm", {})
        body = f"""<h1>설정</h1>
<h2>열 규칙 (policy.yaml)</h2><p class="note">저장하기 전에 형식을 검사하고, 이전 파일은 workspace/backups/에 남깁니다. drop &gt; tokenize &gt; generalize &gt; scan_text &gt; keep 순으로 엄격한 규칙이 이깁니다.</p>
<form method="post" action="/policy"><textarea name="policy" rows="24" class="mono">{esc(pol)}</textarea><div class="mt"><button class="pri">검사 후 저장</button></div></form>
<h2>로컬 LLM (문서 검토 때 이름 후보 찾기)</h2><p class="note">OpenAI 호환 주소. 사내망·루프백·Tailscale 주소만 받습니다(원문이 밖으로 나가지 않게). 비우면 환경변수 PSEUDO_LLM_BASE_URL·PSEUDO_LLM_MODEL을 씁니다.</p>
<form method="post" action="/llm" class="card"><div class="row"><input type="text" name="base_url" value="{esc(llm.get("base_url", ""))}" size="40" placeholder="http://192.168.0.10:8000/v1">
<input type="text" name="model" value="{esc(llm.get("model", ""))}" size="28" placeholder="모델 이름"><button>저장</button></div></form>"""
        return self.page(req, "설정", body, "/settings")

    async def save_policy(self, req: Request):
        text = str((await req.form()).get("policy", ""))
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as fp:
            fp.write(text)
            tmp = Path(fp.name)
        try:
            Policy.load(tmp)
        except Exception as e:
            tmp.unlink(missing_ok=True)
            return self.back("/settings", err=f"저장하지 않았습니다: {type(e).__name__}: {e}")
        bdir = self.config.backups / "policy"
        bdir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.config.policy_path, bdir / f"policy-{datetime.now():%Y%m%d%H%M%S}.yaml")
        shutil.move(tmp, self.config.policy_path)
        self.svc.reload_policy()
        self.svc.audit.log("ui", "policy", status="ok")
        return self.back("/settings", msg="policy.yaml을 저장했습니다.")

    async def save_llm(self, req: Request):
        form = await req.form()
        from .llm_detect import is_local
        base = str(form.get("base_url", "")).strip()
        if base and not is_local(base):
            return self.back("/settings", err="사내망·루프백·Tailscale 주소만 쓸 수 있습니다.")
        self.svc.settings.set("llm", {"base_url": base, "model": str(form.get("model", "")).strip()})
        return self.back("/settings", msg="로컬 LLM 설정을 저장했습니다.")

    # ── 로그 ──
    async def log(self, req: Request):
        recs = list(reversed(self.svc.audit.tail(200)))
        keys = ["ts", "actor", "tool", "status", "file_id", "change_id", "rows", "cells_tokenized", "cells_dropped", "saved", "reason"]
        trs = "".join("<tr>" + "".join(f'<td class="mono">{esc(r.get(k, ""))}</td>' for k in keys) + "</tr>" for r in recs)
        body = (f'<h1>감사 로그</h1><p class="note">{esc(self.config.audit_path)} · 최근 200건. 실값은 기록하지 않습니다.</p>'
                f'<table><tr>{"".join(f"<th>{k}</th>" for k in keys)}</tr>{trs}</table>')
        return self.page(req, "로그", body, "/log")

    def app(self) -> Starlette:
        def r(path, fn, methods=("GET",)):
            async def h(req):
                return await self.guard(req, fn)
            return Route(path, h, methods=list(methods))

        return Starlette(routes=[
            r("/", self.home), r("/app.css", self.home),
            r("/toggle", self.toggle, ("POST",)), r("/register", self.register, ("POST",)),
            r("/files", self.files), r("/exclude", self.exclude, ("POST",)),
            r("/excel", self.excel), r("/excel/export", self.excel_export, ("POST",)),
            r("/excel/import", self.excel_import, ("POST",)), r("/excel/reveal", self.excel_reveal, ("POST",)),
            r("/review", self.review), r("/terms", self.terms, ("POST",)), r("/suggest", self.suggest, ("POST",)),
            r("/publish", self.publish, ("POST",)), r("/unpublish", self.unpublish, ("POST",)),
            r("/changes", self.changes), r("/approve", self.approve, ("POST",)), r("/reject", self.reject, ("POST",)),
            r("/lookup", self.lookup), r("/settings", self.settings),
            r("/welcome", self.welcome), r("/onboard", self.onboard, ("POST",)), r("/shortcut", self.make_shortcut, ("POST",)),
            r("/policy", self.save_policy, ("POST",)), r("/llm", self.save_llm, ("POST",)), r("/log", self.log),
        ])


def _reveal(path: Path) -> None:
    """Finder(macOS)·탐색기(Windows)에서 파일을 선택해 보여 준다. 다른 OS에서는 아무것도 하지 않는다."""
    import subprocess
    import sys

    if sys.platform == "darwin":
        subprocess.run(["open", "-R", str(path)], check=False)
    elif sys.platform.startswith("win"):
        subprocess.run(["explorer", f"/select,{path}"], check=False)


_embedded: dict = {}


def _free_port(start: int) -> int:
    import socket

    for port in range(start, start + 20):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("설정 창에 쓸 빈 포트가 없습니다")


def open_embedded(config: Config, port: int | None = None, path: str = "/") -> str:
    """MCP 서버 프로세스 안에서 설정 창을 (처음이면 띄우고) 브라우저로 연다. path: 처음 보여 줄 화면(/welcome, /changes 등).
    반환: 비밀 URL(로컬 전용, AI에 주지 않음)."""
    import os
    import threading
    import webbrowser

    import uvicorn

    if "url" not in _embedded:
        port = _free_port(port or int(os.environ.get("PSEUDO_UI_PORT", "8765")))
        ui = UI(config, port)
        server = uvicorn.Server(uvicorn.Config(ui.app(), host="127.0.0.1", port=port, log_level="warning"))
        t = threading.Thread(target=server.run, daemon=True, name="pseudo-ui")
        t.start()
        for _ in range(100):  # 최대 5초 기다림
            if server.started:
                break
            threading.Event().wait(0.05)
        _embedded.update(url=f"http://127.0.0.1:{port}/?t={ui.secret}", server=server)
    url = _embedded["url"] + ("" if path == "/" else "&" + urlencode({"next": path}))
    webbrowser.open(url)
    return url


def serve(port: int = 8765, open_browser: bool = True, idle_exit: int | None = None) -> None:
    """설정 창만 따로 띄운다(`pseudo ui`, 바탕화면 바로가기). 포트가 쓰이고 있으면 다음 빈 포트를 쓴다
    (Claude Desktop 안의 설정 창이 이미 떠 있을 수 있다). idle_exit초 동안 요청이 없으면 스스로 끝낸다."""
    import threading
    import uvicorn
    import webbrowser

    port = _free_port(port)
    ui = UI(Config.from_env(), port)
    url = f"http://127.0.0.1:{port}/?t={ui.secret}"
    print(f"가명화 MCP 설정 창: {url}\n(이 주소는 이번 실행에서만 유효합니다. 종료: Ctrl+C)", flush=True)
    server = uvicorn.Server(uvicorn.Config(ui.app(), host="127.0.0.1", port=port, log_level="warning"))
    if idle_exit:
        def watch() -> None:
            while not server.should_exit:
                time.sleep(min(30, idle_exit))
                if time.monotonic() - ui.last_seen > idle_exit:
                    server.should_exit = True
        threading.Thread(target=watch, daemon=True, name="pseudo-ui-idle").start()
    if open_browser:
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    server.run()
