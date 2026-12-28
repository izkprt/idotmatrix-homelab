"""Other programs, each behind its own key."""

from __future__ import annotations

import time
from typing import Any

from pydantic import Field

from deskdot.engine import register
from deskdot.gfx import Frame, draw_marquee
from deskdot.gfx.font import measure

from .base import HomelabSettings, KeyedApp, ListApp, secret
from .draw import AMBER, GREEN, GREY, TRACK, WHITE, large, short_age, short_count, short_speed
from .rules import DAY


class DownloadsSettings(HomelabSettings):
    url: str = Field("", max_length=80, title="qBittorrent address", description="e.g. http://qbit.local:8080")
    key: str = secret("API key", "qBittorrent 5.2 or newer: Options > Web UI > API key")


class WatchingSettings(HomelabSettings):
    url: str = Field("", max_length=80, title="Jellyfin address", description="e.g. http://jellyfin.local:8096")
    key: str = secret("API key", "Jellyfin: Dashboard > API Keys")


@register
class HomelabDownloads(ListApp):
    id = "homelab_downloads"
    name = "Homelab Downloads"
    description = "What qBittorrent is downloading: name, total speed and progress."
    icon = "download"
    category = "data"
    uses = ("homelab_qbittorrent",)
    source = "homelab_qbittorrent"
    title = "downloads"
    Settings = DownloadsSettings

    def item(self, f: Frame, t: float, it: dict[str, Any], items: list[dict[str, Any]]) -> None:
        draw_marquee(f, it["name"], t, 1, 9, 30, WHITE, speed=8.0)
        f.text_center(17, short_speed(sum(i["speed"] for i in items)), GREEN)
        f.text(1, 25, f"{it['progress'] * 100:.0f}%", GREY)
        f.bar(18, 26, 13, 3, it["progress"], GREEN if it["speed"] else AMBER, track=TRACK)


@register
class HomelabWatching(ListApp):
    id = "homelab_watching"
    name = "Homelab Watching"
    description = "Who is watching Jellyfin right now, and what."
    icon = "clapperboard"
    category = "media"
    uses = ("homelab_jellyfin",)
    source = "homelab_jellyfin"
    title = "watching"
    Settings = WatchingSettings

    def item(self, f: Frame, t: float, it: dict[str, Any], items: list[dict[str, Any]]) -> None:
        color = AMBER if it["paused"] else GREEN
        draw_marquee(f, it["name"], t, 1, 9, 30, WHITE, speed=8.0)
        draw_marquee(f, it["user"], t, 1, 17, 30, color, speed=8.0)
        f.bar(1, 26, 30, 3, it["progress"], color, track=TRACK)


class LibrarySettings(WatchingSettings):
    days: int = Field(7, ge=1, le=60, title="Show what arrived in the last days")


@register
class HomelabLibrary(ListApp):
    id = "homelab_library"
    name = "Homelab New Media"
    description = "Films and episodes that just arrived in Jellyfin."
    icon = "sparkles"
    category = "media"
    uses = ("homelab_library",)
    source = "homelab_library"
    title = "library"
    empty = "nothing"
    Settings = LibrarySettings
    most = 5  # titles

    def items(self) -> list[dict[str, Any]]:
        """One per title, newest first. A series counts its new episodes."""
        found: dict[tuple[str, bool], dict[str, Any]] = {}
        for x in super().items():
            if time.time() - x["at"] <= self.settings.days * DAY:
                found.setdefault((x["name"], x["episode"]), {**x, "count": 0})["count"] += 1
        return list(found.values())[: self.most]

    def item(self, f: Frame, t: float, it: dict[str, Any], items: list[dict[str, Any]]) -> None:
        draw_marquee(f, it["name"], t, 1, 9, 30, WHITE, speed=8.0)
        what = self.tr["episodes"].format(it["count"]) if it["episode"] else self.tr["movie"]
        f.text_center(17, what, GREEN)
        f.text_center(25, self.tr["ago"].format(short_age(time.time() - it["at"])), GREY)


class AdguardSettings(HomelabSettings):
    url: str = Field("", max_length=80, title="AdGuard Home address", description="e.g. http://adguard.local")
    user: str = Field("", max_length=60, title="User")
    password: str = secret("Password", "AdGuard Home has no API keys")

    @property
    def key(self) -> str:
        return f"{self.user}:{self.password}"


@register
class HomelabAdguard(KeyedApp):
    id = "homelab_adguard"
    name = "Homelab AdGuard"
    description = "How much AdGuard Home blocked in the last 24 hours."
    icon = "shield-check"
    category = "data"
    uses = ("homelab_adguard",)
    source = "homelab_adguard"
    title = "adguard"
    messages = {"unset": "setup", "auth": "badlogin"}
    reasons = {"unset": "set the address, the user and the password", "auth": "the user or the password was refused"}
    background = True
    Settings = AdguardSettings

    def show(self, f: Frame, t: float, items: list[dict[str, Any]]) -> None:
        [n] = items
        part = n["blocked"] / n["total"] if n["total"] else 0.0
        large(f, 9, f"{part * 100:.0f}%", GREEN)
        exact, short = (f"{short_count(n['blocked'], e)}/{short_count(n['total'], e)}" for e in (True, False))
        f.text_center(19, exact if measure(exact, "tiny") <= 32 else short, WHITE)
        f.bar(1, 27, 30, 3, part, GREEN, track=TRACK)
