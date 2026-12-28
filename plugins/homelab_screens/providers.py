"""Where the numbers come from. DeskDot polls a provider only while a screen that uses it needs it."""

from __future__ import annotations

import asyncio
import json
import re
import time
from base64 import b64encode
from collections import deque
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote
from weakref import WeakKeyDictionary

import httpx

from deskdot.providers.base import Provider

from . import __version__
from .rules import BASELINE, DAY, DOWN, HOUR, PENDING, STALE_AFTER, SUSTAIN, is_number, real_disks
from .texts import plain

# it answers with the address of the newest one; the API of GitHub has a limit that the whole home shares
RELEASE = "https://github.com/izkprt/idotmatrix-homelab/releases/latest"


def explain(error: BaseException) -> str:
    """Why a request failed, in plain words and without the address, which may carry a password."""
    if isinstance(error, httpx.HTTPStatusError):
        code = error.response.status_code
        known = {401: "access refused", 403: "access refused", 404: "not found", 410: "it now needs an API token"}
        return f"{known[code]} (error {code})" if code in known else f"it answered with error {code}"
    if isinstance(error, httpx.TimeoutException):
        return "it did not answer in time"
    if isinstance(error, (httpx.InvalidURL, httpx.UnsupportedProtocol)):
        return "the address is not valid, it must start with http:// or https://"
    if isinstance(error, httpx.TransportError):
        return "could not connect"
    return "the answer is not what was expected, check the address"


def timestamp(text: Any) -> float | None:
    """A date in a JSON answer; without a time zone it is UTC."""
    try:
        at = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return (at if at.tzinfo else at.replace(tzinfo=UTC)).timestamp()


def down_since(beats: list[dict[str, Any]]) -> tuple[float | None, bool]:
    """When the outage started, and whether that is exact: Kuma only sends the last 50 or 100 checks."""
    start = len(beats)
    while start and beats[start - 1]["status"] == DOWN:
        start -= 1
    return (timestamp(beats[start].get("time")) if start < len(beats) else None), start > 0


def parse_kuma(page: dict[str, Any], beats: dict[str, Any]) -> list[dict[str, Any]]:
    """Status page + heartbeat JSON -> [{id, name, status, ping, history, since, exact, cert}] in page order."""
    lists = beats.get("heartbeatList") or {}
    out: list[dict[str, Any]] = []
    seen: set[Any] = set()
    for group in page.get("publicGroupList") or []:
        for m in group.get("monitorList") or []:
            if m["id"] in seen:
                continue
            seen.add(m["id"])
            hb = lists.get(str(m["id"])) or []
            since, exact = down_since(hb)
            last = hb[-1] if hb else {"status": PENDING}
            cert = m.get("certExpiryDaysRemaining")  # only when the status page shows it; "" when there is none
            out.append(
                {
                    "id": m["id"],
                    "name": plain(m["name"]),
                    "status": last["status"] if isinstance(last["status"], int) else PENDING,
                    "ping": last.get("ping") if is_number(last.get("ping")) else None,
                    "history": [b["ping"] for b in hb[-60:] if is_number(b.get("ping"))],
                    "since": since,
                    "exact": exact,
                    "cert": cert if isinstance(cert, int) else None,  # days left
                }
            )
    return out


class SharedProvider(Provider[dict[Any, Any]]):
    """Reads everything the screens asked for: value[asked]. `errors` says why one could not be read."""

    def __init__(self, hub: Any) -> None:
        super().__init__(hub)
        self.asked: WeakKeyDictionary[Any, set[Any]] = WeakKeyDictionary()  # by each screen
        self.errors: dict[Any, str] = {}

    @property
    def wanted(self) -> set[Any]:
        return set().union(*self.asked.values())

    def want(self, screen: Any, what: Iterable[Any]) -> None:
        """What this screen needs from now on, in place of what it asked for before."""
        what = set(what)
        new = what - self.wanted
        self.asked[screen] = what
        if new:
            self.refresh()

    def acquire(self) -> None:
        super().acquire()
        # DeskDot drops a refresh that came while no screen was using this, such as a new address for a hidden one
        if self.wanted - set(self.value or {}) - set(self.errors):
            self.refresh()


