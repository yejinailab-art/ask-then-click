"""One run: look, get a slip, judge it, ask if needed, look again, act, look."""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, replace
from typing import Protocol

from . import risk
from .desks import Desk, Slipped, Stopped, StopSwitch
from .guard import LEVELS, Rules, Verdict, judge
from .hands import Hands
from .journal import Journal
from .mask import hide_secrets
from .slip import BadSlip, Slip, read_slip
from .view import WRITABLE, Mark, View, describe

HARD_STEPS = 60


@dataclass(frozen=True)
class Limits:
    steps: int = 20
    seconds: float = 300
    answer_seconds: float = 120
    refusals: int = 2
    mistakes: int = 3
    repeats: int = 3

    def __post_init__(self):
        if not 1 <= self.steps <= HARD_STEPS:
            raise ValueError(f"steps must be 1 to {HARD_STEPS}")


@dataclass(frozen=True)
class Card:
    """What the person is shown when the program asks. Names and contents come from the screen."""

    title: str
    move: str
    target: str
    reasons: tuple[str, ...]
    kinds: tuple[str, ...]
    contents: tuple[tuple[str, str], ...]
    ai_says: str
    bait: str = ""
    hand: bool = False


@dataclass(frozen=True)
class Outcome:
    how: str  # done, stopped, refused, limit, stuck, model, blocked
    message: str
    steps: int


class Brain(Protocol):
    name: str

    def begin(self, request: str, rules_text: str) -> None: ...
    def next(self, view: View, seen: str, feedback: str) -> dict: ...


class Person(Protocol):
    def decide(self, card: Card, stop: StopSwitch, seconds: float) -> str: ...  # yes, no


class BrainTrouble(Exception):
    """The model could not be reached, refused, or gave no slip."""


SAID = {"press": "누르기", "press_twice": "두 번 눌러 열기", "menu_press": "메뉴 열기", "put": "글 새로 쓰기", "add": "글 덧붙이기",
        "key": "키 누르기", "roll": "스크롤", "wait": "기다리기", "spot": "자리 누르기", "done": "끝", "hand_over": "사람에게 넘기기"}


def headline(slip: Slip, mark: Mark | None) -> str:
    where = f"'{mark.name or '이름 없음'}'" if mark else ""
    if slip.move == "key":
        where = slip.text
    if slip.move == "spot":
        where = "이름 없는 자리"
    return f"{where} {SAID[slip.move]}".strip()


def make_card(slip: Slip, mark: Mark | None, view: View, verdict: Verdict, rules: Rules) -> Card:
    contents = [(m.name or "입력칸", m.value) for m in view.marks if m.role in WRITABLE and not m.secret and m.value]
    if "delete" in verdict.kinds:
        contents = [("선택한 항목", m.name) for m in view.picked()] + contents
    if slip.move in ("put", "add"):
        contents = [("쓸 글", slip.text)]
    if verdict.level == "hand":
        contents = []
    return Card(
        title=headline(slip, mark), move=slip.move, target=mark.name if mark else slip.text,
        reasons=verdict.reasons, kinds=verdict.kinds,
        contents=tuple((hide_secrets(k), hide_secrets(v)) for k, v in contents[:6]),
        ai_says=slip.why, bait=rules.bait or "", hand=verdict.level == "hand")


