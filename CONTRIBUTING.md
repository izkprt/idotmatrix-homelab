# Contributing

Issues and pull requests are welcome, in English or Portuguese.

- DeskDot loads `plugins/homelab.py`; the screens are in `plugins/homelab_screens/`, and its `__init__.py` says what each
  file has. DeskDot's own docs explain apps, settings and providers.
- To try a change without a panel, start DeskDot with `uv run deskdot serve --sim` and copy both into its `plugins/` folder.
- To run the tests you need Python 3.12 or 3.13 and the DeskDot version they were drawn with:

  ```sh
  pip install "deskdot @ git+https://github.com/shivpatel2468/idotmatrix@v3.10.3" pytest pytest-xdist
  pytest -n auto tests
  ```

  The installer's own tests take about 2 minutes and need Linux. This runs all the others, in seconds:
  `pytest -n auto tests --ignore tests/test_install.py`
- The style is checked with [Ruff](https://docs.astral.sh/ruff/): `ruff check` and `ruff format`.
- `tests/screens.png` has every screen in every state. If you change a screen or add one, add its scenes to
  `tests/scenes.py`, run `python tests/scenes.py`, look at the new picture and commit it. It also redraws the pictures
  in `docs/`.
- The scripts and the installer are plain `sh`, checked with [ShellCheck](https://www.shellcheck.net/) and tested on made-up
  machines in `tests/test_scripts.py` and `tests/test_install.py`. From a copy of the project, `sudo sh install.sh` uses
  that copy instead of downloading. `tests/clean_machine.sh` runs it for real, on a machine you can throw away; GitHub does
  that in each pull request, on x86 and on ARM, both from nothing and over the newest release.
- Every Monday GitHub runs all the tests with the newest DeskDot, to notice a change there before the users do.
- `tests/test_wrong_data.py` changes the data of every screen at random: a wrong answer must never stop the panel. Read what
  comes from outside with care in `providers.py`, because DeskDot does not forgive an error in `relevant` or `wants_focus`.
- `tests/test_docs.py` checks that both READMEs say the same, and that what they name exists.
- Texts are in the `TEXT`, `DAYS` and `CONDITIONS_PT` tables of `texts.py`. A new language needs an entry in `TEXT` and `DAYS`
  and an option in `LANGUAGES` in `base.py`. The font has no accents. What `install.sh check` says about the screens is in
  `check.py`; if a screen gets a new reason in `problems`, add its translation to `REASONS_PT`.
- When reporting a bug, include what `install.sh check` says. In a log, remove addresses, keys and names first.

## Your own screen

Without code, DeskDot has **Text Studio** (place texts by clicking on the preview) and **Custom** (see the
[README](README.md#your-own-screen)). To use your servers' numbers or Uptime Kuma, write a small file. This one shows the
memory of a server in big digits:

```python
from pydantic import Field

from deskdot.engine import register
from homelab_screens.base import HostApp, LimitSettings
from homelab_screens.draw import AMBER, BLUE, heading, large

WORDS = {"en": "MEMORY", "pt": "MEMORIA"}


class MemorySettings(LimitSettings):  # brings the language and the limits; HostApp needs `title` and `path`
    title: str = Field("A", max_length=8, title="Server name")
    path: str = Field("data/a.json", max_length=80, title="JSON file")


@register
class MyMemory(HostApp):
    id = "my_memory"
    name = "My Memory"
    description = "The memory of one server."
    icon = "memory-stick"
    category = "data"
    Settings = MemorySettings

    def render(self, f, t):  # the panel is 32x32; x goes right, y goes down
        heading(f, 1, WORDS[self.lang], BLUE)
        d = self.data(self.settings.path)
        if d is None:  # no file, or it is too old
            self.message(f, "nodata", AMBER)
            return
        text, color = self.number(d, "ram")
        large(f, 13, text + "%", color)
        f.bar(1, 26, 30, 3, (d.get("ram") or 0) / 100, color)
```

Save it as `homelab_mine.py` next to `homelab.py` in DeskDot's `plugins/` folder and restart DeskDot. Keep a name that
starts with `homelab_`: DeskDot loads the files in alphabetical order, and this one needs `homelab.py` first. Updates do not
touch it.

What your screen can read:

| Data | Start from | Then use |
| --- | --- | --- |
| a server, or any JSON file | `HostApp` | `self.data(path)`: every field of the file |
| Uptime Kuma | `KumaApp`, with `KumaSettings` | `self.monitors()`: `name` (in capitals), `status`, `ping`... of each service |
| what DeskDot has, such as `weather` | `HomelabApp`, with `uses = ("weather",)` | `self.provider("weather").value` |
| another program | a new provider, like the ones in `providers.py`, added to DeskDot's list as in `__init__.py` | [DeskDot's guide](https://github.com/shivpatel2468/idotmatrix/blob/main/docs/APP_SDK.md) |

The first two are `None` when there was no news for 2 minutes, and the last ones until the first answer. So a script that
writes `{"battery": 80}` to a file every minute is enough for a new screen: `self.data(path)["battery"]`.

To take over the panel when something is wrong, see how `HomelabDisks` in `servers.py` uses `AlertApp`. If your screen could
help others, send it in a pull request.

## Ideas

Ideas that would help: more languages, other download clients or media servers, temperature on more machines
(`scripts/host-metrics.sh` knows Intel, AMD and Raspberry Pi sensors; others show `--`).

## A release

`install.sh` downloads the files of its own version, so set `VERSION` in it to the new tag, and `__version__` in
`plugins/homelab_screens/__init__.py` to the same number: the screens compare it with the newest release. The release needs
`install.sh`, the three files of `scripts/` and `homelab.zip`, made with
`git archive --format=zip -o homelab.zip HEAD:plugins`.
