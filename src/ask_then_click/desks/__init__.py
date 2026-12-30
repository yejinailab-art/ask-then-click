"""A desk is a screen with a mouse and a keyboard: the real one, or a pretend one."""

from __future__ import annotations

import threading
from typing import Protocol

from ..view import View


class Stopped(Exception):
    """The stop key was pressed, or the person took the mouse back."""


class Slipped(Exception):
    """The step could not be carried out as approved, so it was dropped."""


class StopSwitch:
    """One switch for a whole run. Once it is on it stays on."""

    def __init__(self):
        self._on = threading.Event()
        self.reason = ""

    def press(self, reason: str = "멈춤 키를 눌렀어요") -> None:
        if not self._on.is_set():
            self.reason = reason
            self._on.set()

    @property
    def is_on(self) -> bool:
        return self._on.is_set()

    def check(self) -> None:
        if self._on.is_set():
            raise Stopped(self.reason)

    def rest(self, seconds: float) -> None:
        """Sleep that the stop key cuts short."""
        self._on.wait(seconds)
        self.check()


class Desk(Protocol):
    real: bool

    def look(self) -> View: ...
    def come_back(self, stop: StopSwitch) -> bool: ...
    def pointer(self) -> tuple[int, int]: ...
    def move(self, x: int, y: int) -> None: ...
    def click(self, x: int, y: int, times: int = 1, menu: bool = False) -> None: ...
    def write_char(self, char: str) -> None: ...
    def chord(self, keys: str) -> None: ...
    def roll(self, notches: int) -> None: ...
    def let_go(self) -> None: ...