class KumaProvider(SharedProvider):
    """Polls every status page the screens asked for. value[url, slug] = monitors."""

    name = "homelab_kuma"
    interval = 20.0
    retry = 10.0

    def __init__(self, hub: Any) -> None:
        super().__init__(hub)
        self.fresh: dict[tuple[str, str], float] = {}

    def monitors(self, url: str, slug: str) -> list[dict[str, Any]] | None:
        """None when there is no data, or it is too old to trust."""
        if time.time() - self.fresh.get((url, slug), 0.0) > STALE_AFTER:
            return None
        return (self.value or {}).get((url, slug))

    async def _one(self, url: str, slug: str) -> list[dict[str, Any]]:
        async def get(path: str) -> dict[str, Any]:
            r = await self.hub.http.get(f"{url.rstrip('/')}/api/status-page/{path}")
            r.raise_for_status()
            return r.json()

        page = quote(slug, safe="")
        found = parse_kuma(*await asyncio.gather(get(page), get(f"heartbeat/{page}")))
        before = {m["id"]: m for m in (self.value or {}).get((url, slug), [])}
        for m in found:  # an outage longer than Kuma's list: keep the start seen before
            old = before.get(m["id"])
            if m["since"] and not m["exact"] and old and old["since"]:
                m["since"], m["exact"] = old["since"], old["exact"]
        return found

    async def fetch(self) -> dict[tuple[str, str], list[dict[str, Any]]]:
        value = dict(self.value or {})
        done: dict[tuple[str, str], Any] = {}
        while pages := list(self.wanted - set(done)):  # again for a page asked for in the meantime
            results = await asyncio.gather(*(self._one(*page) for page in pages), return_exceptions=True)
            done.update(zip(pages, results, strict=True))
        for page, res in done.items():
            if isinstance(res, BaseException):
                self.errors[page] = explain(res)
            else:
                value[page], self.fresh[page] = res, time.time()
                self.errors.pop(page, None)
        if len(self.wanted) == 1 and isinstance(res := done[next(iter(self.wanted))], BaseException):
            raise res
        return value


class HostProvider(SharedProvider):
    """Reads small JSON files. value[path] = {cpu, ram, disk, temp, _at}."""

    name = "homelab_hostfile"
    interval = 5.0
    retry = 10.0

    def __init__(self, hub: Any) -> None:
        super().__init__(hub)
        self.history: dict[str, deque[dict[str, Any]]] = {}

    @staticmethod
    def _read(path: str) -> dict[str, Any] | str:
        """The numbers, or why there are none."""
        p = Path(path)
        try:
            d = json.loads(p.read_text())
            if not isinstance(d, dict):
                return "the file has no numbers"
            return {**d, "disks": real_disks(d.get("disks")), "_at": p.stat().st_mtime}
        except FileNotFoundError:
            return f"{p.absolute()} does not exist"
        except OSError:
            return "DeskDot is not allowed to read the file"
        except ValueError:
            return "the file is not JSON"

    async def fetch(self) -> dict[str, dict[str, Any]]:
        out = {}
        for path in self.wanted:
            d = await asyncio.to_thread(self._read, path)
            if isinstance(d, str):
                self.errors[path] = d
            else:
                out[path] = d
                past = self.history.setdefault(path, deque())
                if not past or past[-1]["_at"] != d["_at"]:
                    past.append({k: d.get(k) for k in ("_at", "cpu", "ram", "disk", "temp")})
                while past[0]["_at"] < d["_at"] - BASELINE - 2 * SUSTAIN or len(past) > 1000:
                    past.popleft()
        return out


