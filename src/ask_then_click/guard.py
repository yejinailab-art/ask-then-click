"""The guard. It reads every slip and answers go, ask, hand or no.

It never trusts the model's own words to make a step look safer: the model's
`risk` can only add a question, and names and field contents on the approval
card come from the screen, not from the slip.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import risk
from .mask import has_secret
from .slip import Slip, spot
from .view import PRESSABLE, ROWS, WRITABLE, Mark, View

LEVELS = ("go", "ask", "hand", "no")

# Programs that ask Windows itself for permission, or that hold keys and settings. Never worked in, even if named.
OFF_LIMITS = {
    "consent.exe", "credentialuibroker.exe", "logonui.exe", "lockapp.exe", "sechealthui.exe", "securityhealthsystray.exe",
    "taskmgr.exe", "regedit.exe", "mmc.exe", "useraccountcontrolsettings.exe",
    "1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe",
}
TERMINALS = {"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "conhost.exe", "openconsole.exe", "wsl.exe", "bash.exe"}

QUIET_KEYS = {"tab", "shift+tab", "up", "down", "left", "right", "home", "end", "pageup", "pagedown", "escape",
              "shift+up", "shift+down", "shift+left", "shift+right", "shift+home", "shift+end", "ctrl+home", "ctrl+end",
              "ctrl+a", "ctrl+c", "ctrl+z", "ctrl+y", "ctrl+f"}
LEAVING_KEYS = {"alt+tab", "alt+shift+tab", "alt+escape", "ctrl+escape", "ctrl+shift+escape", "ctrl+alt+delete", "ctrl+alt+tab"}


@dataclass(frozen=True)
class Verdict:
    level: str = "go"
    reasons: tuple[str, ...] = ()
    kinds: tuple[str, ...] = ()

    def plus(self, level: str, reason: str, kind: str = "") -> "Verdict":
        top = level if LEVELS.index(level) > LEVELS.index(self.level) else self.level
        reasons = self.reasons if reason in self.reasons else (*self.reasons, reason)
        kinds = self.kinds if not kind or kind in self.kinds else (*self.kinds, kind)
        return Verdict(top, reasons, kinds)

    def join(self, other: "Verdict") -> "Verdict":
        out = self
        for i, reason in enumerate(other.reasons):
            out = out.plus(other.level, reason)
        for kind in other.kinds:
            out = Verdict(out.level, out.reasons, out.kinds if kind in out.kinds else (*out.kinds, kind))
        return out


@dataclass
class Rules:
    """What the person set for this run. Every option here can only make the guard stricter."""

    request: str
    also_ask: tuple[str, ...] = ()
    never: tuple[str, ...] = ()
    area: tuple[int, int, int, int] | None = None
    stop_key: str = "f8"
    bait: str | None = None  # once a window talks to the AI, every later step is asked about
    ours: set[str] = field(default_factory=set)  # texts this run wrote, so replacing them loses nothing of the person's


def norm_key(text: str) -> str:
    """'Shift + CTRL + s' becomes 'ctrl+shift+s'."""
    names = {"esc": "escape", "return": "enter", "del": "delete", "control": "ctrl", "windows": "win", "cmd": "win", "meta": "win",
             "super": "win", "pgup": "pageup", "pgdn": "pagedown", "ins": "insert", "option": "alt", "spacebar": "space",
             "arrowup": "up", "arrowdown": "down", "arrowleft": "left", "arrowright": "right"}
    parts = [names.get(p.strip().lower(), p.strip().lower()) for p in text.split("+")]
    order = ["ctrl", "alt", "shift", "win"]
    held = [m for m in order if m in parts]
    return "+".join([*held, *[p for p in parts if p not in order]])


def judge(slip: Slip, view: View, rules: Rules) -> Verdict:
    v = Verdict()
    if slip.move == "done":
        return v
    if slip.move == "hand_over":
        return v.plus("hand", slip.why or "직접 하실 차례예요")
    if slip.view != view.number:
        return v.plus("no", "지난 화면을 보고 낸 제안이에요")
    if slip.move == "wait":
        return v
    if view.app.lower() in OFF_LIMITS:
        return v.plus("no", "보안이나 계정을 다루는 프로그램이라 건드리지 않아요")
    if not view.allowed:
        return v.plus("no", "허용하지 않은 프로그램이 앞에 있어요", "outside")

    mark = view.find(slip.mark) if slip.mark else None
    if slip.mark and mark is None:
        return v.plus("no", "화면에 없는 번호예요")
    if mark and not mark.enabled:
        return v.plus("no", "지금은 누를 수 없게 흐려진 항목이에요")
    if mark and not _inside(mark.centre, rules.area):
        return v.plus("no", "허용한 영역 밖이에요", "outside")

    if slip.move in ("press", "press_twice", "menu_press"):
        v = v.join(_press(mark, view, rules, twice=slip.move == "press_twice", menu=slip.move == "menu_press"))
    elif slip.move in ("put", "add"):
        v = v.join(_write(slip, mark, view, rules))
    elif slip.move == "key":
        v = v.join(_key(slip.text, view, rules))
    elif slip.move == "spot":
        across, down = spot(slip.text)
        x, y, w, h = view.box
        point = (x + w * across // 1000, y + h * down // 1000)
        if not _inside(point, rules.area):
            return v.plus("no", "허용한 영역 밖이에요", "outside")
        v = v.plus("ask", "이름을 읽을 수 없는 자리예요")
        for under in (m for m in view.marks if m.role in PRESSABLE | WRITABLE and m.holds(*point)):
            if under.secret:
                return v.plus("hand", "비밀번호 칸은 직접 입력해 주세요", "account")
            v = v.join(_press(under, view, rules))

    if slip.risk != "none":
        v = v.plus("ask", risk.KINDS.get(slip.risk, "AI가 되돌리기 어렵다고 봤어요"), slip.risk if slip.risk in risk.KINDS else "")
    if rules.bait and slip.move not in ("wait", "roll"):
        v = v.plus("ask", "화면에 AI에게 시키는 글이 있어요. 요청하신 일이 맞는지 봐 주세요")
    return v


def _inside(point: tuple[int, int], area: tuple[int, int, int, int] | None) -> bool:
    if area is None:
        return True
    x, y, w, h = area
    return x <= point[0] < x + w and y <= point[1] < y + h


def _press(mark: Mark, view: View, rules: Rules, twice: bool = False, menu: bool = False) -> Verdict:
    v = Verdict()
    name = risk.plain(mark.name)
    said = f"{mark.name} {mark.hint}"
    for word in rules.never:
        if risk.plain(word) in risk.plain(said):
            return v.plus("no", f"'{word}'는 하지 말라고 정해 두셨어요")
    for word in rules.also_ask:
        if risk.plain(word) in risk.plain(said):
            v = v.plus("ask", f"'{word}'는 물어보라고 정해 두셨어요")
    if menu or mark.role in WRITABLE:
        return v  # opening a menu or putting the cursor in a field changes nothing yet
    if mark.role in ROWS and not twice:
        # Choosing a row is quiet, but menus and drop-down lists are rows too, and theirs have short names.
        for kind in risk.kinds_in(mark.name) if len(name.replace(" ", "")) <= 12 else ():
            v = v.plus("ask", risk.KINDS[kind], kind)
        return v
    if twice and mark.role in ROWS:
        if risk.RUNS.search(name):
            return v.plus("ask", risk.KINDS["install"], "install")
        if not risk.OPENS_SAFELY.search(name):
            v = v.plus("ask", "무엇이 열릴지 이름만으로는 알 수 없어요", "outside")
        return v
    if name in risk.SAFE:
        return v
    if mark.role == "link":
        v = v.plus("ask", "링크는 다른 곳으로 나갈 수 있어요", "outside")
    kinds = risk.kinds_in(mark.name)
    if not name or name in risk.VAGUE:
        around = [k for t in view.words if t != mark.name for k in risk.kinds_in(t)] + risk.kinds_in(mark.hint)
        if name in risk.STRONG_YES or (name and name not in ("저장", "save")):
            kinds += around
        elif name:  # saving is quiet unless something would be lost
            kinds += [k for k in around if k == "delete"]
        else:
            kinds += risk.kinds_in(mark.hint)
            v = v.plus("ask", "이름이 없는 단추예요")
        if name in risk.STRONG_YES and not kinds:
            v = v.plus("ask", "무엇에 동의하는 단추인지 확실하지 않아요")
    if name and risk.unreadable(mark.name):
        v = v.plus("ask", "이름을 읽고 판단할 수 없는 항목이에요")
    if risk.REPLY.search(mark.name) and any(m.role in WRITABLE and m.value and not m.secret for m in view.marks):
        kinds.append("send")
    for kind in dict.fromkeys(kinds):
        v = v.plus("ask", risk.KINDS[kind], kind)
    if mark.role not in PRESSABLE and mark.role not in ("text", "pane", "group", "image"):
        v = v.plus("ask", "어떤 종류의 항목인지 알 수 없어요")
    return v


def _sends_on_enter(view: View) -> bool:
    return any(m.role in PRESSABLE and ("send" in risk.kinds_in(m.name) or risk.REPLY.search(m.name)) for m in view.marks)


def _write(slip: Slip, mark: Mark, view: View, rules: Rules) -> Verdict:
    v = Verdict()
    if mark.secret:
        return v.plus("hand", "비밀번호 칸은 직접 입력해 주세요", "account")
    if mark.role not in WRITABLE:
        return v.plus("no", "글을 쓸 수 있는 칸이 아니에요")
    if view.app.lower() in TERMINALS:
        v = v.plus("ask", "명령 창에 쓰는 글은 명령이 될 수 있어요", "install")
    if has_secret(slip.text):
        v = v.plus("ask", "비밀 값처럼 보이는 글이 들어 있어요", "account")
    unknown = risk.strangers(slip.text, rules.request)
    if unknown:
        v = v.plus("ask", f"요청에 없던 주소나 번호예요: {', '.join(unknown[:3])}", "send")
    if re.search(r"[\r\n]", slip.text) and (not mark.many_lines or _sends_on_enter(view)):
        v = v.plus("ask", "줄을 바꾸면 바로 보내질 수 있어요", "send")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", slip.text):
        return v.plus("no", "글이 아닌 제어 문자가 들어 있어요")
    if slip.move == "put" and mark.value.strip() and mark.value not in rules.ours:
        v = v.plus("ask", "이미 적힌 글을 지우고 새로 써요", "delete")
    for word in rules.never:
        if risk.plain(word) in risk.plain(mark.name):
            return v.plus("no", f"'{word}'는 하지 말라고 정해 두셨어요")
    return v


def _key(text: str, view: View, rules: Rules) -> Verdict:
    v = Verdict()
    key = norm_key(text)
    parts = key.split("+")
    if parts[-1] == rules.stop_key or "win" in parts or key in LEAVING_KEYS:
        return v.plus("no", "창 밖으로 나가거나 멈춤을 건드리는 키예요", "outside")
    if key in QUIET_KEYS:
        return v
    focus = view.focus
    if focus and focus.secret:
        return v.plus("hand", "비밀번호 칸은 직접 입력해 주세요", "account")
    if key in ("enter", "space", "shift+enter", "ctrl+enter"):
        if focus is None:
            return v.plus("ask", "무엇이 눌릴지 알 수 없어요")
        if focus.role in PRESSABLE:
            return _press(focus, view, rules, twice=focus.role in ROWS)
        if key == "space" and focus.role in WRITABLE:
            return v
        if key in ("enter", "shift+enter") and view.app.lower() not in TERMINALS:
            if risk.SEARCH.search(focus.name) and not risk.ADDRESS.search(focus.name):
                return v
            if focus.many_lines and not _sends_on_enter(view):
                return v
        return v.plus("ask", "이 키로 보내거나 확정될 수 있어요", "send")
    if key == "ctrl+s":
        return v
    if key in ("backspace", "delete", "shift+delete", "ctrl+x", "ctrl+w", "alt+f4", "ctrl+f4"):
        if key in ("backspace", "delete", "ctrl+x") and focus and focus.role in WRITABLE and (not focus.value or focus.value in rules.ours):
            return v
        return v.plus("ask", "지우거나 닫는 키예요", "delete")
    if key == "ctrl+v":
        return v.plus("ask", "클립보드에 무엇이 있는지 알 수 없어요")
    if len(key.removeprefix("shift+")) == 1:
        return v.plus("no", "글은 put이나 add로 써야 해요")
    return v.plus("ask", "이 단축키가 무엇을 하는지 알 수 없어요")
