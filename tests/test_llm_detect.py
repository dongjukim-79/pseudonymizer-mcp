"""로컬 LLM 이름 후보: 가짜 OpenAI 호환 서버로 확인."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from pseudonymizer.llm_detect import LLMError, is_local, suggest_names


class FakeLLM(BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeLLM.seen.append(body)
        content = '<think>생각</think>후보: ["남궁하람", "김○○", "없는사람", "인사팀"]'
        out = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    s = HTTPServer(("127.0.0.1", 0), FakeLLM)
    t = threading.Thread(target=s.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{s.server_port}/v1"
    s.shutdown()


def test_suggest_filters(server):
    text = "출장자 남궁하람, 인사팀 김○○ 확인"
    names = suggest_names(text, server, "m")
    # 가린 이름(○)과 본문에 없는 이름은 버린다. '인사팀'처럼 본문에 있는 낱말은 사람이 보고 거른다.
    assert names == ["남궁하람", "인사팀"]
    assert FakeLLM.seen[-1]["model"] == "m" and text in FakeLLM.seen[-1]["messages"][0]["content"]


def test_only_local_endpoints():
    assert is_local("http://127.0.0.1:8000/v1")
    assert is_local("http://192.168.0.5:8000")
    assert is_local("http://100.101.102.103:8000")  # Tailscale
    assert not is_local("http://8.8.8.8:8000/v1")
    with pytest.raises(LLMError):
        suggest_names("x", "http://8.8.8.8:8000/v1", "m")
    with pytest.raises(LLMError):
        suggest_names("x", "", "")