class AddressProvider(Provider[dict[str, Any]]):
    """Reads the one address its screen was given. A new address or key drops the old data."""

    def __init__(self, hub: Any) -> None:
        super().__init__(hub)
        self.target = ("", "")
        self.why = ""  # the last fetch failed

    def configure(self, url: str, key: str = "") -> None:
        target = (url.strip().rstrip("/"), key.strip())
        if target != self.target:
            self.target, self.value, self.updated, self.why = target, None, 0.0, ""
            self.refresh()

    async def read(self) -> dict[str, Any]:
        raise NotImplementedError

    async def fetch(self) -> dict[str, Any]:
        while True:
            target = self.target
            try:
                value, error = await self.read(), None
            except Exception as e:
                value, error = {}, e
            if target != self.target:  # the settings changed in the meantime: that answer is not for this screen
                continue
            self.why = explain(error) if error else ""
            if error:
                raise error
            return value

    async def get(self, path: str, headers: dict[str, str]) -> Any:
        return await self.hub.http.get(self.target[0] + path, headers=headers)


class KeyedProvider(AddressProvider):
    """One JSON endpoint behind an API key. The key only travels in a header, never in the URL or the log."""

    path: str
    scheme: str
    retry = 30.0

    def parse(self, data: Any) -> list[dict[str, Any]]:
        raise NotImplementedError

    def authorization(self, key: str) -> str:
        return self.scheme.format(key)

    async def read(self) -> dict[str, Any]:
        if not all(self.target):
            return {"state": "unset", "items": []}
        r = await self.get(self.path, {"Authorization": self.authorization(self.target[1])})
        if r.status_code in (401, 403):
            return {"state": "auth", "items": []}
        r.raise_for_status()
        return {"state": "ok", "items": self.parse(r.json())}


class QbittorrentProvider(KeyedProvider):
    name = "homelab_qbittorrent"
    interval = 5.0
    path = "/api/v2/torrents/info?filter=downloading"
    scheme = "Bearer {}"
    STATES = ("downloading", "forcedDL", "stalledDL", "metaDL", "forcedMetaDL")

    def parse(self, data: Any) -> list[dict[str, Any]]:
        out = [
            {
                "name": plain(t.get("name") or "?").replace(".", " ").replace("_", " ")[:60],
                "progress": float(t.get("progress") or 0),
                "speed": int(t.get("dlspeed") or 0),
            }
            for t in data
            if t.get("state") in self.STATES
        ]
        return sorted(out, key=lambda d: -d["speed"])


class JellyfinProvider(KeyedProvider):
    name = "homelab_jellyfin"
    interval = 15.0
    path = "/Sessions?activeWithinSeconds=960"
    scheme = 'MediaBrowser Token="{}"'

    def parse(self, data: Any) -> list[dict[str, Any]]:
        out = []
        for x in data:
            item, play = x.get("NowPlayingItem"), x.get("PlayState") or {}
            if not item:
                continue
            total, pos = item.get("RunTimeTicks"), play.get("PositionTicks")
            out.append(
                {
                    "name": plain(item.get("SeriesName") or item.get("Name") or "?")[:60],
                    "user": plain(x.get("UserName") or "?")[:12],
                    "paused": bool(play.get("IsPaused")),
                    "progress": pos / total if pos and total else 0.0,
                }
            )
        return out


class LibraryProvider(KeyedProvider):
    """The newest films and episodes in Jellyfin."""

    name = "homelab_library"
    interval = 600.0
    path = (
        "/Items?recursive=true&includeItemTypes=Movie,Episode&isMissing=false&sortBy=DateCreated&sortOrder=Descending"
        "&fields=DateCreated&enableImages=false&enableUserData=false&limit=200"
    )
    scheme = JellyfinProvider.scheme

    def parse(self, data: Any) -> list[dict[str, Any]]:
        return [
            {
                "name": plain(x.get("SeriesName") or x.get("Name") or "?")[:60],
                "episode": x.get("Type") == "Episode",
                "at": datetime.fromisoformat(x["DateCreated"]).timestamp(),
            }
            for x in data.get("Items") or []
            if x.get("DateCreated")
        ]


