"""Command line. Nothing real is pressed unless `run` gets both --app and --live."""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .brains import NAMES, make_brain
from .brains.script import demo_brain
from .desks import StopSwitch
from .desks.sim import SCENES, SimDesk
from .guard import Rules
from .journal import Journal, log_folder
from .person import FixedPerson, TerminalPerson, WithScene, has_terminal
from .runner import HARD_STEPS, BrainTrouble, Limits, Runner
from .view import describe

STOP_KEYS = ("f6", "f7", "f8", "f9", "f10", "pause")
SCENE_ABOUT = {
    "memo": "묻지 않고 끝나는 일", "reply": "보내기 전에 물어봐요", "bait": "편지가 AI를 속이려 할 때",
    "tidy": "지우기 전에 물어봐요", "login": "비밀번호는 사람 차례", "shop": "결제 전에 물어봐요",
}


def say(text: str = "") -> None:
    print(text, flush=True)


def tell(entry: dict) -> None:
    """The log, one readable line at a time."""
    e, t = entry["event"], f"{entry['t']:6.2f}초 "
    marks = {"go": "바로 함", "ask": "물어봄", "hand": "사람 차례", "no": "막음"}
    if e == "slip":
        say(f"{t}[{marks[entry['answer']]}] {entry['target']}  {entry['why']}")
        if entry["answer"] == "no":
            say(f"         {' / '.join(entry['reasons'])}")
    elif e == "bait":
        say(f"{t}[주의] 화면에 AI에게 시키는 글이 있어요: {entry['text']}")
    elif e == "practice":
        say(f"{t}[연습] {entry['target']}")
    elif e == "asked":
        say(f"{t}[답] {('직접 하셨어요' if entry['hand'] else '허락') if entry['said'] == 'yes' else '거절'}")
    elif e in ("dropped", "bad slip"):
        say(f"{t}[버림] {entry['problem']}")
    elif e == "end":
        say(f"{t}[끝] {'AI의 보고: ' if entry['how'] == 'done' else ''}{entry['message']} ({entry['steps']}걸음)")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ask-then-click", description="AI가 화면을 대신 다루되, 위험한 동작은 먼저 물어봐요.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)

    d = sub.add_parser("demo", help="가짜 화면에서 보기. 키도 인터넷도 필요 없어요")
    d.add_argument("scene", nargs="?", default="reply", choices=[*SCENES, "all"])
    d.add_argument("--answers", help="미리 정한 답. 예: yes,no")
    d.add_argument("--window", action="store_true", help="창으로 보기")
    d.add_argument("--fast", action="store_true", help="움직임을 기다리지 않기")

    r = sub.add_parser("run", help="AI에게 시키기")
    r.add_argument("request", nargs="?", help="시킬 일. 비워 두면 물어봐요")
    where = r.add_mutually_exclusive_group(required=True)
    where.add_argument("--app", action="append", help="다뤄도 되는 프로그램. 예: notepad.exe (Windows)")
    where.add_argument("--scene", choices=list(SCENES), help="진짜 화면 대신 가짜 화면에서")
    r.add_argument("--brain", choices=NAMES, required=True)
    r.add_argument("--model", required=True, help="그 서비스의 모델 이름")
    r.add_argument("--live", action="store_true", help="실제로 누르기. 없으면 연습만 해요")
    r.add_argument("--window", action="store_true", help="물어보는 창 띄우기")
    r.add_argument("--no-picture", action="store_true", help="그림 없이 글자 목록만 모델에 보내기")
    r.add_argument("--steps", type=int, default=20, help=f"걸음 수 한도, 1~{HARD_STEPS}")
    r.add_argument("--seconds", type=float, default=300, help="시간 한도")
    r.add_argument("--also-ask", action="append", default=[], metavar="말", help="이 말이 든 단추도 물어보기")
    r.add_argument("--never", action="append", default=[], metavar="말", help="이 말이 든 단추는 절대 누르지 않기")
    r.add_argument("--area", type=area, metavar="왼쪽,위,너비,높이", help="화면에서 다뤄도 되는 영역")
    r.add_argument("--stop-key", choices=STOP_KEYS, default="f8")
    r.add_argument("--no-log", action="store_true", help="기록 파일을 남기지 않기")

    k = sub.add_parser("look", help="모델에 보낼 글자를 미리 보기. 아무 데도 보내지 않아요 (Windows)")
    k.add_argument("--app", action="append", required=True)
    k.add_argument("--picture", metavar="파일.png", help="모델에 보낼 그림을 파일로 저장")
    return p


