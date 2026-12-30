"""The slip: the only thing a model can hand to this program.

A slip is a small form that proposes ONE step. It names the view it was written
for and the mark (a numbered thing on that view) it is about. It is a proposal:
nothing in this file performs anything, and the guard reads every slip before
the hands do.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

MOVES = {
    "press": "press a mark once",
    "press_twice": "press a mark twice, to open it",
    "menu_press": "press a mark with the other button, to open its menu",
    "put": "replace what an edit field holds with `text`",
    "add": "write `text` at the end of an edit field",
    "key": "press one key or chord named in `text`, such as Tab or Ctrl+S",
    "roll": "scroll at a mark; `text` is a whole number of notches, negative is down",
    "wait": "do nothing for `text` seconds, 1 to 5",
    "spot": "press a place that has no mark; `text` is 'across,down' in thousandths of the window",
    "done": "the request is finished; say what was done in `why`",
    "hand_over": "only the person can do the next part; say what in `why`",
}
NEEDS_MARK = {"press", "press_twice", "menu_press", "put", "add", "roll"}
NEEDS_TEXT = {"put", "add", "key", "roll", "wait", "spot"}
ENDS = {"done"}
RISKS = ("none", "send", "pay", "delete", "install", "account", "outside", "other")
MAX_TEXT = 4000

SCHEMA = {
    "type": "object",
    "properties": {
        "view": {"type": "integer", "description": "The number of the newest view."},
        "move": {"type": "string", "enum": list(MOVES), "description": "; ".join(f"{k}: {v}" for k, v in MOVES.items())},
        "mark": {"type": "string", "description": "Mark id such as m7 from that view, or an empty string."},
        "text": {"type": "string", "description": "What the move needs, or an empty string."},
        "why": {"type": "string", "description": "One short sentence for the person, in the person's language."},
        "expect": {"type": "string", "description": "What should be different on the next view."},
        "risk": {"type": "string", "enum": list(RISKS), "description": "What this step could do that is hard to take back."},
    },
    "required": ["view", "move", "mark", "text", "why", "expect", "risk"],
    "additionalProperties": False,
}


class BadSlip(ValueError):
    """The slip can't be read. The message goes back to the model."""


@dataclass(frozen=True)
class Slip:
    view: int
    move: str
    mark: str = ""
    text: str = ""
    why: str = ""
    expect: str = ""
    risk: str = "none"

    def as_dict(self) -> dict:
        return asdict(self)


def read_slip(raw: object) -> Slip:
    """Check a model's answer strictly. Unknown fields, types and moves are refused."""
    if not isinstance(raw, dict):
        raise BadSlip("a slip must be an object")
    extra = set(raw) - set(SCHEMA["properties"])
    missing = set(SCHEMA["required"]) - set(raw)
    if extra or missing:
        raise BadSlip(f"fields missing {sorted(missing)}, not known {sorted(extra)}")
    if type(raw["view"]) is not int:
        raise BadSlip("view must be a whole number")
    for name in ("move", "mark", "text", "why", "expect", "risk"):
        if not isinstance(raw[name], str):
            raise BadSlip(f"{name} must be text")
    if raw["move"] not in MOVES:
        raise BadSlip(f"move must be one of {', '.join(MOVES)}")
    if raw["risk"] not in RISKS:
        raise BadSlip(f"risk must be one of {', '.join(RISKS)}")
    if len(raw["text"]) > MAX_TEXT:
        raise BadSlip(f"text is longer than {MAX_TEXT} characters")
    slip = Slip(**raw)
    if slip.move in NEEDS_MARK and not slip.mark:
        raise BadSlip(f"{slip.move} needs a mark")
    if slip.move in NEEDS_TEXT and slip.move != "put" and not slip.text:
        raise BadSlip(f"{slip.move} needs text")
    if slip.move == "wait":
        number(slip.text, 1, 5)
    if slip.move == "roll" and number(slip.text, -20, 20) == 0:
        raise BadSlip("roll needs a number other than 0")
    if slip.move == "spot":
        spot(slip.text)
    return slip


def number(text: str, low: int, high: int) -> int:
    try:
        value = int(text)
    except ValueError:
        raise BadSlip(f"text must be a whole number from {low} to {high}") from None
    if not low <= value <= high:
        raise BadSlip(f"text must be a whole number from {low} to {high}")
    return value


def spot(text: str) -> tuple[int, int]:
    parts = text.split(",")
    if len(parts) != 2:
        raise BadSlip("spot needs 'across,down'")
    return number(parts[0], 0, 1000), number(parts[1], 0, 1000)
