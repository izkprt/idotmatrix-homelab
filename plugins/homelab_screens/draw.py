"""Colours and text helpers."""

from __future__ import annotations

from deskdot.gfx import Frame
from deskdot.gfx.font import measure

RGB = tuple[int, int, int]

GREEN, RED, AMBER, BLUE = (0, 220, 90), (255, 30, 30), (255, 150, 0), (40, 150, 255)
WHITE, GREY, TRACK = (255, 255, 255), (130, 130, 150), (50, 50, 66)


def heading_width(text: str) -> int:
    return measure(text, "tiny") - 2 * text.count("I")


def shorter(name: str) -> str:
    """One letter less. A number at the end stays: PVE1 becomes PV1."""
    return name[:-2] + name[-1] if name[-1].isdigit() else name[:-1]


def shorten(name: str, room: int) -> str:
    """As much of it as fits in these columns: N, M and W are wider than the others."""
    while len(name) > 1 and measure(name, "tiny") > room:
        name = shorter(name)
    return name


def with_label(name: str, label: str) -> str:
    """Both in a heading, such as NAS DISK. The name loses letters if they do not fit."""
    while len(name) > 1 and heading_width(name + label) - 2 * label.count(" ") > 32:
        name = shorter(name)
    return name + label


def heading(f: Frame, y: int, text: str, color: RGB) -> None:
    """Centred tiny text; when it would touch the edges, every I becomes a single column, and then a space narrows."""
    if measure(text, "tiny") <= 31:
        f.text_center(y, text, color)
        return
    text = text if " " in text else with_label(text, "")
    spaces = text.count(" ")
    thin = min(2, max(0, heading_width(text) - 32)) if spaces else 0
    x = (32 - heading_width(text) + thin * spaces) // 2
    for c in text:
        if c == "I":
            f.vline(x, y, 5, color)
            x += 2
        else:
            f.text(x, y, c, color)
            x += measure(c, "tiny") + 1 - (thin if c == " " else 0)


def large(f: Frame, y: int, text: str, color: RGB, room: int = 32) -> None:
    """Centred text in the larger font, or tiny when it does not fit."""
    f.text_center(y, text, color, font="small" if measure(text, "small") <= room else "tiny")


def speed_text(mbps: float) -> str:
    """At most 11 pixels wide: 628, then 1.2 (Gbit/s), then 10G."""
    if mbps < 999.5:
        return f"{mbps:.0f}"
    return f"{mbps / 1000:.1f}" if mbps < 9950 else f"{mbps / 1000:.0f}G"


def short_count(n: int, exact: bool = True) -> str:
    """980, 8.1K, 45K, 1.2M; without the decimals when not exact."""
    if n < 1000:
        return str(n)
    v, unit = (n / 1000, "K") if n < 999_500 else (n / 1_000_000, "M")
    return f"{v:.1f}{unit}" if exact and v < 9.95 else f"{v:.0f}{unit}"


def short_age(seconds: float) -> str:
    """5H, 47H, then 2D: hours and days start with the same letter in every language here."""
    hours = max(0, int(seconds // 3600))
    return f"{hours}H" if hours < 48 else f"{min(hours // 24, 999)}D"


def short_wait(seconds: float) -> str:
    """12 MIN, then like short_age."""
    return f"{max(0, int(seconds // 60))} MIN" if seconds < 3600 else short_age(seconds)


def in_words(seconds: float) -> str:
    """8 min, 3 h, 2 days: for the studio, not for the panel."""
    minutes = max(0, int(seconds // 60))
    return (
        f"{minutes} min" if minutes < 60 else f"{minutes // 60} h" if minutes < 48 * 60 else f"{minutes // 1440} days"
    )


def short_speed(bps: float) -> str:
    for unit, k in (("G", 1e9), ("M", 1e6), ("K", 1e3)):
        if bps >= k:
            v = bps / k
            return f"{v:.0f}{unit}B/S" if v >= 10 else f"{v:.1f}{unit}B/S"
    return "0KB/S"
