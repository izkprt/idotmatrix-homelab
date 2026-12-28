"""What the screens share: settings, and how each kind of screen reads its data."""

from __future__ import annotations

import time
from typing import Any

from pydantic import Field

from deskdot.engine import App, AppSettings, Choice
from deskdot.gfx import Frame

from .draw import AMBER, BLUE, GREEN, GREY, RED, RGB, heading
from .rules import DOWN, MAINTENANCE, PENDING, STALE_AFTER, UP, limits
from .texts import TEXT, plain

LANGUAGES = {"en": "English", "pt": "Portugues"}
MAIN_LANGUAGE = Choice("en", LANGUAGES, title="Language of all Homelab screens")
LANGUAGE = Choice("auto", {"auto": "Same as Homelab Status", **LANGUAGES}, title="Language")


class HomelabSettings(AppSettings):
    lang: str = LANGUAGE


class KumaSettings(HomelabSettings):
    url: str = Field("", max_length=120, title="Uptime Kuma address", description="e.g. http://kuma.local:3001")
    slug: str = Field("default", max_length=60, title="Status page slug", description="the part after /status/")


class LimitSettings(HomelabSettings):
    warn: int = Field(80, ge=10, le=100, title="Amber above (%)")
    crit: int = Field(92, ge=10, le=100, title="Red above (%)")
    temp_warn: int = Field(75, ge=30, le=110, title="Temperature: amber above")
    temp_crit: int = Field(88, ge=30, le=110, title="Temperature: red above")


class HostsSettings(LimitSettings):
    title: str = Field("A", max_length=3, title="First server: short name")
    path: str = Field("data/a.json", max_length=80, title="First server: JSON file")
    title2: str = Field("B", max_length=3, title="Second server: short name")
    path2: str = Field("data/b.json", max_length=80, title="Second server: JSON file")


def secret(title: str, description: str) -> Any:
    extra = {"format": "password", "writeOnly": True}
    return Field("", max_length=80, title=title, description=description, json_schema_extra=extra)


def language(app: App) -> str:
    """The language of this screen, or the one chosen in Homelab Status."""
    lang = app.settings.lang
    if lang == "auto":
        try:
            lang = app.ctx._engine.base_settings("homelab_status").get("lang")
        except AttributeError:  # a bare preview
            lang = None
    return lang if lang in LANGUAGES else "en"


class HomelabApp(App):
    """What the screens share. `on_start` tells the providers what this screen needs."""

    background = False  # True: keep reading while other screens are shown, to take over the panel or be skipped

    def on_settings(self) -> None:
        self.on_start()

    def watches_focus(self) -> bool:
        if not self.background:
            return False
        self.on_start()  # a playlist slot can be watched before it is ever shown
        return getattr(self.settings, "takeover", True)

    def provider(self, name: str) -> Any:
        """The provider, or None in a bare preview."""
        try:
            return self.ctx.provider(name)
        except (KeyError, AttributeError):
            return None

    @property
    def lang(self) -> str:
        return language(self)

    @property
    def tr(self) -> dict[str, str]:
        return TEXT[self.lang]

    def message(self, f: Frame, key: str, color: RGB = AMBER, y: int = 14) -> None:
        f.text_center(y, self.tr[key], color)


class KumaApp(HomelabApp):
    uses = ("homelab_kuma",)
    fps = 4.0

    def on_start(self) -> None:
        super().on_start()
        p = self.provider("homelab_kuma")
        if p is not None:
            p.want(self.settings.url, self.settings.slug)

    def monitors(self) -> list[dict[str, Any]] | None:
        """None when there is no data, or it is too old to trust."""
        p = self.provider("homelab_kuma")
        return p.monitors(self.settings.url, self.settings.slug) if p is not None else None

    def monitor(self) -> dict[str, Any] | None:
        """The one named in the settings."""
        return next((m for m in self.monitors() or [] if m["name"] == plain(self.settings.monitor)), None)

    def no_data(self, f: Frame) -> None:
        self.message(f, "nodata" if self.settings.url else "setup")

    def dots(self, f: Frame, ms: list[dict[str, Any]]) -> None:
        """One dot per service, up to three rows at the bottom."""
        colors = {UP: GREEN, DOWN: RED, PENDING: AMBER, MAINTENANCE: BLUE}
        for r in range(0, min(len(ms), 48), 16):
            row = ms[r : r + 16]
            x0 = (32 - (len(row) * 2 - 1)) // 2
            for i, m in enumerate(row):
                f.set(x0 + i * 2, 27 + r // 8, colors.get(m["status"], GREY))


class HostApp(HomelabApp):
    uses = ("homelab_hostfile",)
    fps = 1.0

    def hosts(self) -> list[tuple[str, str]]:
        """[(name, JSON file)] of the one or two servers in the settings."""
        s = self.settings.model_dump()
        return [(plain(s["title" + n]), s["path" + n]) for n in ("", "2") if "path" + n in s]

    def on_start(self) -> None:
        super().on_start()
        p = self.provider("homelab_hostfile")
        if p is not None:
            for _, path in self.hosts():
                p.want(path)

    def data(self, path: str) -> dict[str, Any] | None:
        p = self.provider("homelab_hostfile")
        d = (p.value or {}).get(path) if p is not None else None
        return d if d and time.time() - d["_at"] <= STALE_AFTER else None

    def rows(self) -> tuple[tuple[str, str], ...]:
        return (("CPU", "cpu"), ("RAM", "ram"), (self.tr["disk"], "disk"), ("TMP", "temp"))

    def number(self, d: dict[str, Any], key: str) -> tuple[str, RGB]:
        """The text and its colour; `--` when the server does not send it."""
        v = d.get(key)
        if not isinstance(v, (int, float)):
            return "--", GREY
        warn, crit = limits(self.settings, key)
        return f"{v:.0f}", RED if v >= crit else AMBER if v >= warn else GREEN


class KeyedApp(HomelabApp):
    """Reads one program behind a key."""

    source = ""  # provider
    title = ""  # in TEXT, like the messages
    messages = {"unset": "key", "auth": "badkey"}

    def on_start(self) -> None:
        p = self.provider(self.source)
        if p is not None:
            p.configure(self.settings.url, self.settings.key)

    def value(self) -> dict[str, Any]:
        """{"state": "ok", "items": [...]}, or only another state."""
        p = self.provider(self.source)
        fresh = p is not None and p.age <= max(STALE_AFTER, 2.5 * p.next_interval())
        return (p.value if fresh else None) or {"state": "nodata"}

    def items(self) -> list[dict[str, Any]]:
        return self.value().get("items", [])

    def render(self, f: Frame, t: float) -> None:
        heading(f, 1, self.tr[self.title], BLUE)
        state = self.value()["state"]
        if state == "ok":
            self.show(f, t, self.items())
        else:
            self.message(f, self.messages.get(state, "nodata"))

    def show(self, f: Frame, t: float, items: list[dict[str, Any]]) -> None:
        raise NotImplementedError


class ListApp(KeyedApp):
    """Shows one item at a time; the playlist skips it while there is nothing to show."""

    empty = "idle"  # in TEXT
    background = True
    fps = 8.0
    seconds = 8  # per item

    def relevant(self) -> bool:
        return bool(self.items())

    def show(self, f: Frame, t: float, items: list[dict[str, Any]]) -> None:
        if items:
            self.item(f, t % self.seconds, items[int(t // self.seconds) % len(items)], items)
        else:
            self.message(f, self.empty, GREY)

    def item(self, f: Frame, t: float, it: dict[str, Any], items: list[dict[str, Any]]) -> None:
        raise NotImplementedError
