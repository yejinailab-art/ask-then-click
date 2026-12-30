import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from ask_then_click import cli, person
from ask_then_click.desks import StopSwitch
from ask_then_click.runner import Card

SRC = str(Path(__file__).parent.parent / "src")
CARD = Card("'보내기' 누르기", "press", "보내기", ("다른 사람에게 보내요",), ("send",), (("받는 사람", "지우"),), "보낼게요")


def test_every_demo_runs_without_a_key_or_a_terminal(capsys):
    assert cli.main(["demo", "all", "--fast", "--answers", "yes"]) == 0
    out = capsys.readouterr().out
    assert "sent to 지우" in out and "saved: 장보기" in out and "해도" not in out


def test_without_a_terminal_every_question_is_a_no():
    env = {**os.environ, "PYTHONPATH": SRC, "PYTHONIOENCODING": "utf-8"}
    run = subprocess.run([sys.executable, "-m", "ask_then_click", "demo", "shop", "--fast"], stdin=subprocess.DEVNULL, capture_output=True, env=env, timeout=60)
    out = run.stdout.decode("utf-8")
    assert "일어난 일: 없음" in out and "paid" not in out


def test_run_needs_a_place_a_brain_and_a_model():
    for args in (["run", "x"], ["run", "x", "--app", "a.exe"], ["run", "x", "--app", "a.exe", "--scene", "memo", "--brain", "local", "--model", "m"],
                 ["run", "x", "--scene", "memo", "--brain", "local"]):
        with pytest.raises(SystemExit):
            cli.main(args)
    assert cli.main(["run", "x", "--scene", "memo", "--brain", "local", "--model", "m", "--steps", "1000"]) == 2


@pytest.mark.skipif(sys.platform == "win32", reason="this is about other systems")
def test_the_real_screen_is_refused_off_windows(capsys):
    assert cli.main(["run", "x", "--app", "a.exe", "--brain", "local", "--model", "m", "--live"]) == 2
    assert "Windows" in capsys.readouterr().out


@pytest.mark.parametrize("typed,said", [("same", "yes"), ("", "no"), ("y", "no"), ("yes", "no"), (None, "no")])
def test_only_the_new_number_approves(monkeypatch, typed, said):
    lines = []
    monkeypatch.setattr(person, "has_terminal", lambda: True)
    monkeypatch.setattr(person.secrets, "randbelow", lambda n: 37)
    monkeypatch.setattr(person, "read_line", lambda stop, seconds: "47\n" if typed == "same" else typed)
    assert person.TerminalPerson(lines.append).decide(CARD, StopSwitch(), 5) == said
    assert any("47" in line for line in lines) and any("지우" in line for line in lines)


@pytest.mark.skipif(sys.platform == "win32", reason="uses a Unix pseudo-terminal")
def test_keys_typed_before_the_question_do_not_count(monkeypatch):
    pty = pytest.importorskip("pty")
    ours, theirs = pty.openpty()
    with os.fdopen(theirs, "r") as end:
        monkeypatch.setattr(sys, "stdin", end)
        os.write(ours, b"47\n")
        time.sleep(0.1)
        threading.Timer(0.4, lambda: os.write(ours, b"later\n")).start()
        assert person.read_line(StopSwitch(), 3).strip() == "later"
        assert person.read_line(StopSwitch(), 0.2) is None
    os.close(ours)


# the window ----------------------------------------------------------------------
def no_window():
    if sys.platform == "win32":  # Windows always has a screen, so this is a real failure
        raise
    pytest.skip("no display")


@pytest.fixture
def panel():
    tk = pytest.importorskip("tkinter")
    from ask_then_click.desks.sim import SCENES, SimDesk
    from ask_then_click.panel import Panel
    try:
        p = Panel(desk=SimDesk(SCENES["reply"]()))
    except tk.TclError:
        no_window()
    yield p
    if not p.closed:
        p.close()


