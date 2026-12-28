"""Clock and weather."""

from __future__ import annotations

import time
from typing import Any

from deskdot.apps.weather import Weather, WeatherSettings, temp_color
from deskdot.engine import register
from deskdot.gfx import Frame

from .base import LANGUAGE, KumaApp, KumaSettings, language
from .draw import AMBER, GREY, WHITE
from .texts import CONDITIONS_PT, DAYS


@register
class HomelabClock(KumaApp):
    id = "homelab_clock"
    name = "Homelab Clock"
    description = "Date, time, temperature outside and one dot per Uptime Kuma service."
    icon = "clock"
    category = "time"
    uses = ("homelab_kuma", "weather")
    fps = 2.0
    needs_kuma = False
    Settings = KumaSettings

    def render(self, f: Frame, t: float) -> None:
        now = time.localtime()
        f.text_center(1, f"{DAYS[self.lang][now.tm_wday]} {now.tm_mday}", GREY)
        f.text_center(9, f"{now.tm_hour:02d}:{now.tm_min:02d}", WHITE, font="small")
        w = self.provider("weather")
        if w is not None and w.value and w.age < 3 * 3600:
            temp, unit = w.value["temp"], w.value["unit"]
            f.text_center(19, f"{temp}°{unit}", temp_color(temp, unit))
        ms = self.monitors()
        if ms:
            self.dots(f, ms)
        elif self.settings.url:
            f.hline(8, 28, 16, AMBER)  # no news from Uptime Kuma


class TranslatedWeatherSettings(WeatherSettings):
    lang: str = LANGUAGE


@register
class HomelabWeather(Weather):
    id = "homelab_weather"
    name = "Homelab Weather"
    description = "DeskDot's animated weather, with the condition in your language."
    Settings = TranslatedWeatherSettings

    def _data(self) -> tuple[Any, dict[str, Any] | None]:
        p, d = super()._data()
        if d and language(self) == "pt":
            d = {**d, "label": CONDITIONS_PT.get(d["label"], d["label"])}
        return p, d

    def clip_key(self) -> str:
        return f"{super().clip_key()}|{language(self)}"  # draw it again in the new language
