"""The model connections, against a small local server that records what it is sent. No real service is called."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from helpers import mark, view_of

from ask_then_click.brains import make_brain
from ask_then_click.brains.local_chat import LocalBrain
from ask_then_click.runner import BrainTrouble
from ask_then_click.view import View, describe

SLIP = {"view": 1, "move": "press", "mark": "m1", "text": "", "why": "w", "expect": "e", "risk": "none"}


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            box.seen.append((self.path, dict(self.headers), body))
            status, answer = box.answers.pop(0)
            raw = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            if status == 302:
                self.send_header("Location", box.url + "/elsewhere")
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *a):
            pass

    class Box:
        seen, answers = [], []

    box = Box()
    box.seen, box.answers = [], []
    web = HTTPServer(("127.0.0.1", 0), Handler)
    box.url = f"http://127.0.0.1:{web.server_port}"
    threading.Thread(target=web.serve_forever, daemon=True).start()
    yield box
    web.shutdown()


def picture_view(n=1):
    v = view_of(mark("button", "굵게"))
    return View(n, v.app, v.title, v.box, v.marks, picture=b"\x89PNG fake")


def two_turns(brain):
    brain.begin("굵게 해 줘", "")
    a, b = picture_view(1), picture_view(2)
    return brain.next(a, describe(a), ""), brain.next(b, describe(b), "Done.")


def test_claude(server):
    anthropic = pytest.importorskip("anthropic")
    from ask_then_click.brains.claude import ClaudeBrain

    def message(n, content, stop="tool_use"):
        return 200, {"id": f"msg_{n}", "type": "message", "role": "assistant", "model": "test", "content": content,
                     "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}

    call = lambda n: {"type": "tool_use", "id": f"toolu_{n}", "name": "propose_step", "input": SLIP}  # noqa: E731
    client = anthropic.Anthropic(api_key="test-key", base_url=server.url, max_retries=0)
    server.answers += [message(1, [call(1)]), message(2, [{"type": "text", "text": "음"}], "end_turn"), message(3, [call(3)])]
    assert two_turns(ClaudeBrain("some-model", client=client)) == (SLIP, SLIP)
    path, _, first = server.seen[0]
    assert path.startswith("/v1/messages") and first["model"] == "some-model"
    assert first["tools"][0]["strict"] is True and first["tool_choice"] == {"type": "auto", "disable_parallel_tool_use": True}
    kinds = [p["type"] for p in first["messages"][0]["content"]]
    assert kinds == ["text", "image", "text"] and "PERSON'S REQUEST" in first["messages"][0]["content"][0]["text"]
    second = server.seen[1][2]
    result = second["messages"][2]["content"][0]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "toolu_1"
    assert server.seen[2][2]["messages"][:3] == second["messages"][:3]  # history only grows
    server.answers += [message(4, [], "refusal")]
    with pytest.raises(BrainTrouble, match="refusal"):
        two_turns(ClaudeBrain("some-model", client=client))
    server.answers += [(401, {"type": "error", "error": {"type": "authentication_error", "message": "no"}})]
    with pytest.raises(BrainTrouble, match="API 키"):
        two_turns(ClaudeBrain("some-model", client=client))


def test_claude_without_pictures(server):
    anthropic = pytest.importorskip("anthropic")
    from ask_then_click.brains.claude import ClaudeBrain
    client = anthropic.Anthropic(api_key="test-key", base_url=server.url, max_retries=0)
    server.answers += [(500, {"type": "error", "error": {"type": "api_error", "message": "x"}})]
    brain = ClaudeBrain("some-model", send_picture=False, client=client)
    with pytest.raises(BrainTrouble, match="500"):
        two_turns(brain)
    assert all(p["type"] == "text" for p in server.seen[0][2]["messages"][0]["content"])


def test_openai(server):
    openai = pytest.importorskip("openai")
    from ask_then_click.brains.openai_responses import OpenAIBrain

    def answer(n, items, status="completed"):
        return 200, {"id": f"resp_{n}", "object": "response", "created_at": 0, "status": status, "model": "test", "output": items,
                     "parallel_tool_calls": False, "tool_choice": "auto", "tools": []}

    def call(n):
        return {"type": "function_call", "id": f"fc_{n}", "call_id": f"call_{n}", "name": "propose_step", "arguments": json.dumps(SLIP), "status": "completed"}

    client = openai.OpenAI(api_key="test-key", base_url=server.url + "/v1", max_retries=0)
    thought = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "abc"}
    server.answers += [answer(1, [thought, call(1)]), answer(2, [call(2)])]
    assert two_turns(OpenAIBrain("some-model", client=client)) == (SLIP, SLIP)
    path, _, first = server.seen[0]
    assert path == "/v1/responses" and first["store"] is False and first["parallel_tool_calls"] is False and first["tools"][0]["strict"] is True
    second = server.seen[1][2]["input"]
    assert second[2]["encrypted_content"] == "abc" and second[3]["call_id"] == "call_1"
    assert second[4]["type"] == "function_call_output" and [p["type"] for p in second[4]["output"]] == ["input_text", "input_image"]
    server.answers += [answer(3, [], "incomplete")]
    with pytest.raises(BrainTrouble):
        two_turns(OpenAIBrain("some-model", client=client))


def test_local_server(server, monkeypatch):
    monkeypatch.setenv("ASK_THEN_CLICK_KEY", "test-key")

    def say(message):
        return 200, {"choices": [{"message": message}]}

    call = {"id": "c1", "type": "function", "function": {"name": "propose_step", "arguments": json.dumps(SLIP)}}
    server.answers += [say({"role": "assistant", "content": None, "tool_calls": [call]}),
                       say({"role": "assistant", "content": "여기요: " + json.dumps(SLIP)})]
    assert two_turns(LocalBrain("small", server.url + "/v1")) == (SLIP, SLIP)
    path, headers, first = server.seen[0]
    assert path == "/v1/chat/completions" and headers["Authorization"] == "Bearer test-key" and "tool_choice" not in first
    assert "image" not in json.dumps(server.seen) and server.seen[1][2]["messages"][-1]["role"] == "tool"
    server.answers += [say({"role": "assistant", "content": "모르겠어요"})]
    brain = LocalBrain("small", server.url + "/v1")
    brain.begin("x", "")
    assert brain.next(picture_view(), "", "") == {}


def test_local_server_does_not_follow_redirects_or_use_open_http(server):
    server.answers += [(302, {})]
    with pytest.raises(BrainTrouble, match="302"):
        two_turns(LocalBrain("small", server.url + "/v1"))
    assert len(server.seen) == 1
    for url in ("http://models.example/v1", "ftp://localhost/v1", "file:///etc/hosts"):
        with pytest.raises(BrainTrouble):
            LocalBrain("small", url)


def test_a_model_name_is_required():
    with pytest.raises(BrainTrouble):
        make_brain("local", None)
    with pytest.raises(BrainTrouble):
        make_brain("other", "x")