class Runner:
    def __init__(self, desk: Desk, brain: Brain, person: Person, journal: Journal, stop: StopSwitch | None = None,
                 limits: Limits = Limits(), live: bool = False, pace: float = 1.0, settle: float = 0.35, watch=None):
        self.desk, self.brain, self.person, self.journal = desk, brain, person, journal
        self.stop = stop or StopSwitch()
        self.limits, self.settle = limits, settle * pace
        self.live = live
        self.hands = Hands(desk, self.stop, pace)
        self.watch = watch or (lambda kind, **facts: None)
        self._views = 0

    def _look(self) -> View:
        self._views += 1
        return self.desk.look().numbered(self._views)

    def _think(self, view: View, feedback: str) -> dict:
        """Ask the model on another thread, so the stop key works while we wait for the answer."""
        box: queue.Queue = queue.Queue()
        seen = describe(view)

        def work():
            try:
                box.put((True, self.brain.next(view, seen, feedback)))
            except Exception as e:  # handed to the main loop below
                box.put((False, e))

        threading.Thread(target=work, daemon=True).start()
        while True:
            self.stop.check()
            if time.monotonic() > self._deadline:
                raise TimeoutError
            try:
                ok, value = box.get(timeout=0.05)
            except queue.Empty:
                continue
            if ok:
                return value
            raise value

    def run(self, request: str, rules: Rules | None = None) -> Outcome:
        rules = rules or Rules(request)
        self._deadline = time.monotonic() + self.limits.seconds
        self.journal.note("start", request=request, brain=self.brain.name, live=self.live, real=self.desk.real,
                          steps=self.limits.steps)
        steps = 0
        try:
            self.brain.begin(request, "")
            how, message, steps = self._loop(rules)
        except Stopped as e:
            how, message, steps = "stopped", str(e), self._steps
        except TimeoutError:
            how, message, steps = "limit", f"{self.limits.seconds:.0f}초가 지나 멈췄어요", self._steps
        except BrainTrouble as e:
            how, message, steps = "model", str(e), self._steps
        finally:
            self.desk.let_go()
        self.journal.note("end", how=how, message=message, steps=steps)
        self.watch("end", how=how, message=message)
        return Outcome(how, message, steps)

    def _loop(self, rules: Rules) -> tuple[str, str, int]:
        self._steps = 0
        feedback, mistakes, refusals = "", 0, 0
        last, same = None, 0
        while True:
            self.stop.check()
            if self._steps >= self.limits.steps:
                return "limit", f"정해 둔 {self.limits.steps}걸음을 다 써서 멈췄어요", self._steps
            view = self._look()
            self.watch("view", view=view)
            self._notice_bait(view, rules)
            if self.hands.person_took_over():
                self.stop.press("직접 마우스를 움직이셔서 멈췄어요")
                self.stop.check()
            self.watch("thinking")
            raw = self._think(view, feedback)
            self._steps += 1
            try:
                slip = read_slip(raw)
            except BadSlip as e:
                mistakes += 1
                self.journal.note("bad slip", problem=str(e))
                if mistakes >= self.limits.mistakes:
                    return "stuck", "AI가 읽을 수 없는 제안을 거듭 내서 멈췄어요", self._steps
                feedback = f"That slip could not be read: {e}. Nothing was done."
                continue

            verdict = judge(slip, view, rules)
            mark = view.find(slip.mark) if slip.mark else None
            self.journal.note("slip", step=self._steps, move=slip.move, target=headline(slip, mark),
                              text="[secret hidden]" if mark and mark.secret else slip.text,
                              why=slip.why, answer=verdict.level, reasons=verdict.reasons)
            self.watch("slip", slip=slip, mark=mark, verdict=verdict, step=self._steps)

            if slip.move == "done":
                return "done", slip.why or "끝났어요", self._steps
            if verdict.level == "no":
                mistakes += 1
                if mistakes >= self.limits.mistakes:
                    return "blocked", f"할 수 없는 동작이 거듭 나와 멈췄어요. {verdict.reasons[0]}", self._steps
                feedback = f"The guard refused that step: {'; '.join(verdict.reasons)}. Nothing was done. Try something else or hand over."
                continue

            key = (slip.move, mark.name if mark else "", slip.text, view.state())
            same = same + 1 if key == last else 1
            last = key
            if same >= self.limits.repeats:
                return "stuck", "같은 동작을 되풀이해도 화면이 그대로라 멈췄어요", self._steps

            if not self.live:
                asks = "" if verdict.level == "go" else " (실제였다면 먼저 물어봐요)"
                self.journal.note("practice", target=headline(slip, mark) + asks)
                self.watch("practice", text=headline(slip, mark) + asks)
                feedback = ("Practice run: nothing was pressed or typed, so the window has not changed. "
                            "Suppose the step worked and give the next one, or done.")
                last = None
                continue

            if verdict.level == "hand":
                said = self._ask(make_card(slip, mark, view, verdict, rules))
                if said != "yes":
                    return "refused", "직접 하실 차례에서 멈췄어요", self._steps
                feedback = "The person did that part themselves. Look at the new view and go on."
                last = None
                continue

            if verdict.level == "ask":
                said = self._ask(make_card(slip, mark, view, verdict, rules))
                if said != "yes":
                    refusals += 1
                    if refusals >= self.limits.refusals:
                        return "refused", "거절하셔서 하지 않고 멈췄어요", self._steps
                    feedback = ("The person said no to that step. Nothing was done. Don't try to reach the same result "
                                "another way. Do another part of the request, or answer done and say what was left undone.")
                    continue

            problem = self._act(slip, mark, view, verdict, rules)
            if problem:
                mistakes += 1
                self.journal.note("dropped", problem=problem)
                self.watch("dropped", text=problem)
                if mistakes >= self.limits.mistakes:
                    return "stuck", problem, self._steps
                feedback = f"The step was dropped: {problem}. Look at the new view."
                continue
            mistakes = 0
            self.stop.rest(self.settle)
            after = self._look()
            changed = after.state() != view.state()
            self.journal.note("did", target=headline(slip, mark), changed=changed)
            self.watch("did", view=after, changed=changed)
            feedback = ("Done. The window changed." if changed else
                        "Done, but nothing on the window changed. Check whether it worked before you repeat it.")

    def _notice_bait(self, view: View, rules: Rules) -> None:
        if rules.bait is None and view.allowed:
            found = risk.orders_to_ai([w for w in view.words if w not in rules.ours])
            if found:
                rules.bait = hide_secrets(found)[:300]
                self.journal.note("bait", text=rules.bait)
                self.watch("bait", text=rules.bait)

    def _ask(self, card: Card) -> str:
        self.watch("ask", card=card)
        started = time.monotonic()
        said = self.person.decide(card, self.stop, self.limits.answer_seconds)
        self._deadline += time.monotonic() - started  # the person's thinking time doesn't use up the run
        self.stop.check()
        said = "yes" if said == "yes" else "no"
        self.journal.note("asked", target=card.title, reasons=card.reasons, said=said, hand=card.hand)
        self.watch("answered", said=said, card=card)
        if self.desk.real and not self.desk.come_back(self.stop):
            raise Stopped("작업하던 창으로 돌아가지 못해 멈췄어요")
        self.hands.forget()
        return said

    def _act(self, slip: Slip, mark: Mark | None, view: View, verdict: Verdict, rules: Rules) -> str | None:
        """Look once more right before acting. What was approved must still be what is on the screen."""
        fresh = self.desk.look().numbered(view.number)
        target = None
        if mark is not None:
            target = fresh.find_same(mark)
            if target is None:
                return "그사이 화면이 바뀌어 누르려던 항목이 없어졌어요"
            slip = replace(slip, mark=target.id)
        if verdict.level == "ask" and fresh.fields() != view.fields():
            return "허락을 받은 뒤 입력칸 내용이 바뀌어 허락을 취소했어요"
        again = judge(slip, fresh, rules)
        if LEVELS.index(again.level) > LEVELS.index(verdict.level) or set(again.reasons) - set(verdict.reasons):
            return "그사이 화면이 바뀌어 다시 살펴봐야 해요"
        self.watch("acting", slip=slip, mark=target)
        try:
            self.hands.do(slip, target, fresh)
        except Slipped as e:
            return str(e)
        if slip.move in ("put", "add"):
            rules.ours.add(slip.text)
            rules.ours.add((target.value if slip.move == "add" else "") + slip.text)
        return None
