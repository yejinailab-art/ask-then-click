"""Carries out one approved slip in small pieces, checking the stop switch before every piece."""

from __future__ import annotations

import math

from .desks import Desk, Slipped, Stopped, StopSwitch
from .guard import norm_key
from .slip import Slip, spot
from .view import Mark, View

GRAB = 12  # pixels the pointer may differ from where we left it before we say the person moved it


class Hands:
    def __init__(self, desk: Desk, stop: StopSwitch, pace: float = 1.0):
        self.desk, self.stop, self.pace = desk, stop, pace
        self.left_at: tuple[int, int] | None = None

    def person_took_over(self) -> bool:
        if self.left_at is None:
            return False
        x, y = self.desk.pointer()
        return math.hypot(x - self.left_at[0], y - self.left_at[1]) > GRAB

    def forget(self) -> None:
        """After the person had their turn, their pointer position is the new normal."""
        self.left_at = self.desk.pointer()

    def _guarded(self) -> None:
        self.stop.check()
        if self.person_took_over():
            self.stop.press("직접 마우스를 움직이셔서 멈췄어요")
            raise Stopped(self.stop.reason)

    def _glide(self, x: int, y: int) -> None:
        x0, y0 = self.desk.pointer()
        far = math.hypot(x - x0, y - y0)
        steps = max(1, min(24, int(far / 28)))
        for i in range(1, steps + 1):
            self._guarded()
            k = i / steps
            k = k * k * (3 - 2 * k)
            self.desk.move(round(x0 + (x - x0) * k), round(y0 + (y - y0) * k))
            self.left_at = self.desk.pointer()
            self.stop.rest(0.012 * self.pace)

    def _click(self, x: int, y: int, times: int = 1, menu: bool = False) -> None:
        self._glide(x, y)
        self.stop.rest(0.12 * self.pace)
        self._guarded()
        self.desk.click(x, y, times, menu)

    def do(self, slip: Slip, mark: Mark | None, view: View) -> None:
        try:
            self._do(slip, mark, view)
        finally:
            self.desk.let_go()

    def _do(self, slip: Slip, mark: Mark | None, view: View) -> None:
        self._guarded()
        if slip.move == "press":
            self._click(*mark.centre)
        elif slip.move == "press_twice":
            self._click(*mark.centre, times=2)
        elif slip.move == "menu_press":
            self._click(*mark.centre, menu=True)
        elif slip.move == "spot":
            across, down = spot(slip.text)
            x, y, w, h = view.box
            self._click(x + w * across // 1000, y + h * down // 1000)
        elif slip.move == "roll":
            self._glide(*mark.centre)
            for _ in range(abs(int(slip.text))):
                self._guarded()
                self.desk.roll(1 if int(slip.text) > 0 else -1)
                self.stop.rest(0.04 * self.pace)
        elif slip.move == "wait":
            self.stop.rest(int(slip.text) * min(self.pace, 1))
        elif slip.move == "key":
            self.desk.chord(norm_key(slip.text))
        elif slip.move in ("put", "add"):
            self._write(slip, mark)

    def _write(self, slip: Slip, mark: Mark) -> None:
        self._click(*mark.centre)
        self.stop.rest(0.12 * self.pace)
        self._landed(mark)
        self.desk.chord("ctrl+a" if slip.move == "put" else "ctrl+end")
        if slip.move == "put" and mark.value and not slip.text:
            self.desk.chord("delete")
        for i, char in enumerate(slip.text.replace("\r\n", "\n").replace("\r", "\n")):
            self._guarded()
            if i and i % 25 == 0:  # focus can jump while we type, for example to a password box
                self._landed(mark)
            self.desk.write_char(char)
            self.stop.rest(0.018 * self.pace)

    def _landed(self, mark: Mark) -> None:
        now = self.desk.look()
        focus = now.focus
        if not now.allowed or focus is None or focus.secret or focus.role != mark.role or not focus.holds(*mark.centre):
            raise Slipped("커서가 다른 곳으로 옮겨 가서 글을 쓰지 않았어요")
