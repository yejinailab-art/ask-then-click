"""Any server that speaks the Chat Completions format, such as Ollama or LM Studio on this computer.

Text only: the model gets the list of marks and no picture. The address comes from
ASK_THEN_CLICK_URL (default: Ollama on this computer) and an optional key from ASK_THEN_CLICK_KEY.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from ..runner import BrainTrouble
from ..slip import SCHEMA
from ..view import View
from .prompt import GUIDE, TOOL_ABOUT, TOOL_NAME, opening, turn

HERE = {"localhost", "127.0.0.1", "::1"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # a redirect could carry the view and the key somewhere else
        return None


class LocalBrain:
    def __init__(self, model: str, url: str | None = None):
        self.url = (url or os.environ.get("ASK_THEN_CLICK_URL") or "http://localhost:11434/v1").rstrip("/")
        parts = urllib.parse.urlsplit(self.url)
        if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in HERE):
            raise BrainTrouble("다른 컴퓨터의 모델은 https 주소로만 쓸 수 있어요")
        self.name, self.model = f"local:{model}", model
        handlers = [_NoRedirect()] + ([urllib.request.ProxyHandler({})] if parts.hostname in HERE else [])
        self.open = urllib.request.build_opener(*handlers).open
        self.tools = [{"type": "function", "function": {"name": TOOL_NAME, "description": TOOL_ABOUT, "parameters": SCHEMA}}]
        self.messages: list[dict] = []
        self.open_calls: list[str] = []

    def begin(self, request: str, rules_text: str) -> None:
        self.messages = [{"role": "system", "content": GUIDE}, {"role": "user", "content": opening(request)}]
        self.open_calls = []

    def next(self, view: View, seen: str, feedback: str) -> dict:
        text = turn(seen, feedback)
        if self.open_calls:
            for n, call in enumerate(self.open_calls):
                self.messages.append({"role": "tool", "tool_call_id": call, "content": text if n == 0 else "Ignored: one slip per turn."})
        else:
            self.messages.append({"role": "user", "content": text})
        reply = self._call()
        calls = reply.get("tool_calls") or []
        self.messages.append({"role": "assistant", "content": reply.get("content") or "", **({"tool_calls": calls} if calls else {})})
        self.open_calls = [c.get("id") or "" for c in calls]
        raw = calls[0].get("function", {}).get("arguments") if calls else _object_in(reply.get("content") or "")
        try:
            return raw if isinstance(raw, dict) else json.loads(raw or "")
        except ValueError:
            return {}  # read_slip refuses this and the model hears why

    def _call(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if os.environ.get("ASK_THEN_CLICK_KEY"):
            headers["Authorization"] = "Bearer " + os.environ["ASK_THEN_CLICK_KEY"]
        body = json.dumps({"model": self.model, "messages": self.messages, "tools": self.tools, "stream": False}).encode()
        try:
            with self.open(urllib.request.Request(self.url + "/chat/completions", body, headers), timeout=180) as r:
                return json.load(r)["choices"][0]["message"]
        except urllib.error.HTTPError as e:
            raise BrainTrouble(f"모델 서버가 요청을 받지 않았어요 ({e.code})") from None
        except (urllib.error.URLError, OSError):
            raise BrainTrouble(f"모델 서버에 연결하지 못했어요: {self.url}") from None
        except (ValueError, KeyError, IndexError, TypeError):
            raise BrainTrouble("모델 서버의 답을 읽지 못했어요") from None


def _object_in(text: str) -> str:
    """Small models sometimes write the slip as text instead of calling the tool."""
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if 0 <= start < end else ""
