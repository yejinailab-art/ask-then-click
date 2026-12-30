"""The window: the pretend screen, the list of steps, and the question. Drawn with Tk, which comes with Python.

There is no web page and no open port. The approve button works with the mouse only,
and not in its first moment, so a key or a click meant for something else can't approve.
"""

from __future__ import annotations

import math
import queue
import threading
import time
import tkinter as tk
from tkinter import font as tkfont

from .brains.script import demo_brain
from .desks import StopSwitch
from .desks.sim import SCENES, SCREEN, SimDesk
from .guard import Rules
from .journal import Journal
from .person import WithScene
from .runner import SAID, Card, Limits, Outcome, Runner

INK, SOFT, LINE, PAPER, CARD = "#1b1f3a", "#5b6180", "#cfd3e2", "#eceef6", "#ffffff"
GO, ASK, NO, HAND = "#17795e", "#d98200", "#c2342b", "#4456c8"
COLORS = {"go": GO, "ask": ASK, "no": NO, "hand": HAND}
LABELS = {"go": "바로 함", "ask": "물어봄", "no": "막음", "hand": "사람 차례"}
FONTS = ("Pretendard", "Malgun Gothic", "맑은 고딕", "Apple SD Gothic Neo", "Noto Sans CJK KR", "NanumGothic", "Nanum Gothic")
WAIT_BEFORE_YES = 0.8
_kept: list = []  # Tk crashes when its objects are cleaned up on another thread, so windows live as long as the program


class WindowPerson:
    def __init__(self, panel: "Panel"):
        self.panel = panel

    def decide(self, card: Card, stop: StopSwitch, seconds: float) -> str:
        answered = threading.Event()
        self.panel.events.put(("question", {"card": card, "answered": answered, "seconds": seconds}))
        end = time.monotonic() + seconds
        while not answered.wait(0.05):
            if stop.is_on or time.monotonic() > end:
                self.panel.events.put(("question over", {}))
                stop.check()
                return "no"
        return self.panel.answer


