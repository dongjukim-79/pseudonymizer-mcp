"""로컬 LLM(OpenAI 호환)으로 자유 서술 속 사람 이름 후보를 찾는다.

검토 화면에서만 부른다. 결과는 사람이 확인해 추가한다(자동 반영 없음).
주소·모델은 하드코딩하지 않는다: 설정 창 값 → 환경변수 PSEUDO_LLM_BASE_URL / PSEUDO_LLM_MODEL.
로컬(사내) 서버만 쓴다. 클라우드 API 주소를 넣으면 원문이 밖으로 나가므로 거부한다.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import urllib.request
from urllib.parse import urlparse

PROMPT = (
    "다음 글에서 실제 사람 이름(성+이름, 또는 '김○○'처럼 일부 가린 이름 제외)만 찾아 "
    'JSON 배열로만 답하라. 예: ["홍길동", "김민수"]. 없으면 []. 직함·부서·기관명은 빼라.\n\n글:\n'
)


class LLMError(RuntimeError):
    pass


def endpoint(settings: dict | None = None) -> tuple[str, str]:
    llm = (settings or {}).get("llm", {}) if settings else {}
    base = (llm.get("base_url") or os.environ.get("PSEUDO_LLM_BASE_URL", "")).rstrip("/")
    model = llm.get("model") or os.environ.get("PSEUDO_LLM_MODEL", "")
    return base, model


def is_local(base_url: str) -> bool:
    """사설망·루프백·Tailscale(100.64/10)·.local 주소만 허용."""
    host = urlparse(base_url).hostname or ""
    if host == "localhost" or host.endswith(".local"):
        return True
    try:
        addrs = {ai[4][0] for ai in socket.getaddrinfo(host, None)}
    except OSError:
        return False
    cgnat = ipaddress.ip_network("100.64.0.0/10")
    for a in addrs:
        ip = ipaddress.ip_address(a)
        if not (ip.is_private or ip.is_loopback or ip in cgnat):
            return False
    return bool(addrs)


def suggest_names(text: str, base_url: str, model: str, timeout: float = 60.0) -> list[str]:
    if not base_url or not model:
        raise LLMError("로컬 LLM 주소·모델이 설정되지 않았습니다(설정 화면에서 입력)")
    if not is_local(base_url):
        raise LLMError("로컬·사내망 주소만 쓸 수 있습니다(원문이 밖으로 나가지 않게)")
    url = base_url + ("/chat/completions" if base_url.endswith("/v1") else "/v1/chat/completions")
    body = {"model": model, "temperature": 0, "max_tokens": 1024,
            "messages": [{"role": "user", "content": PROMPT + text[:12000]}]}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read())
    except Exception as e:
        raise LLMError(f"로컬 LLM 호출 실패: {type(e).__name__}") from None
    content = data["choices"][0]["message"].get("content") or ""
    content = re.sub(r"<think>.*?</think>", "", content, flags=re.S)
    m = re.search(r"\[.*?\]", content, flags=re.S)
    if not m:
        return []
    try:
        names = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    out = []
    for n in names:
        n = str(n).strip()
        if 2 <= len(n) <= 20 and "○" not in n and "*" not in n and n in text and n not in out:
            out.append(n)
    return out
