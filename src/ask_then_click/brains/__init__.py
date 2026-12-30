"""Brains turn a view into a slip. Swap one for another with --brain; none of them can act on their own."""

from __future__ import annotations

from ..runner import BrainTrouble

NAMES = ("claude", "openai", "local")


def make_brain(name: str, model: str | None, send_picture: bool = True):
    """`model` is required: which models exist changes faster than this program."""
    if name not in NAMES:
        raise BrainTrouble(f"--brain은 {', '.join(NAMES)} 가운데 하나예요")
    if not model:
        raise BrainTrouble("--model로 쓸 모델 이름을 알려 주세요")
    if name == "claude":
        from .claude import ClaudeBrain
        return ClaudeBrain(model, send_picture=send_picture)
    if name == "openai":
        from .openai_responses import OpenAIBrain
        return OpenAIBrain(model, send_picture=send_picture)
    from .local_chat import LocalBrain
    return LocalBrain(model)
