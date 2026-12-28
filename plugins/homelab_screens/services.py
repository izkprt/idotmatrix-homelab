"""Uptime Kuma: the services and the internet."""

from __future__ import annotations

import time
from typing import Any

from pydantic import Field

from deskdot.engine import register
from deskdot.gfx import Frame, draw_marquee, scale
from deskdot.gfx.font import measure

from .base import HOLD, MAIN_LANGUAGE, NOT_YET, AlertApp, KumaApp, KumaSettings, secret
from .check import report
from .draw import AMBER, BLUE, GREEN, GREY, RED, WHITE, heading, large, short_wait, speed_text
from .rules import DOWN, MAINTENANCE, PENDING, SPEED_STALE, UP


class StatusSettings(KumaSettings):
    lang: str = MAIN_LANGUAGE
    takeover: bool = Field(True, title="Take over the panel on an outage")
    hold: int = HOLD
    cert_days: int = Field(
        7,
        ge=0,
        le=90,
        title="Warn about certificates (days before)",
        description="0 = never. Needs Show Certificate Expiry in the Kuma status page",
    )
    updates: bool = Field(
        True, title="Tell when these screens have a new version", description="Asks GitHub once a day. It never updates"
    )


class InternetSettings(KumaSettings):
    monitor: str = Field("Internet", max_length=60, title="Monitor name in Uptime Kuma")
    speed_url: str = Field(
        "", max_length=120, title="Speedtest Tracker address", description="Optional: adds download and upload"
    )
    speed_key: str = secret(
        "Speedtest Tracker API token", "Needs only Read results. Versions before 1.17 work without it"
    )


@register
class HomelabStatus(AlertApp, KumaApp):
    id = "homelab_status"
    name = "Homelab Status"
    description = "Services up / total from Uptime Kuma. Takes over the panel when one goes down."
    icon = "server"
    category = "data"
    Settings = StatusSettings
    uses = ("homelab_kuma", "homelab_release")

    def on_start(self) -> None:
        super().on_start()
        p = self.provider("homelab_release")
        if p is not None:
            p.want(self.settings.updates)

    def new_version(self) -> str:
        p = self.provider("homelab_release")
        return (p.value or "") if p is not None and self.settings.updates else ""

    def status(self) -> dict[str, Any]:
        new = self.new_version()
        return {**super().status(), **({"new version": f"{new}, see To update in the README"} if new else {})}

    async def action(self, name: str, payload: dict[str, Any]) -> Any:
        """`check` tells what is right and wrong in all the Homelab screens, for the installer."""
        if name != "check":
            return await super().action(name, payload)
        return await report(self.ctx._engine, "pt" if payload.get("lang") == "pt" else "en")

    def down(self) -> list[dict[str, Any]]:
        return [m for m in self.monitors() or [] if m["status"] == DOWN]

    def alerts(self) -> set[Any] | None:
        return None if self.monitors() is None else {m["name"] for m in self.down()}

    def render(self, f: Frame, t: float) -> None:
        ms, bad = self.monitors(), self.down()
        if bad:
            self._alert(f, t, bad)
            return
        heading(f, 1, self.tr["services"], BLUE)
        if not ms:
            self.no_data(f)
            return
        large(f, 9, f"{sum(m['status'] == UP for m in ms)}/{len(ms)}", WHITE)
        self._summary(f, t, ms)
        self.dots(f, ms)

    def _summary(self, f: Frame, t: float, ms: list[dict[str, Any]]) -> None:
        """One line: the first of these that is true."""
        found = {m["status"] for m in ms}
        certs = [m for m in ms if m["cert"] is not None and m["cert"] <= self.settings.cert_days]
        if PENDING in found:
            self.message(f, "warn", AMBER, y=19)
        elif certs and self.settings.cert_days:
            m = sorted(certs, key=lambda m: m["cert"])[int(t // 8) % len(certs)]
            if t % 8 < 3:
                f.text_center(19, f"CERT {m['cert']}D", AMBER)
            else:
                draw_marquee(f, m["name"], t % 8 - 3, 1, 19, 30, AMBER, speed=8.0)
        elif MAINTENANCE in found:
            self.message(f, "maint", BLUE, y=19)
        elif t % 8 >= 4 and (new := self.new_version()):
            f.text_center(19, self.tr["new"] if t % 8 < 6 else f"V{new}", BLUE)
        else:
            self.message(f, "ok", GREEN, y=19)

    def _alert(self, f: Frame, t: float, bad: list[dict[str, Any]]) -> None:
        f.rect(0, 0, 32, 32, RED if int(t * 2) % 2 == 0 else scale(RED, 0.4), fill=False)
        large(f, 5, self.tr["down"] if len(bad) == 1 else f"{len(bad)} {self.tr['many']}", RED, room=28)
        m = bad[int(t // 8) % len(bad)]
        name = m["name"]
        w = measure(name)
        x = (32 - w) // 2 if w <= 28 else 30 - int((t % 8) * 8) % (w + 30)
        f.text(x, 17, name, WHITE, clip=(2, 14, 29, 28))
        if m["since"]:
            f.text_center(24, ("" if m["exact"] else ">") + short_wait(time.time() - m["since"]), GREY)


@register
class HomelabInternet(KumaApp):
    id = "homelab_internet"
    name = "Homelab Internet"
    description = "Latency of one Uptime Kuma monitor, with its recent history and the last speed test."
    icon = "wifi"
    category = "data"
    Settings = InternetSettings
    uses = ("homelab_kuma", "homelab_speed")

    def on_start(self) -> None:
        super().on_start()
        p = self.provider("homelab_speed")
        if p is not None:
            p.configure(self.settings.speed_url, self.settings.speed_key)

    def speed(self) -> dict[str, float] | None:
        p = self.provider("homelab_speed")
        v = p.value if p is not None and self.settings.speed_url else None
        return v if v and time.time() - v["at"] < SPEED_STALE else None

    def problems(self) -> list[str]:
        out, p = super().problems(), self.provider("homelab_speed")
        why = p.why if p is not None else ""
        if not why and not self.speed():
            why = NOT_YET if p is None or p.value is None else "no result in the last 26 hours"
        return [*out, f"Speedtest Tracker: {why}"] if self.settings.speed_url and why else out

    @staticmethod
    def speeds(f: Frame, y: int, speed: dict[str, float]) -> None:
        """Download on the left half, upload on the right, each with its triangle."""
        for x0, key, color, base, tip in ((0, "down", BLUE, 1, 3), (17, "up", AMBER, 2, 1)):
            text = speed_text(speed[key])
            x = x0 + (11 - measure(text, "tiny")) // 2
            f.rect(x, y + base, 3, 2, color)
            f.set(x + 1, y + tip, color)
            f.text(x + 4, y, text, WHITE)

    def render(self, f: Frame, t: float) -> None:
        heading(f, 1, self.tr["net"], BLUE)
        m = self.monitor()
        if self.monitors() is None:
            self.no_data(f)
        elif m is None:
            self.message(f, "missing")
        elif m["status"] == DOWN:
            f.text_center(14, self.tr["down"], RED, font="small")
        else:
            f.text_center(9, "--" if m["ping"] is None else f"{m['ping']:.0f}MS", WHITE, font="small")
            speed = self.speed()
            y, h = (18, 6) if speed else (19, 12)
            f.sparkline(1, y, 30, h, m["history"][-30:], GREEN, fill=scale(GREEN, 0.3))
            if speed:
                self.speeds(f, 26, speed)
