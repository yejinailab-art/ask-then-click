"""Claude through the official `anthropic` package (pip install anthropic).

The package finds the credentials itself: `ant auth login`, or ANTHROPIC_API_KEY.
This program never reads, prints or stores them.
"""

from __future__ import annotations

import base64

from ..runner import BrainTrouble
from ..slip import SCHEMA
from ..view import View
from .prompt import GUIDE, TOOL_ABOUT, TOOL_NAME, opening, turn


class ClaudeBrain:
    def __init__(self, model: str, send_picture: bool = True, client=None):
        try:
            import anthropic
        except ImportError:
            raise BrainTrouble("anthropic 패키지가 필요해요: pip install anthropic") from None
        self._sdk = anthropic
        self.name, self.model, self.send_picture = f"claude:{model}", model, send_picture
        self.client = client or anthropic.Anthropic(timeout=90.0)
        self.tools = [{"name": TOOL_NAME, "description": TOOL_ABOUT, "input_schema": SCHEMA, "strict": True}]
        self.messages: list[dict] = []
        self.open_calls: list[str] = []

    def begin(self, request: str, rules_text: str) -> None:
        self.request, self.messages, self.open_calls = request, [], []

    def _content(self, view: View, seen: str, feedback: str) -> list[dict]:
        parts: list[dict] = []
        if view.picture and self.send_picture and view.allowed:
            parts.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                      "data": base64.b64encode(view.picture).decode()}})
        parts.append({"type": "text", "text": turn(seen, feedback)})
        return parts

    def next(self, view: View, seen: str, feedback: str) -> dict:
        now = self._content(view, seen, feedback)
        if self.open_calls:
            first, *others = self.open_calls
            content = [{"type": "tool_result", "tool_use_id": first, "content": now}]
            content += [{"type": "tool_result", "tool_use_id": i, "content": "Ignored: one slip per turn.", "is_error": True} for i in others]
        else:
            content = [{"type": "text", "text": opening(self.request)}, *now]
        self.messages.append({"role": "user", "content": content})
        for _ in range(2):
            answer = self._call()
            self.messages.append({"role": "assistant", "content": answer.content})
            calls = [b for b in answer.content if b.type == "tool_use"]
            if answer.stop_reason == "tool_use" and calls:
                self.open_calls = [c.id for c in calls]
                return calls[0].input
            if answer.stop_reason != "end_turn":  # a refusal, a cut-off answer or a schema failure ends the run
                raise BrainTrouble(f"모델이 제안을 내지 않고 끝냈어요 ({answer.stop_reason})")
            self.messages.append({"role": "user", "content": f"Answer by calling {TOOL_NAME} once."})
        raise BrainTrouble("모델이 제안서를 내지 않았어요")

    def _call(self):
        sdk = self._sdk
        try:
            return self.client.messages.create(
                model=self.model, max_tokens=16000, system=GUIDE, tools=self.tools, messages=self.messages,
                tool_choice={"type": "auto", "disable_parallel_tool_use": True}, cache_control={"type": "ephemeral"})
        except sdk.AuthenticationError:
            raise BrainTrouble("Claude 로그인이나 API 키를 확인해 주세요") from None
        except sdk.NotFoundError:
            raise BrainTrouble(f"'{self.model}' 모델을 찾지 못했어요") from None
        except sdk.RateLimitError:
            raise BrainTrouble("사용 한도에 걸렸어요. 잠시 뒤 다시 해 주세요") from None
        except sdk.APIStatusError as e:
            raise BrainTrouble(f"Claude가 요청을 받지 않았어요 ({e.status_code})") from None
        except sdk.APIConnectionError:
            raise BrainTrouble("Claude에 연결하지 못했어요") from None
        except sdk.AnthropicError as e:
            raise BrainTrouble(f"Claude를 부를 수 없어요 ({type(e).__name__})") from None
        except TypeError as e:  # the package raises this when it finds no credentials
            if "auth" in str(e).lower():
                raise BrainTrouble("Claude 로그인이나 API 키를 확인해 주세요") from None
            raise