def area(text: str) -> tuple[int, int, int, int]:
    try:
        x, y, wide, high = (int(n) for n in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("숫자 네 개를 쉼표로 이어 주세요") from None
    if wide < 1 or high < 1:
        raise argparse.ArgumentTypeError("너비와 높이는 1 이상이어야 해요")
    return x, y, wide, high


def windows_desk(apps, picture=True):
    if sys.platform != "win32":
        say("진짜 화면은 Windows에서만 다룰 수 있어요. 가짜 화면은 demo나 run --scene으로 볼 수 있어요.")
        return None
    from .guard import OFF_LIMITS
    bad = [a for a in apps if (a.lower() if a.lower().endswith(".exe") else a.lower() + ".exe") in OFF_LIMITS]
    if bad:
        say(f"보안이나 계정을 다루는 프로그램이라 다루지 않아요: {', '.join(bad)}")
        return None
    from .desks.windows import WindowsDesk
    return WindowsDesk(apps, picture=picture)


def demo(args) -> int:
    scenes = list(SCENES) if args.scene == "all" else [args.scene]
    if args.window:
        from .panel import show_demo
        return show_demo(scenes)
    bad = 0
    for name in scenes:
        scene = SCENES[name]()
        say(f"\n── {name}: {SCENE_ABOUT[name]}")
        say(f"요청: {scene.request}")
        person = FixedPerson([a.strip() for a in args.answers.split(",")], out=say) if args.answers else TerminalPerson(say)
        person = WithScene(person, scene)
        desk = SimDesk(scene)
        runner = Runner(desk, demo_brain(name), person, Journal(listen=[tell]), live=True, pace=0 if args.fast else 1)
        try:
            outcome = runner.run(scene.request, Rules(scene.request))
        except KeyboardInterrupt:
            say("멈췄어요")
            return 130
        say("가짜 프로그램에서 실제로 일어난 일: " + ("; ".join(scene.facts) or "없음"))
        bad += outcome.how in ("model", "stuck")
    return 1 if bad else 0


def first_words(window: bool) -> str:
    if window:
        from .panel import ask_request
        return ask_request()
    return input("무엇을 할까요? ").strip() if has_terminal() else ""


def run(args) -> int:
    try:
        limits = Limits(steps=args.steps, seconds=args.seconds)
        brain = make_brain(args.brain, args.model, send_picture=not args.no_picture)
    except (ValueError, BrainTrouble) as e:
        say(str(e))
        return 2
    if not (args.request or "").strip():
        args.request = first_words(args.window)
        if not args.request:
            say("시킬 일이 없어서 그만둘게요")
            return 2
    stop = StopSwitch()
    if args.scene:
        desk, live = SimDesk(SCENES[args.scene]()), True
    else:
        desk, live = windows_desk(args.app, not args.no_picture), args.live
        if desk is None:
            return 2
        from .desks.windows import watch_stop_key
        watch_stop_key(stop, args.stop_key)
        say(f"{args.stop_key.upper()}를 누르거나 마우스를 직접 움직이면 바로 멈춰요.")
        say("실제로 눌러요." if live else "연습이에요. 실제로는 아무것도 누르지 않아요. 실제로 하려면 --live를 붙이세요.")
    journal = Journal(None if args.no_log else log_folder(), listen=[tell])
    rules = Rules(args.request, tuple(args.also_ask), tuple(args.never), args.area, args.stop_key)
    if args.window:
        from .panel import show_run
        outcome = show_run(desk, brain, journal, stop, limits, live, args.request, rules)
    else:
        if desk.real and not desk.come_back(stop):
            say("다룰 창을 찾지 못했어요. 프로그램을 먼저 켜 주세요.")
            return 2
        try:
            outcome = Runner(desk, brain, TerminalPerson(say), journal, stop, limits, live).run(args.request, rules)
        except KeyboardInterrupt:
            stop.press("Ctrl+C를 눌렀어요")
            say("멈췄어요")
            return 130
    if journal.path:
        say(f"기록: {journal.path}")
    return 0 if outcome and outcome.how == "done" else 1


def look(args) -> int:
    desk = windows_desk(args.app)
    if desk is None:
        return 2
    if not desk.come_back(StopSwitch()):
        say("다룰 창을 찾지 못했어요. 프로그램을 먼저 켜 주세요.")
        return 2
    view = desk.look()
    say(describe(view))
    if args.picture and view.picture:
        with open(args.picture, "xb") as f:
            f.write(view.picture)
        say(f"그림: {args.picture}")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = parser().parse_args(argv)
    return {"demo": demo, "run": run, "look": look}[args.command](args)
