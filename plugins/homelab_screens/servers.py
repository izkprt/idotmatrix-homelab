"""The numbers each server sends."""

from __future__ import annotations

import time
from typing import Any

from pydantic import Field

from deskdot.engine import register
from deskdot.gfx import Frame
from deskdot.gfx.font import measure

from .base import HOLD, AlertApp, HomelabSettings, HostApp, HostsSettings, KumaApp, LimitSettings
from .draw import AMBER, BLUE, GREEN, GREY, RED, TRACK, WHITE, heading, large, short_age
from .rules import DAY, UP, Disk, disk_color, disk_health, host_anomalies, ping_anomaly


class HostSettings(LimitSettings):
    title: str = Field("", max_length=8, title="Server name", description="Shown on top; empty = bars instead")
    path: str = Field("data/host.json", max_length=80, title="JSON file")


class DisksSettings(HomelabSettings):
    title: str = Field("A", max_length=8, title="First server: name")
    path: str = Field("data/a.json", max_length=80, title="First server: JSON file")
    title2: str = Field("B", max_length=8, title="Second server: name")
    path2: str = Field("", max_length=80, title="Second server: JSON file", description="Empty = only one server")
    takeover: bool = Field(True, title="Take over the panel when a disk is failing")
    hold: int = HOLD


@register
class HomelabHost(HostApp):
    id = "homelab_host"
    name = "Homelab Host"
    description = "CPU, RAM, disk and temperature of a server, from a small JSON file."
    icon = "cpu"
    category = "data"
    Settings = HostSettings

    def render(self, f: Frame, t: float) -> None:
        [(title, path)] = self.hosts()
        d = self.data(path)
        if d is None:
            f.text_center(1, title or "HOST", BLUE)
            self.message(f, "nodata")
            return
        f.text_center(0, title, BLUE)
        top, step = (8, 6) if title else (0, 8)
        for i, (label, key) in enumerate(self.rows()):
            y, (text, color) = top + i * step, self.number(d, key)
            bar = not title and text != "--"
            f.text(0, y, label, GREY)
            f.text_right(31, y, text, WHITE if bar else color)
            if bar:
                f.bar(0, y + 6, 32, 1, d[key] / 100, color, track=TRACK)


@register
class HomelabHosts(HostApp):
    id = "homelab_hosts"
    name = "Homelab Two Hosts"
    description = "CPU, RAM, disk and temperature of two servers side by side."
    icon = "server-cog"
    category = "data"
    Settings = HostsSettings

    def render(self, f: Frame, t: float) -> None:
        for i, (label, _) in enumerate(self.rows()):
            f.text(0, 8 + i * 6, label[0], GREY)
        for right, (title, path) in zip((18, 31), self.hosts(), strict=True):
            d = self.data(path)
            f.text_right(right, 0, title, BLUE if d else AMBER)
            for i, (_, key) in enumerate(self.rows()):
                text, color = self.number(d or {}, key)
                f.text_right(right, 8 + i * 6, text, color if d else AMBER)


