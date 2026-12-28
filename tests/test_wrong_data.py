"""Answers nobody expects: with random parts of its data changed, every screen still draws and never stops the panel."""

import copy
import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from plugin import providers
from scenes import SCENES, Screen

ROUNDS = 40
ODD = (
    None,
    "",
    "x",
    "12",
    -1,
    0,
    3.7,
    10**30,
    float("nan"),
    float("inf"),
    float("-inf"),
    True,
    [],
    {},
    [None],
    [[]],
    {"a": []},
    "é\x00",
)


def places(data, at=()):
    """The path to each value inside this JSON."""
    yield at
    for key, value in data.items() if isinstance(data, dict) else enumerate(data) if isinstance(data, list) else ():
        yield from places(value, (*at, key))


def spoil(data, dice):
    """The same JSON with one to three values changed, or taken out."""
    data = copy.deepcopy(data)
    for _ in range(dice.randint(1, 3)):
        *way, last = dice.choice(list(places(data))) or (None,)
        if last is None:
            return copy.deepcopy(dice.choice(ODD))
        inside = data
        for key in way:
            inside = inside[key]
        if isinstance(inside, dict) and dice.random() < 0.3:
            del inside[last]
        else:
            inside[last] = copy.deepcopy(dice.choice(ODD))
    return data


class WrongData(unittest.TestCase):
    def read(self, reading):
        """What the provider makes of this file."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "host.json")
            path.write_text(json.dumps(reading))
            found = providers.HostProvider._read(str(path))
        return found if isinstance(found, dict) else None

    @patch.object(Screen, "expected", Exception)
    def test_no_screen_breaks(self):
        for name, (t, app, setup) in SCENES.items():
            web, files = setup.get("web") or {}, setup.get("files") or {}
            dice = random.Random(name)
            for turn in range(ROUNDS if web or files else 0):
                bad = dict(setup)
                if web:
                    bad["web"] = {u: spoil(a, dice) if isinstance(a, (dict, list)) else a for u, a in web.items()}
                if files:
                    spoiled = {f: [*r[:-1], self.read(spoil(r[-1], dice))] for f, r in files.items()}
                    bad["files"] = {f: r for f, r in spoiled.items() if r[-1]}
                with self.subTest(name, turn=turn):
                    screen = Screen(app, **bad)
                    for question in ("wants_focus", "relevant", "status"):
                        screen.ask(question)
                    screen.draw(t)


if __name__ == "__main__":
    unittest.main()
