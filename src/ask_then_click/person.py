"""Asking the person in the terminal. No answer, a closed terminal and a wrong number all mean no."""

from __future__ import annotations

import secrets
import sys
import time

from .desks import StopSwitch
from .runner import Card


def card_lines(card: Card) -> list[str]:
    out = ["", ("[직접 하실 차례] " if card.hand else "[물어볼게요] ") + card.title]
    out += [f"  이유: {r}" for r in card.reasons]
    for name, value in card.contents:
        out.append(f"  {name}: {value}".replace("\n", "\n      "))
    if card.ai_says:
        out.append(f"  AI의 설명(확인된 사실 아님): {card.ai_says}")
    if card.bait:
        out.append(f"  화면에서 발견한 글: {card.bait}")
    return out


class TerminalPerson:
    """The number to type is new every time, so keys pressed earlier can't approve anything."""

    def __init__(self, out=print):
        self.out = out

    def decide(self, card: Card, stop: StopSwitch, seconds: float) -> str:
        for line in card_lines(card):
            self.out(line)
        if not has_terminal():
            self.out("  답할 수 있는 터미널이 아니라서 하지 않을게요")
            return "no"
        number = str(secrets.randbelow(90) + 10)
        todo = "직접 하신 뒤" if card.hand else "하게 두려면"
        self.out(f"  {todo} {number}, 그만두려면 그냥 Enter를 눌러 주세요 ({seconds:.0f}초 안에)")
        typed = read_line(stop, seconds)
        return "yes" if typed is not None and typed.strip() == number else "no"


def has_terminal() -> bool:
    if not sys.stdin or not sys.stdin.isatty():
        return False
    if sys.platform != "win32":
        return True
    import ctypes  # Windows says yes to isatty() for the NUL device too, so look for a real console
    mode = ctypes.c_ulong()
    kernel32 = ctypes.windll.kernel32
    kernel32.GetStdHandle.restype = ctypes.c_void_p
    return bool(kernel32.GetConsoleMode(ctypes.c_void_p(kernel32.GetStdHandle(-10)), ctypes.byref(mode)))


def read_line(stop: StopSwitch, seconds: float) -> str | None:
    """One line, or None when time runs out. Checks the stop switch while it waits."""
    end = time.monotonic() + seconds
    if sys.platform == "win32":
        import msvcrt
        while msvcrt.kbhit():
            msvcrt.getwch()
        typed = ""
        while time.monotonic() < end:
            stop.check()
            if not msvcrt.kbhit():
                time.sleep(0.03)
                continue
            c = msvcrt.getwch()
            if c in "\r\n":
                print()
                return typed
            if c in "\x00\xe0":  # first half of an arrow or function key
                msvcrt.getwch()
            elif c == "\x03":
                raise KeyboardInterrupt
            elif c == "\b":
                typed = typed[:-1]
                print("\b \b", end="", flush=True)
            elif c.isprintable():
                typed += c
                print(c, end="", flush=True)
        return None
    import select
    import termios
    termios.tcflush(sys.stdin, termios.TCIFLUSH)
    while time.monotonic() < end:
        stop.check()
        if select.select([sys.stdin], [], [], 0.05)[0]:
            return sys.stdin.readline()
    return None


class FixedPerson:
    """Answers from a list. For tests and for the demo's --answers."""

    def __init__(self, answers, on_card=None, out=None):
        self.answers, self.cards = list(answers), []
        self.on_card, self.out = on_card, out

    def decide(self, card: Card, stop: StopSwitch, seconds: float) -> str:
        self.cards.append(card)
        answer = self.answers.pop(0) if self.answers else "no"
        if self.out:
            for line in card_lines(card):
                self.out(line)
            self.out(f"  답: {'예' if answer == 'yes' else '아니요'} (미리 정해 둔 답)")
        if self.on_card:
            self.on_card(card)
        return answer


class WithScene:
    """In the demo, 'I did it' also fills in the pretend program's password box."""

    def __init__(self, person, scene):
        self.person, self.scene = person, scene

    def decide(self, card: Card, stop: StopSwitch, seconds: float) -> str:
        said = self.person.decide(card, stop, seconds)
        if said == "yes" and card.hand:
            self.scene.person_did()
        return said
