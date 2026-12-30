"""OpenAI's Responses API through the official `openai` package (pip install openai).

The package reads OPENAI_API_KEY itself. `store=False` asks the service not to keep the conversation.
"""

from __future__ import annotations

import base64
import json

from ..runner import BrainTrouble
from ..slip import SCHEMA
from ..view import View
from .prompt import GUIDE, TOOL_ABOUT, TOOL_NAME, opening, turn


class OpenAIBrain:
    def __init__(self, model: str, send_picture: bool = True, client=None):
        try:
            import openai
        except ImportError:
            raise BrainTrouble("openai 패키지가 필요해요: pip install openai") from None
        self._sdk = openai
        self.name, self.model, self.send_picture = f"openai:{model}", model, send_picture
        try:
            self.client = client or openai.OpenAI(timeout=90.0)
        except openai.OpenAIError:
            raise BrainTrouble("OPENAI_API_KEY가 없어요") from None
        self.tools = [{"type": "function", "name": TOOL_NAME, "description": TOOL_ABOUT, "parameters": SCHEMA, "strict": True}]
        self.items: list = []
        self.open_call: str | None = None

    def begin(self, request: str, rules_text: str) -> None:
        self.items = [{"role": "user", "content": opening(request)}]
        self.open_call = None

    def next(self, view: View, seen: str, feedback: str) -> dict:
        parts: list[dict] = [{"type": "input_text", "text": turn(seen, feedback)}]
        if view.picture and self.send_picture and view.allowed:
            parts.append({"type": "input_image", "detail": "auto",
                          "image_url": "data:image/png;base64," + base64.b64encode(view.picture).decode()})
        if self.open_call:
            self.items.append({"type": "function_call_output", "call_id": self.open_call, "output": parts})
        else:
            self.items.append({"role": "user", "content": parts})
        answer = self._call()
        self.items += answer.output
        calls = [i for i in answer.output if i.type == "function_call" and i.name == TOOL_NAME]
        if answer.status != "completed" or len(calls) != 1:
            raise BrainTrouble(f"모델이 제안을 내지 않고 끝냈어요 ({answer.status})")
        self.open_call = calls[0].call_id
        try:
            return json.loads(calls[0].arguments)
        except ValueError:
            return {}

    def _call(self):
        sdk = self._sdk
        try:
            return self.client.responses.create(
                model=self.model, instructions=GUIDE, input=self.items, tools=self.tools, store=False,
                parallel_tool_calls=False, tool_choice={"type": "function", "name": TOOL_NAME})
        except sdk.AuthenticationError:
            raise BrainTrouble("OpenAI API 키를 확인해 주세요") from None
        except sdk.NotFoundError:
            raise BrainTrouble(f"'{self.model}' 모델을 찾지 못했어요") from None
        except sdk.RateLimitError:
            raise BrainTrouble("사용 한도에 걸렸어요. 잠시 뒤 다시 해 주세요") from None
        except sdk.APIStatusError as e:
            raise BrainTrouble(f"OpenAI가 요청을 받지 않았어요 ({e.status_code})") from None
        except sdk.APIConnectionError:
            raise BrainTrouble("OpenAI에 연결하지 못했어요") from None
