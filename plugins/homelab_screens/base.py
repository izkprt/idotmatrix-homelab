"""What the screens share: settings, and how each kind of screen reads its data."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, ClassVar
from weakref import WeakKeyDictionary

from pydantic import Field

from deskdot.engine import App, AppSettings, Choice
from deskdot.gfx import Frame

from .draw import AMBER, BLUE, GREEN, GREY, RED, RGB, heading, in_words
from .rules import DOWN, MAINTENANCE, PENDING, STALE_AFTER, TURN, UP, is_number, limits
from .texts import TEXT, plain, short_names

LANGUAGES = {"en": "English", "pt": "Portugues"}
MAIN_LANGUAGE = Choice("en", LANGUAGES, title="Language of all Homelab screens")
LANGUAGE = Choice("auto", {"auto": "Same as Homelab Status", **LANGUAGES}, title="Language")
HOLD = Field(10, ge=0, le=1440, title="Hold the panel for (minutes)", description="0 = until it is solved")
MORE = Field("", max_length=8000, title="More servers", description="One on each line: NAME=/path/to/file.json")

NOT_YET = "no data yet"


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
    more: str = MORE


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

    def problems(self) -> list[str]:
        """Why something is missing on this screen. In English, like the rest of the studio."""
        return []

    def status(self) -> dict[str, Any]:
        """The studio shows this under the preview."""
        found = self.problems()
        return {"problem": "; ".join(found)} if found else {}

    def message(self, f: Frame, key: str, color: RGB = AMBER, y: int = 14) -> None:
        f.text_center(y, self.tr[key], color)


class Turns:
    """DeskDot shows the first screen that asks for the panel, so the ones with an alert take turns."""

    def __init__(self) -> None:
        self.screens: WeakKeyDictionary[AlertApp, None] = WeakKeyDictionary()
        self.offer: tuple[AlertApp, AlertApp] | None = None  # (who gave its turn away, to whom)

    def mine(self, screen: AlertApp) -> bool:
        if screen not in self.screens:  # say no once, so that DeskDot also asks the next ones
            self.screens[screen] = None
            return False
        if self.offer and self.offer[0] is screen:  # nobody took it: that one left the playlist
            self.screens.pop(self.offer[1], None)
        if self.offer and screen in self.offer:
            self.offer = None
        if not screen.insists():
            return False
        waiting = [s for s in self.screens if s.insists()]
        turn = waiting[int(time.time() // TURN) % len(waiting)]
        if turn is not screen and self.offer is None:
            self.offer = (screen, turn)
        return turn is screen


class AlertApp(HomelabApp):
    """Takes over the panel for a while when something is wrong. Its settings have `hold`, and maybe `takeover`."""

    background = True

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self.since: dict[Any, float] = {}  # alert -> when it was first seen

    def alerts(self) -> set[Any] | None:
        """What is wrong now. None = no news, so what was wrong may still be."""
        raise NotImplementedError

    def insists(self) -> bool:
        """True while the newest alert is recent enough to hold the panel."""
        if not getattr(self.settings, "takeover", True):
            return False
        now, found = time.time(), self.alerts()
        if found is not None:
            self.since = {a: self.since.get(a, now) for a in found}
        hold = self.settings.hold * 60
        return bool(found) and (not hold or now - max(self.since.values()) < hold)

    def wants_focus(self) -> bool:
        return self.ctx.shared("homelab_alerts", lambda *_: Turns()).mine(self)


class KumaApp(HomelabApp):
    uses: ClassVar[tuple[str, ...]] = ("homelab_kuma",)
    fps = 4.0
    needs_kuma = True  # False: the screen also works without it

    def on_start(self) -> None:
        super().on_start()
        p = self.provider("homelab_kuma")
        if p is not None:
            p.want(self, [(self.settings.url, self.settings.slug)] if self.settings.url else [])

    def monitors(self) -> list[dict[str, Any]] | None:
        """None when there is no data, or it is too old to trust."""
        p = self.provider("homelab_kuma")
        return p.monitors(self.settings.url, self.settings.slug) if p is not None else None

    def monitor(self) -> dict[str, Any] | None:
        """The one named in the settings."""
        return next((m for m in self.monitors() or [] if m["name"] == plain(self.settings.monitor)), None)

    def problems(self) -> list[str]:
        out, s, p = super().problems(), self.settings, self.provider("homelab_kuma")
        ms = self.monitors()
        if not s.url:
            return [*out, "set the Uptime Kuma address"] if self.needs_kuma else out
        if ms is None:
            why = p.errors.get((s.url, s.slug)) if p is not None else None
            return [*out, f"Uptime Kuma: {why or NOT_YET}"]
        if not ms:
            return [*out, "the Uptime Kuma status page has no monitors"]
        if hasattr(s, "monitor") and self.monitor() is None:
            return [*out, f"the Uptime Kuma status page has no monitor named {s.monitor}"]
        return out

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
    uses: ClassVar[tuple[str, ...]] = ("homelab_hostfile",)
    fps = 1.0
    room = 8  # letters of a name that fit
    seconds = 5  # per page, when there is more than one
    _first, _urgent, _seen = 0, 0, 0.0

    def hosts(self) -> list[tuple[str, str]]:
        """[(name, JSON file)] of the servers in the settings."""
        s = self.settings.model_dump()
        found = [(s["title" + n], s["path" + n]) for n in ("", "2") if "path" + n in s]
        for line in s.get("more", "").splitlines():
            name, _, path = (part.strip() for part in line.rpartition("="))
            if path:
                found.append((name or Path(path).stem, path))
        names = short_names([plain(name) for name, _ in found], self.room)
        return list(zip(names, (path for _, path in found), strict=True))

    def page(self, t: float, pages: list[Any], urgent: int = 0) -> Any:
        """The page to show now. The first `urgent` ones start every turn; the others go on from the last turn."""
        self._seen, self._urgent = t, urgent
        i, others = int(t // self.seconds) % len(pages), len(pages) - urgent
        return pages[i if i < urgent else urgent + (self._first + i - urgent) % others]

    def on_stop(self) -> None:
        self._first += max(0 if self._urgent else 1, round(self._seen / self.seconds) - self._urgent)
        self._seen = 0.0

    def on_start(self) -> None:
        super().on_start()
        p = self.provider("homelab_hostfile")
        if p is not None:
            p.want(self, [path for _, path in self.hosts() if path])

    def data(self, path: str) -> dict[str, Any] | None:
        p = self.provider("homelab_hostfile")
        d = (p.value or {}).get(path) if p is not None else None
        return d if d and time.time() - d["_at"] <= STALE_AFTER else None

    def rows(self) -> tuple[tuple[str, str], ...]:
        return (("CPU", "cpu"), ("RAM", "ram"), (self.tr["disk"], "disk"), ("TMP", "temp"))

    def problems(self) -> list[str]:
        p = self.provider("homelab_hostfile")
        out = super().problems()
        for title, path in self.hosts():
            d = self.data(path)
            old = (p.value or {}).get(path) if p is not None else None
            if not path:
                why = "set the JSON file"
            elif d is not None:
                why = self.missing(d)
            elif old:
                why = f"no news for {in_words(time.time() - old['_at'])}"
            else:
                why = (p.errors.get(path) if p is not None else None) or NOT_YET
            if why:
                out.append(f"{title}: {why}" if title else why)
        return out if len(out) <= 5 else [*out[:5], f"and {len(out) - 5} more"]

    def missing(self, d: dict[str, Any]) -> str:
        """What this screen needs and the server does not send."""
        return ""

    def senders(self) -> list[tuple[str, str]]:
        """The servers to show. With more than two, the ones that do not have what this screen shows are left out."""
        found = self.hosts()
        have = [(title, path) for title, path in found if not ((d := self.data(path)) and self.missing(d))]
        return have if len(found) > 2 and have else found

    def silent(self) -> bool:
        """No server is sending its numbers."""
        return all(self.data(path) is None for _, path in self.hosts())

    def number(self, d: dict[str, Any], key: str) -> tuple[str, RGB]:
        """The text and its colour; `--` when the server does not send it."""
        v = d.get(key)
        if not is_number(v):
            return "--", GREY
        warn, crit = limits(self.settings, key)
        return f"{v:.0f}", RED if v >= crit else AMBER if v >= warn else GREEN


class KeyedApp(HomelabApp):
    """Reads one program behind a key."""

    source = ""  # provider
    title = ""  # in TEXT, like the messages
    messages = {"unset": "key", "auth": "badkey"}
    reasons = {"unset": "set the address and the API key", "auth": "the API key was refused"}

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

    def problems(self) -> list[str]:
        state, p = self.value()["state"], self.provider(self.source)
        if state == "ok":
            return []
        return [self.reasons.get(state) or (p.why if p is not None else "") or NOT_YET]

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
