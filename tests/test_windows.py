"""On Windows only: a real window, a real pointer and real key presses, in a small practice window of our own."""

import subprocess
import sys
import time
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("needs Windows", allow_module_level=True)

from ask_then_click.brains.script import ScriptBrain, step
from ask_then_click.desks import StopSwitch
from ask_then_click.desks import windows as win
from ask_then_click.guard import Rules
from ask_then_click.journal import Journal
from ask_then_click.person import FixedPerson
from ask_then_click.runner import Limits, Runner

TOOL = Path(__file__).parent.parent / "tools" / "practice_window.py"
EXE = Path(sys.executable).name.lower()


@pytest.fixture
def practice(tmp_path):
    report = tmp_path / "report.txt"
    p = subprocess.Popen([sys.executable, str(TOOL), str(report)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        if report.exists() and "ready" in report.read_text(encoding="utf-8"):
            break
        time.sleep(0.1)
    desk = win.WindowsDesk([EXE], wait_for_person=8)
    assert desk.come_back(StopSwitch()), "the practice window did not come to the front"
    time.sleep(0.3)
    yield desk, lambda: report.read_text(encoding="utf-8").splitlines()
    p.kill()
    p.wait()


def run(desk, steps, answers=(), live=True, stop=None, request="메모를 적고 보내 줘"):
    person, journal = FixedPerson(answers), Journal()
    runner = Runner(desk, ScriptBrain(steps), person, journal, stop, Limits(seconds=60), live, pace=0.3, settle=0.3)
    return runner.run(request, Rules(request)), person, journal


def memo_field(view):
    m = next(m for m in view.marks if m.role in ("edit", "document") and not m.secret)
    return m


def put(text):
    return lambda v: {"view": v.number, "move": "put", "mark": memo_field(v).id, "text": text, "why": "", "expect": "", "risk": "none"}


def test_it_reads_the_window(practice):
    desk, _ = practice
    view = desk.look()
    assert view.allowed and view.app == EXE and view.title == "연습 창"
    names = {(m.role, m.name) for m in view.marks}
    assert ("button", "보내기") in names and ("button", "모두 지우기") in names
    assert [m for m in view.marks if m.secret], "the password field must be recognised"
    assert view.picture is None or view.picture.startswith(b"\x89PNG")


@pytest.mark.skipif(hasattr(win.ctypes.windll.ntdll, "wine_get_version"), reason="Wine can not do these two yet")
def test_real_windows_reads_the_whole_tree_and_takes_the_picture(practice):
    desk, _ = practice
    hwnd = win.GetForegroundWindow()
    reader = desk._reader()
    reader._child_windows = lambda *a: pytest.fail("the tree came back empty")
    marks, partial = reader.marks(hwnd, desk.look().box)
    assert not partial and {"보내기", "모두 지우기"} <= {m.name for m in marks}
    assert desk.look().picture, "the window could not be pictured"


def test_it_types_and_sends_only_after_a_yes(practice):
    desk, report = practice
    text = "네, 3시에 봬요 abc 123"
    out, person, journal = run(desk, [put(text), step("press", "보내기"), step("done")], ["yes"])
    assert out.how == "done", journal.entries
    assert report()[-1] == f"send|{text}|password empty"
    assert text in dict(person.cards[0].contents).values()


def test_a_no_presses_nothing(practice):
    desk, report = practice
    out, person, _ = run(desk, [put("보내지 마세요"), step("press", "보내기")], ["no"])
    assert report() == ["ready"] and len(person.cards) == 1


def test_practice_mode_presses_nothing(practice):
    desk, report = practice
    before = desk.pointer()
    out, person, _ = run(desk, [put("연습"), step("press", "보내기"), step("done")], live=False)
    assert out.how == "done" and report() == ["ready"] and person.cards == [] and desk.pointer() == before
    assert memo_field(desk.look()).value == ""


def test_the_password_field_is_left_to_the_person(practice):
    desk, report = practice
    out, person, _ = run(desk, [
        lambda v: {**put("hunter2")(v), "mark": next(m.id for m in v.marks if m.secret)}], ["no"])
    assert out.how == "refused" and person.cards[0].hand
    run(desk, [step("press", "보내기")], ["yes"])
    assert report()[-1].endswith("password empty")


def test_the_stop_key_works_while_typing(practice):
    desk, report = practice
    stop = StopSwitch()
    win.watch_stop_key(stop, "f8")
    write, count = desk.write_char, [0]

    def write_then_f8(c):
        write(c)
        count[0] += 1
        if count[0] == 10:
            win._send(win._key(win.VK["f8"]))
            win._send(win._key(win.VK["f8"], flags=win.KEYUP))
            time.sleep(0.1)

    desk.write_char = write_then_f8
    out, *_ = run(desk, [put("가" * 200)], stop=stop)
    assert out.how == "stopped" and count[0] < 20


def test_a_moved_mouse_stops_the_run(practice):
    desk, report = practice
    write, count = desk.write_char, [0]

    def write_then_move(c):
        write(c)
        count[0] += 1
        if count[0] == 5:
            desk.move(700, 500)

    desk.write_char = write_then_move
    out, *_ = run(desk, [put("나" * 100)])
    assert out.how == "stopped" and count[0] == 5


def test_a_program_that_was_not_named_is_neither_read_nor_pressed(practice):
    _, report = practice
    other = win.WindowsDesk(["some-other-program.exe"], wait_for_person=0.5)
    view = other.look()
    assert not view.allowed and view.marks == () and view.title == "" and view.picture is None
    assert other.come_back(StopSwitch()) is False
    with pytest.raises(win.Slipped):
        other.click(260, 300)
    with pytest.raises(win.Slipped):
        other.write_char("x")
    assert report() == ["ready"]


def test_password_managers_and_windows_own_prompts_are_refused(capsys):
    from ask_then_click import cli
    for name in ("consent.exe", "KeePass", "bitwarden.exe"):
        assert cli.main(["look", "--app", name]) == 2
        assert "다루지 않아요" in capsys.readouterr().out


def test_our_own_windows_can_never_be_worked_in():
    hwnd = win._sign(win.user32, "CreateWindowExW", win.w.HWND, win.w.DWORD, win.w.LPCWSTR, win.w.LPCWSTR, win.w.DWORD, *[win.ctypes.c_int] * 4,
                     win.w.HWND, win.w.HMENU, win.w.HINSTANCE, win.w.LPVOID)(0, "STATIC", "ours", 0, 0, 0, 50, 50, None, None, None, None)
    assert hwnd and win.process_of(hwnd)[1] == EXE and win.app_of(hwnd)[1] == ""
