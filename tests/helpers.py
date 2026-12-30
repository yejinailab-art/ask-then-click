from ask_then_click.brains.script import ScriptBrain, step
from ask_then_click.desks.sim import Item, Scene, SimDesk
from ask_then_click.guard import Rules, judge
from ask_then_click.journal import Journal
from ask_then_click.person import FixedPerson
from ask_then_click.runner import Limits, Runner
from ask_then_click.slip import Slip
from ask_then_click.view import Mark, View


def view_of(*marks, app="notes.exe", title="노트", allowed=True):
    placed = tuple(m if m.box != (0, 0, 0, 0) else Mark(**{**m.__dict__, "box": (10, 10 + 40 * n, 200, 30)}) for n, m in enumerate(marks))
    return View(1, app, title, (0, 0, 1000, 800), placed, allowed=allowed)


def mark(role, name, value="", **more):
    more.setdefault("id", "m1")
    return Mark(role=role, name=name, value=value, box=(0, 0, 0, 0), **more)


def ask(move, *marks, text="", on="m1", request="부탁", risk="none", rules=None, **view):
    needs = move in ("press", "press_twice", "menu_press", "put", "add", "roll")
    return judge(Slip(1, move, on if needs else "", text, risk=risk), view_of(*marks, **view), rules or Rules(request))


class Board(Scene):
    """A blank pretend program that tests fill in."""

    app, title = "board.exe", "판"

    def __init__(self, *items, on_press=None):
        self.start, self.on_press = items, on_press
        super().__init__()

    def build(self):
        self.show(*self.start)

    def pressed(self, item, times):
        self.facts.append(item.name)
        if self.on_press:
            self.on_press(self, item)


def go(scene, steps, answers=(), limits=Limits(), live=True, request="부탁", rules=None, person=None, stop=None, watch=None, desk=None, journal=None):
    desk = desk or SimDesk(scene)
    brain = ScriptBrain(steps)
    person = person or FixedPerson(answers)
    journal = journal or Journal()
    runner = Runner(desk, brain, person, journal, stop, limits, live, pace=0, settle=0, watch=watch)
    outcome = runner.run(request, rules)
    return outcome, desk, person, journal, brain


__all__ = ["Board", "Item", "Journal", "Limits", "Rules", "SimDesk", "ask", "go", "mark", "step", "view_of"]
