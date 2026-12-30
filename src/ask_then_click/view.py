"""What the program sees: one window, as a list of numbered marks."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from .mask import hide_secrets

PRESSABLE = {"button", "checkbox", "radio", "link", "menuitem", "tab", "listitem", "treeitem", "combo", "cell"}
WRITABLE = {"edit", "document"}
ROWS = {"listitem", "treeitem", "cell"}
SHOWN = 140


@dataclass(frozen=True)
class Mark:
    id: str
    role: str
    name: str
    box: tuple[int, int, int, int]  # left, top, width, height in screen pixels
    value: str = ""
    hint: str = ""  # the developer's own id for the control; never shown to the model
    secret: bool = False  # a password field: its value is never read
    enabled: bool = True
    focused: bool = False
    many_lines: bool = False
    on: bool | None = None
    url: str = ""

    @property
    def centre(self) -> tuple[int, int]:
        x, y, w, h = self.box
        return x + w // 2, y + h // 2

    def holds(self, x: int, y: int) -> bool:
        left, top, w, h = self.box
        return left <= x < left + w and top <= y < top + h

    def same_as(self, other: "Mark") -> bool:
        """Is this still the thing the slip was about? Ids change between views, so compare the thing itself."""
        near = all(abs(a - b) <= 24 for a, b in zip(self.box, other.box))
        return near and (self.role, self.name, self.hint, self.secret, self.enabled, self.url) == (
            other.role, other.name, other.hint, other.secret, other.enabled, other.url)


@dataclass(frozen=True)
class View:
    number: int
    app: str  # program name, such as notepad.exe
    title: str
    box: tuple[int, int, int, int]
    marks: tuple[Mark, ...] = ()
    allowed: bool = True  # False when the front window belongs to a program the person did not name
    picture: bytes | None = field(default=None, repr=False)  # PNG of this window only
    partial: bool = False  # True when the window had more on it than could be read

    def find(self, mark_id: str) -> Mark | None:
        return next((m for m in self.marks if m.id == mark_id), None)

    def find_same(self, mark: Mark) -> Mark | None:
        return next((m for m in self.marks if mark.same_as(m)), None)

    @property
    def focus(self) -> Mark | None:
        return next((m for m in self.marks if m.focused), None)

    @property
    def words(self) -> list[str]:
        """Every piece of text on the window that is not a secret."""
        out = [self.title]
        for m in self.marks:
            out += [m.name] if m.secret else [m.name, m.value]
        return [w for w in out if w]

    def fields(self) -> tuple[tuple[str, str, str], ...]:
        """What the edit fields hold and which rows are chosen. An approval is tied to this, so a changed recipient voids it."""
        return tuple((m.role, m.name, m.value) for m in self.marks if m.role in WRITABLE and not m.secret) + tuple(
            (m.role, m.name, "") for m in self.picked())

    def picked(self) -> list[Mark]:
        """Rows that are chosen now. 'Delete' says nothing about what goes; these do."""
        return [m for m in self.marks if m.role in ROWS and m.on]

    def state(self) -> tuple:
        return (self.app, self.title, tuple((m.role, m.name, m.value, m.on, m.box, m.focused) for m in self.marks))

    def numbered(self, number: int) -> "View":
        return replace(self, number=number)


def describe(view: View) -> str:
    """The view as text for the model. Secrets are masked here, before anything leaves the computer."""
    if not view.allowed:
        return f"View {view.number}. The front window belongs to another program. You can't read it or work in it."
    lines = [f"View {view.number}. Program {view.app}. Window title: {quote(view.title)}"]
    ranked = sorted(view.marks, key=lambda m: (m.role not in PRESSABLE | WRITABLE, not m.focused))
    keep = {m.id for m in ranked[:SHOWN]}
    for m in view.marks:
        if m.id not in keep:
            continue
        bits = [m.id, m.role, quote(m.name)]
        if m.secret:
            bits.append("(password field: the person fills this in)")
        elif m.value:
            bits.append("holds " + quote(m.value))
        if m.on is not None:
            bits.append(("chosen" if m.role in ROWS else "on") if m.on else "off")
        if m.focused:
            bits.append("has the cursor")
        if not m.enabled:
            bits.append("greyed out")
        lines.append(" ".join(bits))
    left_out = len(view.marks) - len(keep)
    if left_out > 0 or view.partial:
        lines.append(f"({max(left_out, 0)} more marks are not listed; the window may hold more)")
    return "\n".join(lines)


def quote(text: str, limit: int = 300) -> str:
    flat = " / ".join(hide_secrets(text).split("\n"))
    if len(flat) > limit:
        flat = flat[:limit] + "…"
    return "«" + flat.replace("«", "<").replace("»", ">") + "»"
