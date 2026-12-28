"""What `install.sh check` says about the screens. It reads everything once, and the panel does not notice.

Its lines can go to a bug report: they have no address, key or password.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from deskdot import __version__ as deskdot_version
from deskdot.engine import REGISTRY

from . import __version__
from .base import HomelabApp, HostApp
from .draw import in_words
from .providers import AddressProvider
from .rules import STALE_AFTER
from .texts import in_portuguese

NUMBERS = Path("/var/lib/homelab-screens/numbers")  # where the installer puts the file of each server

TEXT = {
    "en": {
        "version": "Screens v{}{}, DeskDot {}, {}",
        "newest": " (the newest)", "unknown": " (GitHub did not say if there is a newer one)",
        "new": " (v{} is out: to update, run the installer again)",
        "connected": "panel connected", "sim": "simulated panel", "lost": "the panel is not connected",
        "kuma": "Uptime Kuma: ok, {} monitors",
        "sends": "Server {}: ok, {} ago", "silent": "Server {}: it stopped sending {} ago", "server": "Server {}: {}",
        "unused": "Server {}: ok, {} ago, but no screen shows it",
        "none": "it has no server yet, see Your servers in the README",
        "fine": "No problem in: {}", "off": "The playlist is off, so only one screen shows",
        "out": "Not in the playlist: {}",
    },
    "pt": {
        "version": "Telas v{}{}, DeskDot {}, {}",
        "newest": " (a mais nova)", "unknown": " (o GitHub não disse se há uma mais nova)",
        "new": " (saiu a v{}: para atualizar, rode o instalador de novo)",
        "connected": "painel conectado", "sim": "painel simulado", "lost": "o painel não está conectado",
        "kuma": "Uptime Kuma: ok, {} monitores",
        "sends": "Servidor {}: ok, há {}", "silent": "Servidor {}: parou de enviar há {}", "server": "Servidor {}: {}",
        "unused": "Servidor {}: ok, há {}, mas nenhuma tela mostra",
        "none": "ainda não tem servidor, veja Seus servidores no README",
        "fine": "Sem problemas: {}", "off": "A playlist está desligada, então só uma tela aparece",
        "out": "Fora da playlist: {}",
    },
}  # fmt: skip


def in_use(engine: Any, shared: dict[str, Any]) -> tuple[list[HomelabApp], list[HomelabApp]]:
    """The screens of the playlist, and the other ones that were already set up."""
    ours = [name for name, cls in REGISTRY.items() if name.startswith("homelab_") and issubclass(cls, HomelabApp)]

    def screen(name: str, own: Any = None) -> Any:
        return REGISTRY[name](apart(engine, shared), engine._make_settings(name, own))

    items = [item for item in engine.playlist.items if item.enabled and item.app in ours]
    listed = {(item.app, json.dumps(item.settings, sort_keys=True)): screen(item.app, item.settings) for item in items}
    others = [screen(name) for name in ours if name not in {item.app for item in items}]
    ready = [app for app in others if (chosen(app) if isinstance(app, HostApp) else getattr(app.settings, "url", ""))]
    return list(listed.values()), ready


def apart(engine: Any, shared: dict[str, Any]) -> Any:
    """What a checked screen lives in. It reads with providers of its own; the ones of the panel are left alone."""
    own: dict[str, Any] = {}

    def provider(name: str) -> Any:
        live = engine.hub.get(name)
        keep = own if isinstance(live, AddressProvider) else shared  # those read a single address
        if name not in keep:
            keep[name] = p = type(live)(engine.hub)
            if live.next_interval() > live.interval:  # it waits on purpose: AdGuard locks out who insists
                p.target, p.value, p.updated = live.target, live.value, live.updated
        return keep[name]

    return SimpleNamespace(_engine=engine, provider=provider, own=own)


async def read(p: Any) -> None:
    if p.age < p.next_interval():
        return
    with suppress(Exception):  # the provider keeps the reason
        p.value = await p.fetch()
        p.updated = time.time()


def ago(at: float) -> str:
    seconds = max(0.0, time.time() - at)
    return in_words(seconds) if seconds >= 60 else f"{seconds:.0f} s"


def servers(apps: list[HomelabApp], p: Any, say: Callable[..., None], tr: dict[str, str]) -> None:
    """One line for each server, whatever the number of screens that show it."""
    names: dict[str, str] = {}
    for app in apps:
        if isinstance(app, HostApp):
            for title, path in chosen(app):
                names[path] = max(names.get(path, ""), title, key=len)
    ours = {str(path): path.stem.upper() for path in sorted(NUMBERS.glob("*.json"))}
    for path in {**names, **ours}:
        name = max(names.get(path, ""), ours.get(path, ""), key=len) or Path(path).stem.upper()
        data = (p.value or {}).get(path)
        if data is None:
            say(tr["server"], name, p.errors.get(path, ""), wrong=True)
        elif time.time() - data["_at"] > STALE_AFTER:
            say(tr["silent"], name, ago(data["_at"]), wrong=True)
        else:
            say(tr["sends" if path in names else "unused"], name, ago(data["_at"]))


def chosen(app: HostApp) -> list[tuple[str, str]]:
    """The servers of this screen, without the examples that it comes with."""
    examples = {field.default for name, field in type(app.settings).model_fields.items() if name.startswith("path")}
    return [(name, path) for name, path in app.hosts() if path and (path not in examples or Path(path).exists())]


def lacks(app: HomelabApp) -> str:
    """What no server sends to this screen. Only some of them is fine: a virtual machine has no disks of its own."""
    data = [d for _, path in chosen(app) if (d := app.data(path))] if isinstance(app, HostApp) else []
    return app.missing(data[0]) if data and all(map(app.missing, data)) else ""


def problems(app: HomelabApp, tr: dict[str, str]) -> list[str]:
    """What is wrong in this screen, besides servers that do not send: those have their own line."""
    if not isinstance(app, HostApp):
        return app.problems()
    why, of_servers = lacks(app) if chosen(app) else tr["none"], HostApp.problems(app)
    others = [x for x in app.problems() if x not in of_servers]  # such as the ones of Uptime Kuma, in Anomaly
    return [*others, *([why] if why else [])]


async def report(engine: Any, lang: str) -> dict[str, Any]:
    """{"lines": what to show, "wrong": how many of them are problems}."""
    tr, lines = TEXT[lang], []

    def say(text: str, *words: Any, wrong: bool = False) -> None:
        line = text.format(*words)
        lines.append(("! " if wrong else "  ") + (in_portuguese(line) if lang == "pt" else line))

    shared: dict[str, Any] = {}
    listed, others = in_use(engine, shared)
    apps = [*listed, *others]
    hosts, release = map(apart(engine, shared).provider, ("homelab_hostfile", "homelab_release"))
    release.want(engine._make_settings("homelab_status", None).updates)
    for path in NUMBERS.glob("*.json"):
        hosts.want(str(path))
    for app in apps:
        app.on_start()
    await asyncio.gather(*map(read, [*shared.values(), *(p for app in apps for p in app.ctx.own.values())]))

    new = release.value
    unknown = tr["unknown"] if release.wanted else ""
    newest = unknown if new is None else tr["new"].format(new) if new else tr["newest"]
    panel = engine.device.info
    state = "sim" if panel.kind == "sim" else "connected" if panel.status == "connected" else "lost"
    say(tr["version"], __version__, newest, deskdot_version, tr[state], wrong=state == "lost")
    for monitors in (shared["homelab_kuma"].value or {}).values() if "homelab_kuma" in shared else ():
        if monitors:
            say(tr["kuma"], len(monitors))
    servers(apps, hosts, say, tr)

    others = [app for app in others if not lacks(app)]
    apps = [*listed, *others]
    found: dict[str, list[str]] = {}
    fine = []
    for app in apps:
        name, why = app.name.removeprefix("Homelab "), problems(app, tr)
        for problem in why:
            found.setdefault(problem, []).append(name)
        if not why:
            fine.append(name)
    for problem, names in found.items():
        say("{} - {}", ", ".join(dict.fromkeys(names)), problem, wrong=True)
    if fine:
        say(tr["fine"], ", ".join(dict.fromkeys(fine)))
    if others:
        say(tr["out"], ", ".join(app.name.removeprefix("Homelab ") for app in others))
    if engine.mode != "playlist" or not engine.playlist.enabled:
        say(tr["off"])
    return {"lines": lines, "wrong": sum(line.startswith("!") for line in lines)}