class AdguardProvider(KeyedProvider):
    """AdGuard Home's numbers of the last 24 hours. It has no API keys: the key here is `user:password`."""

    name = "homelab_adguard"
    interval = 60.0
    path = "/control/stats?recent=86400000"

    def authorization(self, key: str) -> str:
        return f"Basic {b64encode(key.encode()).decode()}"

    def next_interval(self) -> float:
        """AdGuard locks out who insists on a wrong password."""
        return 3600.0 if self.value and self.value["state"] == "auth" else self.interval

    def parse(self, data: Any) -> list[dict[str, Any]]:
        return [{"total": int(data["num_dns_queries"]), "blocked": int(data["num_blocked_filtering"])}]


def parse_speed(data: Any) -> dict[str, float] | None:
    """Speedtest Tracker's latest result -> {down, up, at} in Mbit/s; None when that test failed or is still running."""
    d = data.get("data") or {}
    if d.get("failed") or not d.get("download") or not d.get("upload"):
        return None
    if "download_bits" in d:  # /api/v1, where `download` is in bytes and `created_at` has no time zone
        down, up = d["download_bits"] / 1e6, d["upload_bits"] / 1e6
        at = timestamp((d.get("data") or {}).get("timestamp")) or timestamp(d["created_at"])
    else:
        down, up, at = float(d["download"]), float(d["upload"]), timestamp(d["created_at"])
    return {"down": down, "up": up, "at": at or 0.0}


class SpeedProvider(AddressProvider):
    """The last Speedtest Tracker result. Without a token, from the old endpoint, which v1.17 started to retire."""

    name = "homelab_speed"
    interval = 300.0
    retry = 60.0

    async def read(self) -> dict[str, Any]:
        url, token = self.target
        if not url:
            return {}
        if token:
            headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
            r = await self.get("/api/v1/results/latest", headers)
        else:
            r = await self.get("/api/speedtest/latest", {"Accept": "application/json"})
        r.raise_for_status()
        return parse_speed(r.json()) or self.value or {}  # a failed test keeps the last good one, until it is too old


def newer(tag: str) -> str:
    """The version in this tag of a release, or "" when it is not newer than these screens."""
    found = re.fullmatch(r"v?(\d{1,3})\.(\d{1,3})\.(\d{1,3})", tag)
    version = tuple(map(int, found.groups())) if found else ()
    return ".".join(map(str, version)) if version > tuple(map(int, __version__.split("."))) else ""


class ReleaseProvider(Provider[str | None]):
    """The newest version of these screens, "" for this one. It asks GitHub once a day, if the screen wants to know."""

    name = "homelab_release"
    interval = HOUR  # how often it looks at the clock

    def __init__(self, hub: Any) -> None:
        super().__init__(hub)
        self.wanted = False
        self.next = 0.0

    def want(self, wanted: bool) -> None:
        if wanted and not self.wanted:
            self.refresh()
        self.wanted = wanted

    async def fetch(self) -> str | None:
        known = self.value  # None until GitHub answers
        if not self.wanted or time.time() < self.next:
            return known
        self.next = time.time() + HOUR
        try:
            r = await self.hub.http.get(RELEASE, follow_redirects=False)
        except httpx.HTTPError:
            return known  # nobody needs to hear about this one: it tries again in an hour
        _, found, tag = r.headers.get("location", "").partition("/releases/tag/")
        if not found:
            return known
        known = newer(tag)
        self.next = time.time() + DAY
        return known


ALL = (
    KumaProvider,
    HostProvider,
    QbittorrentProvider,
    JellyfinProvider,
    LibraryProvider,
    AdguardProvider,
    SpeedProvider,
    ReleaseProvider,
)
