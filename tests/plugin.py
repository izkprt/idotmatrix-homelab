"""Loads the plugin once for every test, the way DeskDot does. Needs the Python where DeskDot is installed."""

from pathlib import Path

from deskdot.apps import load_plugins

ROOT = Path(__file__).parents[1]

if load_plugins(ROOT / "plugins") != ["homelab"]:
    raise ImportError("the plugin did not load, see the log above")

from homelab_screens import __version__ as VERSION  # noqa: E402, F401
from homelab_screens import check, draw, providers, rules, texts  # noqa: E402, F401