@register
class HomelabDisks(AlertApp, HostApp):
    id = "homelab_disks"
    name = "Homelab Disks"
    description = "Health of every disk in %, by server. Takes over the panel when one is failing."
    icon = "hard-drive"
    category = "data"
    Settings = DisksSettings
    seconds = 5  # per page, when they do not fit together

    def hosts(self) -> list[tuple[str, str]]:
        return [(title, path) for title, path in super().hosts() if path]

    def disks(self, path: str) -> list[tuple[str, Disk]]:
        """[(label, disk)], numbered when the server has more than one of the kind; empty when it sent none."""
        found = (self.data(path) or {}).get("disks")
        disks = sorted(found, key=lambda d: d["type"]) if isinstance(found, list) else []
        kinds = [d["type"] for d in disks]
        return [(k if kinds.count(k) == 1 else f"{k}{kinds[:i].count(k) + 1}", disks[i]) for i, k in enumerate(kinds)]

    def missing(self, d: dict[str, Any]) -> str:
        return "" if d.get("disks") else "it sends no disks, see Disk health in the README"

    def alerts(self) -> set[Any] | None:
        """The failing disks. One that got worse is a new alert."""
        if self.silent():
            return None
        found = [(path, label, d) for _, path in self.hosts() for label, d in self.disks(path)]
        return {
            (path, label, d.get("ok"), disk_health(d), d.get("new"), d.get("pending"))
            for path, label, d in found
            if disk_color(d) == RED
        }

    def pages(self) -> list[list[tuple[str, list[tuple[str, Disk]]]]]:
        """[[(server, disks)]]: everything on one page when it fits, else four disks per page."""
        blocks = [(title, self.disks(path)) for title, path in self.hosts()]
        if sum(1 + max(1, len(disks)) for _, disks in blocks) <= 5:
            return [blocks]
        return [[(t, disks[i : i + 4])] for t, disks in blocks for i in range(0, max(1, len(disks)), 4)]

    def render(self, f: Frame, t: float) -> None:
        pages, y = self.pages(), 0
        for title, disks in pages[int(t // self.seconds) % len(pages)]:
            heading(f, y, title, BLUE)
            if not disks:
                self.message(f, "nodata", y=y + 7)
            for i, (label, d) in enumerate(disks):
                self._row(f, y + 7 + i * 6, label, d)
            y += 8 + 6 * max(1, len(disks))

    def _row(self, f: Frame, y: int, label: str, d: Disk) -> None:
        health, color = disk_health(d), disk_color(d)
        text = "--" if health is None else f"{health}%"
        if d.get("ok") is False:
            text = self.tr["gone" if d.get("gone") else "failed"]
        room = 25 - measure(label, "tiny")
        if measure(text, "tiny") > room:
            text = text.rstrip("%")
        fits = measure(text, "tiny") <= room  # else the square makes room for the text
        f.text(0, y, label, GREY)
        f.text_right(26 if fits else 31, y, text, WHITE if color == GREEN else color)
        if fits:
            f.rect(29, y + 1, 3, 3, color)


class BackupsSettings(HomelabSettings):
    title: str = Field("A", max_length=5, title="First server: short name")
    path: str = Field("data/a.json", max_length=80, title="First server: JSON file")
    title2: str = Field("B", max_length=5, title="Second server: short name")
    path2: str = Field("", max_length=80, title="Second server: JSON file", description="Empty = only one server")
    days: int = Field(8, ge=1, le=366, title="Late after (days)", description="8 suits a weekly backup, 2 a daily one")
    takeover: bool = Field(False, title="Take over the panel when a backup is late")
    hold: int = HOLD


@register
class HomelabBackups(AlertApp, HostApp):
    id = "homelab_backups"
    name = "Homelab Backups"
    description = "How long ago each server made its last backup. Red when it is late."
    icon = "archive"
    category = "data"
    Settings = BackupsSettings

    def hosts(self) -> list[tuple[str, str]]:
        return [(title, path) for title, path in super().hosts() if path]

    def missing(self, d: dict[str, Any]) -> str:
        return "" if "backup" in d else "it does not say when the last backup was, see Backups in the README"

    def age(self, path: str) -> float | None:
        """Seconds since the last backup, infinite when there is none; None when the server does not say."""
        d = self.data(path) or {}
        if "backup" not in d:
            return None
        return time.time() - d["backup"] if isinstance(d["backup"], (int, float)) else float("inf")

    def late(self, age: float) -> bool:
        return age > self.settings.days * DAY

    def alerts(self) -> set[Any] | None:
        ages = {path: self.age(path) for _, path in self.hosts()}
        return None if self.silent() else {path for path, age in ages.items() if age is not None and self.late(age)}

    def render(self, f: Frame, t: float) -> None:
        heading(f, 1, self.tr["backups"], BLUE)
        for i, (title, path) in enumerate(self.hosts()):
            y, age = 10 + i * 12, self.age(path)
            f.text(0, y, title, GREY)
            if age is None:
                f.text_right(31, y, "--", AMBER)
                continue
            color = RED if self.late(age) else GREEN
            f.text_right(31, y, self.tr["never"] if age == float("inf") else short_age(age), color)
            f.bar(0, y + 7, 32, 2, min(1.0, age / (self.settings.days * DAY)), color, track=TRACK)


class AnomalySettings(HostsSettings):
    url: str = Field("", max_length=120, title="Uptime Kuma address", description="Empty = do not watch latency")
    slug: str = Field("default", max_length=60, title="Status page slug", description="the part after /status/")
    monitor: str = Field("Internet", max_length=60, title="Monitor name in Uptime Kuma")
    hold: int = HOLD


@register
class HomelabAnomaly(AlertApp, KumaApp, HostApp):
    id = "homelab_anomaly"
    name = "Homelab Anomaly"
    description = "High or unusual load, heat or latency. Skipped in the playlist while all is normal."
    icon = "triangle-alert"
    category = "data"
    uses = ("homelab_kuma", "homelab_hostfile")
    fps = 2.0
    needs_kuma = False
    Settings = AnomalySettings
    seconds = 6  # per item
    _cache: tuple[float, list[dict[str, Any]]] | None = None

    def on_settings(self) -> None:
        self._cache = None
        super().on_settings()

    def found(self) -> list[dict[str, Any]]:
        now = time.time()
        if self._cache is None or not 0 <= now - self._cache[0] < 2:
            self._cache = (now, self._find(now))
        return self._cache[1]

    def _find(self, now: float) -> list[dict[str, Any]]:
        out = []
        p = self.provider("homelab_hostfile")
        for title, path in self.hosts() if p is not None else ():
            past = list(p.history.get(path, ()))
            out += [{**a, "host": title} for a in host_anomalies(past, now, self.settings)]
        m = self.monitor()
        slow = ping_anomaly(m["history"]) if m and m["status"] == UP else None  # an outage belongs to Homelab Status
        return sorted([*out, slow] if slow else out, key=lambda a: not a["red"])

    def relevant(self) -> bool:
        return bool(self.found())

    def alerts(self) -> set[Any] | None:
        return None if self.silent() else {(a["host"], a["key"]) for a in self.found() if a["red"]}

    def render(self, f: Frame, t: float) -> None:
        found, tr = self.found(), self.tr
        if not found:
            self.message(f, "warn", BLUE, y=1)
            self.message(f, "ok", GREEN)
            return
        shown = [a for a in found if a["red"]] or found  # while it holds the panel, only what is critical
        a = shown[int(t // self.seconds) % len(shown)]
        color, v = RED if a["red"] else AMBER, a["value"]
        self.message(f, "warn", color, y=1)
        if a["key"] == "ping":
            name, text, full = tr["net"], f"{v:.0f}MS", max(200.0, v)
        else:
            label = {"disk": tr["disk"], "temp": "TEMP"}.get(a["key"], a["key"].upper())
            name, full = f"{a['host']} {label}", 100.0
            text = f"{v:.0f}" + ("°C" if a["key"] == "temp" else "%")
        heading(f, 9, name, WHITE)
        large(f, 16, text, color)
        f.bar(1, 26, 30, 2, v / full, color, track=TRACK)
        if a["normal"] is not None:  # where it usually is
            f.vline(1 + round(29 * min(1.0, a["normal"] / full)), 29, 2, GREY)