def turn(p, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while not p.events.empty():
            p._take(*p.events.get())
        p.draw()
        p.root.update()
        time.sleep(0.01)


def test_the_approve_button_sleeps_at_first_and_needs_a_real_press(panel):
    from ask_then_click.panel import WindowPerson
    got = []
    worker = threading.Thread(target=lambda: got.append(WindowPerson(panel).decide(CARD, panel.stop, 5)))
    worker.start()
    draw = panel.draw

    def slow_draw():  # as on a slow computer: the question takes longer to appear than the button sleeps
        fresh = panel.question and panel.question["shown"] is None
        draw()
        if fresh:
            assert len(panel.hot) == 8  # stop, six scenes and "no": "yes" is not there yet
            seen.append(True)

    seen = []
    panel.draw = slow_draw
    while not panel.question:
        time.sleep(0.01)
        while not panel.events.empty():
            panel._take(*panel.events.get())
    time.sleep(1.0)
    panel.draw()
    panel.root.update()
    assert seen and len(panel.hot) == 8
    panel.draw = draw
    for key in ("<Return>", "<space>", "y"):
        panel.root.event_generate(key if key.startswith("<") else f"<Key-{key}>")
    turn(panel, 1.2)
    assert not got and len(panel.hot) == 9
    x1, y1, x2, y2 = panel.hot[1][0]  # drawn after "stop" and before "no"
    panel.c.event_generate("<Button-1>", x=(x1 + x2) // 2, y=(y1 + y2) // 2)
    turn(panel, 0.2)
    worker.join(2)
    assert got == ["yes"]


def test_the_window_plays_a_whole_scene():
    pytest.importorskip("tkinter")
    from ask_then_click.panel import show_demo
    if not (sys.platform == "win32" or os.environ.get("DISPLAY")):
        pytest.skip("no display")
    assert show_demo(["shop"], answers=["no"], pace=0.1, hold=0.1, read_time=0.1) == 0


def test_no_answer_in_time_is_a_no(panel):
    from ask_then_click.panel import WindowPerson
    got = []
    worker = threading.Thread(target=lambda: got.append(WindowPerson(panel).decide(CARD, panel.stop, 0.3)))
    worker.start()
    turn(panel, 0.6)
    worker.join(2)
    assert got == ["no"] and panel.question is None


def test_the_request_box(monkeypatch):
    tk = pytest.importorskip("tkinter")
    from ask_then_click.panel import ask_request
    try:
        tk.Tk().destroy()
    except tk.TclError:
        no_window()

    def fill(root):
        root.box.insert("1.0", "장보기 목록을\n적어 줘")
        root.update()
        root.start()

    monkeypatch.setattr(tk.Tk, "mainloop", fill)
    assert ask_request() == "장보기 목록을 적어 줘"


def test_an_empty_request_starts_nothing(monkeypatch):
    monkeypatch.setattr(cli, "has_terminal", lambda: False)
    assert cli.main(["run", "--scene", "memo", "--brain", "local", "--model", "m"]) == 2


def test_the_window_for_run_on_the_pretend_screen(monkeypatch):
    pytest.importorskip("tkinter")
    if not (sys.platform == "win32" or os.environ.get("DISPLAY")):
        pytest.skip("no display")
    from ask_then_click import panel as module
    from ask_then_click.brains.script import demo_brain
    from ask_then_click.desks.sim import SCENES, SimDesk
    from ask_then_click.guard import Rules
    from ask_then_click.journal import Journal
    from ask_then_click.runner import Limits
    tick = module.Panel.tick

    def press_yes_then_close(self):
        self.auto, self.read_time = ["yes"], 0.1
        if self.end:
            self.root.after(50, self.close)
        tick(self)

    monkeypatch.setattr(module.Panel, "tick", press_yes_then_close)
    scene = SCENES["shop"]()
    out = module.show_run(SimDesk(scene), demo_brain("shop"), Journal(), StopSwitch(), Limits(), True, scene.request, Rules(scene.request))
    assert out.how == "done" and scene.facts == ["paid 3200"]