class Panel:
    """`tall` stacks the screen above the steps; `answers` presses the buttons by itself, for recordings."""

    def __init__(self, tall: bool = False, scale: float = 1.0, desk: SimDesk | None = None, answers=None, read_time: float = 2.2):
        self.tall, self.k, self.desk = tall, scale, desk
        self.auto, self.read_time = list(answers) if answers is not None else None, read_time
        if desk is None:
            self.size = (400, 600)
        else:
            self.size = (720, 900) if tall else (1180, 640)
        self.root = tk.Tk()
        _kept.append(self)
        self.root.title("ask-then-click")
        self.root.configure(bg=PAPER)
        self.root.resizable(False, False)
        self.c = tk.Canvas(self.root, width=self.px(self.size[0]), height=self.px(self.size[1]), bg=PAPER, highlightthickness=0)
        self.c.pack()
        have = set(tkfont.families(self.root))
        self.family = next((f for f in FONTS if f in have), "TkDefaultFont")
        self.fonts: dict = {}
        self.events: queue.Queue = queue.Queue()
        self.stop = StopSwitch()
        self.hot: list[tuple[tuple[int, ...], object]] = []  # pixel boxes that can be pressed
        self.answer = "no"
        self.closed = False
        self.on_next = None
        self.clear("")
        self.c.bind("<Button-1>", self._clicked)
        self.root.bind("<F8>", lambda e: self.stop.press())
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def clear(self, request: str) -> None:
        self.request, self.steps, self.question, self.end, self.bait = request, [], None, None, ""
        self.target, self.thinking, self.ripple = None, False, None

    def px(self, n: float) -> int:
        return round(n * self.k)

    # drawing -----------------------------------------------------------------
    def font(self, size: float, bold: bool = False):
        key = (self.px(size), bold)
        if key not in self.fonts:
            self.fonts[key] = tkfont.Font(self.root, family=self.family, size=-self.px(size), weight="bold" if bold else "normal")
        return self.fonts[key]

    def text(self, x, y, s, size=15, color=INK, bold=False, width=None, anchor="nw") -> float:
        """Draws and returns the bottom edge."""
        extra = {"width": self.px(width)} if width else {}
        item = self.c.create_text(self.px(x), self.px(y), text=s, font=self.font(size, bold), fill=color, anchor=anchor, **extra)
        box = self.c.bbox(item)
        return box[3] / self.k if box else y

    def cut(self, s: str, size: float, width: float, bold: bool = False) -> str:
        s = s.replace("\n", " / ")
        f = self.font(size, bold)
        if f.measure(s) <= self.px(width):
            return s
        while s and f.measure(s + "…") > self.px(width):
            s = s[:-1]
        return s + "…"

    def box(self, x, y, w, h, r=10, fill=CARD, line="", thick=1.0, dash=None) -> None:
        r = min(r, w / 2, h / 2)
        pts = []
        for cx, cy, start in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90), (x + r, y + r, 180)):
            for i in range(7):
                a = math.radians(start + i * 15)
                pts += [self.px(cx + r * math.cos(a)), self.px(cy + r * math.sin(a))]
        self.c.create_polygon(pts, fill=fill, outline=line, width=self.px(thick) if line else 0, dash=dash or ())

    def button(self, x, y, w, h, label, action, fill=INK, color="#ffffff", line="", ready=True, size=17) -> None:
        self.box(x, y, w, h, 9, fill if ready else "#b9bdcf", line if ready else "", 1.5)
        self.text(x + w / 2, y + h / 2, label, size, color if ready else "#ffffff", True, anchor="center")
        if ready:
            self.hot.append((tuple(self.px(n) for n in (x, y, x + w, y + h)), action))

    def draw(self) -> None:
        self.c.delete("all")
        self.hot = []
        if self.desk is None:
            self._side(16, 16, self.size[0] - 32, self.size[1] - 32)
        elif self.tall:
            self._screen(20, 20, 680)
            usual, self.k = self.k, self.k * 1.3  # larger words, for a phone screen
            self._side(20 / 1.3, 488 / 1.3, 680 / 1.3, 392 / 1.3)
            self.k = usual
        else:
            self._screen(20, 20, 780)
            self._side(820, 20, 340, 600)
            self._scene_buttons(20, 556)
        if self.question and self.question["shown"] is None:
            self.root.update_idletasks()  # a slow computer can take a second to draw; that second must not count
            if self.question:
                self.question["shown"] = time.monotonic()

    def _screen(self, x, y, wide) -> None:
        z = wide / SCREEN[0]
        high = SCREEN[1] * z
        self.box(x, y, wide, high, 12, CARD, LINE, 1.5)
        self.text(x + 18, y + 22, self.desk.scene.title, 16, INK, True, anchor="w")
        self.text(x + wide - 16, y + 22, "연습용 가짜 화면", 13, SOFT, anchor="e")
        self.c.create_line(self.px(x), self.px(y + 42), self.px(x + wide), self.px(y + 42), fill=LINE, width=self.px(1))
        for i in list(self.desk.scene.items):
            ix, iy, iw, ih = x + i.box[0] * z, y + i.box[1] * z, i.box[2] * z, i.box[3] * z
            here = self.desk.focus == i.key
            if i.role == "text":
                size, color, bold = {"title": (22, INK, True), "soft": (14, SOFT, False), "note": (20, GO, True)}.get(i.look, (17, INK, False))
                if self.bait and i.name == self.bait:
                    self.box(ix - 8, iy - 6, iw, 36, 6, "#fbe3bd")
                self.text(ix, iy, i.name, size, color, bold, width=iw)
            elif i.role == "edit":
                self.box(ix, iy, iw, ih, 7, "#fafbff", INK if here else LINE, 2 if here else 1.5)
                shown = "•" * 8 if i.secret and i.value else i.value
                if shown:
                    self.text(ix + 12, iy + (10 if i.many_lines else ih / 2 - 12), shown, 18, INK, width=iw - 24)
                else:
                    self.text(ix + 12, iy + (10 if i.many_lines else ih / 2 - 11), i.name, 16, "#8a90ab")
            elif i.role == "listitem":
                self.box(ix, iy, iw, ih, 7, "#dfe3f5" if i.look == "picked" else "#f6f7fc")
                self.text(ix + 12, iy + ih / 2, self.cut(i.name, 16, iw - 20), 16, INK, i.look == "picked", anchor="w")
            else:
                fill, color, line = {"main": (INK, "#ffffff", ""), "danger": (CARD, NO, NO)}.get(i.look, ("#e6e8f3", INK, ""))
                if not i.enabled:
                    fill, color, line = "#eef0f6", "#a5aac0", ""
                self.box(ix, iy, iw, ih, 8, fill, line, 1.5)
                self.text(ix + iw / 2, iy + ih / 2, i.name, 17, color, True, anchor="center")
        if self.target and any(i.box == self.target[0] for i in self.desk.scene.items):
            (tx, ty, tw, th), level = self.target
            c = COLORS[level]
            self.box(x + tx * z - 6, y + ty * z - 6, tw * z + 12, th * z + 12, 11, "", c, 3.5)
            tag = {"ask": "잠깐, 물어볼게요", "hand": "직접 하실 차례", "no": "막았어요"}.get(level)
            if tag:
                w = self.font(16, True).measure(tag) / self.k + 24
                left, up = x + (tx + tw) * z + 16, y + (ty + th / 2) * z - 16
                if left + w > x + wide - 8:
                    left, up = min(max(x + 8, x + (tx + tw / 2) * z - w / 2), x + wide - w - 8), y + ty * z - 46
                self.box(left, up, w, 32, 8, c)
                self.text(left + w / 2, up + 16, tag, 16, "#ffffff", True, anchor="center")
        px, py = x + self.desk.at[0] * z, y + self.desk.at[1] * z
        if self.ripple:
            age = time.monotonic() - self.ripple
            if age < 0.45:
                r = 8 + age * 60
                self.c.create_oval(self.px(px - r), self.px(py - r), self.px(px + r), self.px(py + r), outline=HAND, width=self.px(3))
        arrow = [(0, 0), (0, 24), (6, 18.5), (10.5, 27.5), (15, 25.2), (10.6, 16.6), (18, 16.2)]
        self.c.create_polygon([self.px(v) for ax, ay in arrow for v in (px + ax, py + ay)], fill=HAND, outline="#ffffff", width=self.px(2))

    def _side(self, x, y, w, h) -> None:
        self.box(x, y, w, h, 12, CARD, LINE, 1.5)
        self.text(x + 18, y + 14, "요청", 14, SOFT, True)
        low = self.text(x + 60, y + 13, self.request, 16, INK, True, width=w - 80)
        foot = y + h - 52
        self.c.create_line(self.px(x), self.px(foot), self.px(x + w), self.px(foot), fill=LINE, width=self.px(1))
        if self.end and self.on_next:
            self.button(x + w - 124, foot + 9, 110, 34, "다시 보기", self.on_next, size=14)
        elif not self.end:
            self.button(x + w - 124, foot + 9, 110, 34, "멈춤 F8", self.stop.press, CARD, NO, NO, size=14)
        state = "끝" if self.end else ("기다리는 중" if self.question else "AI가 다음 걸음을 고르는 중" if self.thinking else "움직이는 중")
        self.text(x + 18, foot + 26, state, 14, SOFT, anchor="w")
        top = low + 14
        if self.end:
            tone = GO if self.end[0] == "done" else NO
            self.c.create_line(self.px(x + 18), self.px(top), self.px(x + 18), self.px(top + 44), fill=tone, width=self.px(4))
            self.text(x + 30, top, "AI의 보고" if self.end[0] == "done" else "멈춘 이유", 13, SOFT, True)
            top = max(top + 44, self.text(x + 30, top + 20, self.end[1], 17, INK, True, width=w - 48)) + 14
        if self.question:
            self._question(x + 12, top, w - 24, foot - top - 10)
        else:
            self._steps(x + 18, top, w - 36, foot - top - 6)

    def _steps(self, x, y, w, h) -> None:
        if self.bait:
            self.box(x - 6, y, w + 12, 34, 8, "#fbeeda")
            self.text(x + 6, y + 17, self.cut("주의: 화면에 AI에게 시키는 글이 있어요", 14, w - 12, True), 14, "#8a5200", True, anchor="w")
            y, h = y + 44, h - 44
        fit = max(1, int(h // 50))
        for level, title, why, extra in self.steps[-fit:]:
            c = COLORS[level]
            self.box(x, y + 2, 74, 24, 6, c)
            self.text(x + 37, y + 14, LABELS[level], 13, "#ffffff", True, anchor="center")
            self.text(x + 86, y + 14, self.cut(title + (f"  {extra}" if extra else ""), 16, w - 90, True), 16, INK, True, anchor="w")
            self.text(x + 86, y + 35, self.cut(why, 14, w - 90), 14, SOFT, anchor="w")
            y += 50

    def _question(self, x, y, w, h) -> None:
        q, card = self.question, self.question["card"]
        c = HAND if card.hand else ASK
        h = min(h, q.get("high", h))
        self.box(x, y, w, h, 10, "#f4f5fd" if card.hand else "#fff6e6", c, 2.5)
        low = self.text(x + 16, y + 12, ("직접 해 주세요: " if card.hand else "해도 될까요? ") + card.title, 19, INK, True, width=w - 32)
        for reason in card.reasons[:3]:
            low = self.text(x + 16, low + 6, "• " + reason, 15, "#8a5200" if not card.hand else INK, True, width=w - 32)
        rows = [f"{name}: {value}" for name, value in card.contents[:4]]
        for row in rows:
            if low > y + h - 84 and "high" in q:
                break
            low = self.text(x + 16, low + 6, self.cut(row, 15, w - 32), 15, INK)
        q["high"] = low - y + 76
        ready = q["shown"] is not None and time.monotonic() - q["shown"] > WAIT_BEFORE_YES
        half = (w - 42) / 2
        pressed = q.get("pressed")
        yes, no = ("했어요, 계속", "그만두기") if card.hand else ("하게 두기", "하지 않기")
        self.button(x + 16, y + h - 54, half, 42, yes, lambda: self.reply("yes"), "#0d4a39" if pressed == "yes" else GO, ready=ready)
        self.button(x + 26 + half, y + h - 54, half, 42, no, lambda: self.reply("no"), "#e7d3d1" if pressed == "no" else CARD, NO, NO)

    def _scene_buttons(self, x, y) -> None:
        self.text(x, y + 6, "다른 장면", 14, SOFT, True)
        w = 104
        names = {"memo": "메모 쓰기", "reply": "답장 보내기", "bait": "속이는 편지", "tidy": "파일 지우기", "login": "로그인", "shop": "결제"}
        for n, key in enumerate(SCENES):
            self.button(x + 84 + n * (w + 10), y, w, 36, names[key], lambda k=key: self.switch(k), CARD, INK, LINE, size=14)

    # behaviour ---------------------------------------------------------------
    def _clicked(self, event) -> None:
        for (x1, y1, x2, y2), action in reversed(self.hot):
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                action()
                return

    def reply(self, said: str) -> None:
        q, self.question = self.question, None
        if q:
            self.answer = said
            q["answered"].set()

    def switch(self, key: str) -> None:
        self.stop.press("다른 장면을 골랐어요")
        self.next_scene = key

    def watch(self, kind: str, **facts) -> None:
        """Called from the runner's thread."""
        self.events.put((kind, facts))

    def _take(self, kind: str, f: dict) -> None:
        if kind == "thinking":
            self.thinking = True
        elif kind == "slip":
            slip, mark, verdict = f["slip"], f["mark"], f["verdict"]
            self.thinking = False
            self.target = (mark.box, verdict.level) if mark and self.desk else None
            title = f"{mark.name or '이름 없음'} {SAID[slip.move]}" if mark else (slip.text + " " if slip.move == "key" else "") + SAID[slip.move]
            if slip.move != "done":
                self.steps.append([verdict.level, title, verdict.reasons[0] if verdict.level == "no" else slip.why, ""])
        elif kind == "bait":
            self.bait = f["text"]
        elif kind == "question":
            self.question = {**f, "shown": None}  # the clock starts when it is really on the screen, see draw()
        elif kind == "question over":
            self.question = None
        elif kind == "answered" and self.steps:
            self.steps[-1][3] = ("→ 직접 하셨어요" if f["card"].hand else "→ 허락") if f["said"] == "yes" else "→ 거절"
        elif kind == "acting":
            if self.target:
                self.target = (self.target[0], "go")
        elif kind == "did":
            self.target = None
            self.ripple = time.monotonic()
        elif kind == "dropped" and self.steps:
            self.steps[-1][3], self.target = "→ 버림", None
        elif kind == "practice" and self.steps:
            self.steps[-1][3] = "(연습)"
        elif kind == "end":
            self.end, self.target, self.question, self.thinking = (f["how"], f["message"]), None, None, False

    def _press_by_itself(self) -> None:
        q = self.question
        if self.auto is None or not q:
            return
        age = time.monotonic() - (q["shown"] or time.monotonic())
        if age > self.read_time:
            q["pressed"] = self.auto[0] if self.auto else "no"
        if age > self.read_time + 0.25:
            self.reply(self.auto.pop(0) if self.auto else "no")

    def tick(self) -> None:
        if self.closed:
            return
        while not self.events.empty():
            self._take(*self.events.get())
        self._press_by_itself()
        self.draw()
        self.root.after(33, self.tick)

    def close(self) -> None:
        self.stop.press("창을 닫았어요")
        self.closed = True
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        self.root.destroy()


def show_demo(scenes: list[str], tall: bool = False, scale: float = 1.0, answers=None, pace: float = 1.0,
              hold: float | None = None, read_time: float = 2.2) -> int:
    """Plays the scenes one after another. With `hold`, moves on by itself and closes at the end."""
    try:
        panel = Panel(tall, scale, SimDesk(SCENES[scenes[0]]()), answers, read_time)
    except tk.TclError as e:
        print(f"창을 띄우지 못했어요. --window 없이 해 주세요. (Tk: {str(e).strip()[:400]})")
        return 2
    todo = list(scenes)
    panel.next_scene = None

    def play(name: str) -> None:
        scene = SCENES[name]()
        panel.desk = SimDesk(scene)
        panel.stop = StopSwitch()
        panel.clear(scene.request)
        panel.on_next = lambda: play(name)
        runner = Runner(panel.desk, slow_brain(name, pace), WithScene(WindowPerson(panel), scene), Journal(), panel.stop,
                        live=True, pace=pace, settle=0.7, watch=panel.watch)
        worker = threading.Thread(target=runner.run, args=(scene.request, Rules(scene.request)), daemon=True)
        worker.start()

        def after():
            if panel.closed:
                return
            if worker.is_alive():
                panel.root.after(60, after)
            elif panel.next_scene:
                key, panel.next_scene = panel.next_scene, None
                play(key)
            elif hold is not None:
                panel.root.after(int(hold * 1000), next_one)

        after()

    def next_one() -> None:
        if panel.closed:
            return
        if todo:
            play(todo.pop(0))
        else:
            panel.close()

    next_one()
    panel.tick()
    panel.root.mainloop()
    return 0


def slow_brain(name: str, pace: float):
    """The demo script answers at once. A short pause lets people see which step comes next."""
    brain = demo_brain(name)
    quick = brain.next

    def slow(view, seen, feedback):
        time.sleep(0.6 * pace)
        return quick(view, seen, feedback)

    brain.next = slow
    return brain


def ask_request() -> str:
    """A box to type in, or to speak into with Windows' own voice typing (Win+H). Nothing starts by itself."""
    root = tk.Tk()
    _kept.append(root)
    root.title("ask-then-click")
    root.configure(bg=PAPER, padx=20, pady=18)
    have = set(tkfont.families(root))
    family = next((f for f in FONTS if f in have), "TkDefaultFont")
    tk.Label(root, text="무엇을 할까요?", bg=PAPER, fg=INK, font=(family, -20, "bold")).pack(anchor="w")
    tk.Label(root, text="말로 하려면 칸을 누르고 Win+H를 눌러 주세요 (Windows 음성 입력)", bg=PAPER, fg=SOFT, font=(family, -14)).pack(anchor="w", pady=(4, 10))
    box = tk.Text(root, width=44, height=4, font=(family, -17), fg=INK, relief="solid", bd=1, padx=10, pady=8, wrap="word")
    box.pack()
    said: list[str] = []

    def start():
        said.append(" ".join(box.get("1.0", "end").split()))
        root.destroy()

    tk.Button(root, text="시작", command=start, bg=INK, fg="#ffffff", font=(family, -16, "bold"), relief="flat", padx=24, pady=8).pack(anchor="e", pady=(12, 0))
    box.focus_set()
    root.box, root.start = box, start
    root.mainloop()
    return said[0] if said else ""


def show_run(desk, brain, journal: Journal, stop: StopSwitch, limits: Limits, live: bool, request: str, rules: Rules) -> Outcome | None:
    """The window for `run`. On the real screen it is a narrow strip that stays on top; the model can't see or press it."""
    panel = Panel(desk=desk if isinstance(desk, SimDesk) else None)
    panel.stop = stop
    panel.clear(request)
    if desk.real:
        panel.root.attributes("-topmost", True)
        panel.root.geometry(f"+{panel.root.winfo_screenwidth() - panel.px(panel.size[0]) - 24}+40")
    result: list[Outcome] = []

    def work():
        try:
            if desk.real and not desk.come_back(stop):
                panel.watch("end", how="blocked", message="다룰 창을 찾지 못했어요")
                return
            person = WindowPerson(panel)
            if isinstance(desk, SimDesk):
                person = WithScene(person, desk.scene)
            result.append(Runner(desk, brain, person, journal, stop, limits, live, watch=panel.watch).run(request, rules))
        except Exception as e:
            panel.watch("end", how="blocked", message=f"멈췄어요 ({type(e).__name__})")

    threading.Thread(target=work, daemon=True).start()
    panel.tick()
    panel.root.mainloop()
    return result[0] if result else None
