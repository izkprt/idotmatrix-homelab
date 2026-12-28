"""Every screen in every state, with made-up servers behind it.

    python tests/scenes.py    redraws tests/screens.png and the pictures in docs/

test_screens.py compares the plugin with tests/screens.png. Changed a screen on purpose? Redraw, look at the picture
and commit it with the change.
"""

import asyncio
import time
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import numpy as np
from PIL import Image

from deskdot.engine.app import REGISTRY
from deskdot.gfx import Frame
from plugin import ROOT, VERSION, providers

NOW = 1_800_000_000.0
DAY = 24 * 3600
TODAY = time.struct_time((2026, 2, 22, 6, 3, 0, 6, 53, 0))  # a Sunday, 06:03
UP, DOWN, PENDING, MAINTENANCE = 1, 0, 2, 3
SUNNY = {"temp": 21, "unit": "C", "hi": 33, "lo": 20, "condition": "clear", "is_day": True, "label": "CLEAR"}


# ------------------------------------------------------------------ made-up servers
def kuma(*monitors):
    """Answers of an Uptime Kuma status page. Each monitor is (name, status) or (name, status, pings)."""
    listed, beats = [], {}
    for i, (name, status, *pings) in enumerate(monitors):
        listed.append({"id": i, "name": name})
        beats[str(i)] = [{"status": status, "ping": p} for p in (pings[0] if pings else [None])]
    page = "http://kuma/api/status-page"
    return {
        f"{page}/default": {"publicGroupList": [{"monitorList": listed}]},
        f"{page}/heartbeat/default": {"heartbeatList": beats},
    }


def down_for(*minutes, name="Photos", up_before=True):
    """Kuma with services that went down so many minutes ago, checked every minute."""
    web = kuma(*((f"{name} {i}" if i else name, DOWN) for i in range(len(minutes))))
    for i, n in enumerate(minutes):
        web["http://kuma/api/status-page/heartbeat/default"]["heartbeatList"][str(i)] = [
            {
                "status": DOWN if ago <= n else UP,
                "ping": None,
                "time": time.strftime("%Y-%m-%d %H:%M:%S.123", time.gmtime(NOW - ago * 60)),
            }
            for ago in reversed(range(n + 1 + up_before))
        ][-100:]
    return web


def certificates(*days, **more):
    """Kuma with services whose certificates end in so many days. It says "" for the ones without a certificate."""
    web = kuma(*((f"Photos {i}", more.get("status", UP)) for i in range(len(days))))
    for m, left in zip(
        web["http://kuma/api/status-page/default"]["publicGroupList"][0]["monitorList"], days, strict=True
    ):
        m.update(certExpiryDaysRemaining=left, validCert=left != "")
    return web


def speedtest(down, up, hours_old=1.0):
    at = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(NOW - hours_old * 3600))
    return {"http://speed/api/speedtest/latest": {"data": {"download": down, "upload": up, "created_at": at}}}


def speedtest_v1(down, up, at="2027-01-15 07:00:00", **data):
    """The same from its newer API, which needs a token."""
    bits = {"download_bits": down * 1e6, "upload_bits": up * 1e6} if down else {}
    result = {
        "download": down * 125_000 or None,
        "upload": up * 125_000 or None,
        **bits,
        "created_at": at,
        "data": data,
    }
    return {"http://speed/api/v1/results/latest": {"data": result, "message": "ok"}}


def qbittorrent(*torrents):
    found = [{"name": n, "progress": p, "dlspeed": s, "state": state} for n, p, s, state in torrents]
    return {"http://qbit/api/v2/torrents/info?filter=downloading": found}


def jellyfin(*sessions):
    found = [
        {
            "UserName": user,
            "NowPlayingItem": {"SeriesName": name, "RunTimeTicks": 100},
            "PlayState": {"PositionTicks": position, "IsPaused": paused},
        }
        for user, name, position, paused in sessions
    ]
    return {"http://jelly/Sessions?activeWithinSeconds=960": [{"UserName": "idle"}, *found]}


def library(*added):
    """What arrived in Jellyfin: (series or None, name, days ago)."""
    found = [
        {
            "Name": name,
            "Type": "Episode" if series else "Movie",
            "DateCreated": time.strftime("%Y-%m-%dT%H:%M:%S.0000000Z", time.gmtime(NOW - days * DAY)),
            **({"SeriesName": series} if series else {}),
        }
        for series, name, days in added
    ]
    return {f"http://jelly{providers.LibraryProvider.path}": {"Items": found}}


def adguard(blocked, total):
    answer = {"num_dns_queries": total, "num_blocked_filtering": blocked}
    return {"http://adguard/control/stats?recent=86400000": answer}


def release(tag):
    """What GitHub says about the newest version of these screens."""
    return moved(f"https://github.com/izkprt/idotmatrix-homelab/releases/tag/{tag}")


def moved(address):
    """GitHub answers with the address of the newest release."""
    return {providers.RELEASE: httpx.Response(302, headers={"Location": address})}


def failing(answers, error):
    """The same addresses, all answering with an HTTP error code or an exception."""
    return dict.fromkeys(answers, error)


def load(cpu=3, ram=40, disk=9, temp=44, **more):
    return {"cpu": cpu, "ram": ram, "disk": disk, "temp": temp, **more}


def disk(kind="HD", life=None, **more):
    clean = dict.fromkeys(("bad", "new", "spin", "events", "pending", "offline"), 0)
    return {"type": kind, "ok": True, "life": life, **clean, **more}


def lately(minutes=70, last=8, before=None, **now):
    """Readings every 30 s: calm, or `before`, and then `now` in the `last` ones."""
    n = minutes * 2
    return [load(**(now if i >= n - last else before or {})) for i in range(n)]


# ------------------------------------------------------------------ one screen
class Screen:
    """A screen connected to its real providers, which read `web` (URL -> JSON, error code or exception) and `files`.

    `silent` is how many seconds ago the data stopped arriving. `common` is what DeskDot keeps for all the screens.
    """

    expected = (httpx.HTTPError, httpx.InvalidURL, ValueError)  # when reading; DeskDot itself forgives any error

    def __init__(self, app, web=None, files=None, weather=None, silent=0.0, common=None, **settings):
        self.web, self.files, self.asked = web or {}, files or {}, []
        hub = SimpleNamespace(http=SimpleNamespace(get=self._get))
        cls = REGISTRY[app]
        self.providers = {p.name: p(hub) for p in providers.ALL if p.name in cls.uses}
        self.providers["weather"] = SimpleNamespace(value=weather, age=0.0, error=None)
        self.common = common = {} if common is None else common

        def shared(key, make):
            if key not in common:
                common[key] = make({}, None)
            return common[key]

        self.app = cls(SimpleNamespace(provider=self.providers.__getitem__, shared=shared), cls.Settings(**settings))
        self.at = NOW - silent
        with self._clock():
            self.app.on_start()
            self.app.wants_focus()  # DeskDot asks before there is any data
            asyncio.run(self._fetch())
        self.at = NOW

    def later(self, seconds, web=None, files=None):
        """Time passes and the data, the same or new, arrives again."""
        self.at += seconds
        self.web, self.files = web or self.web, files or self.files
        with self._clock():
            asyncio.run(self._fetch())

    async def _get(self, url, headers=None, follow_redirects=True):
        self.asked.append(url)
        answer = {**release(f"v{VERSION}"), **self.web}[url]
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, httpx.Response):
            assert not follow_redirects, "it would download a whole page"
            return answer
        code = answer if isinstance(answer, int) else 200
        return httpx.Response(code, json=answer, request=httpx.Request("GET", url))

    async def _fetch(self):
        """What DeskDot's own loop does. Host files are read once for each of their readings, 30 s apart."""
        for p in self.providers.values():
            if p is self.providers["weather"]:
                continue
            rounds = max(map(len, self.files.values()), default=1) if p.name == "homelab_hostfile" else 1
            for ago in reversed(range(rounds)):
                now = {f: {**r[-1 - ago], "_at": self.at - 30 * ago} for f, r in self.files.items() if ago < len(r)}
                with patch.object(
                    providers.HostProvider, "_read", staticmethod(lambda f, now=now: now.get(f, "no file"))
                ):
                    try:
                        p.value, p.updated = await p.fetch(), self.at
                    except self.expected:
                        pass  # DeskDot keeps the last good value

    def _clock(self):
        return patch.multiple(time, time=lambda: self.at, localtime=lambda *_: TODAY)

    def turn(self, seconds):
        """The playlist shows it for this long, and then hides it."""
        with self._clock():
            self.app.on_start()
            for t in range(seconds * 2):
                yield self.draw(t / 2)
            self.app.on_stop()

    def draw(self, t=0.0):
        f = Frame()
        with self._clock():
            self.app.render(f, t)
        return f

    def ask(self, question):
        with self._clock():
            return getattr(self.app, question)()


# ------------------------------------------------------------------ the scenes
KUMA = {"url": "http://kuma"}
NET = {**KUMA, "speed_url": "http://speed"}
ONE = {"path": "a"}
TWO = {"title": "NAS", "path": "a", "title2": "PI", "path2": "b"}
QBIT = {"url": "http://qbit", "key": "k"}
GUARD = {"url": "http://adguard", "user": "me", "password": "p"}
JELLY = {"url": "http://jelly", "key": "k"}

PINGS = [
    int(p) for p in "15 13 16 14 12 14 13 11 12 9 10 8 15 10 7 12 13 11 13 14 18 15 13 11 8 12 15 12 16 14".split()
]
ALL_UP = kuma(*((f"Service {i}", UP) for i in range(25)))
FAST = kuma(("Internet", UP, PINGS))
SLOW = kuma(("Internet", UP, [14] * 40 + [180] * 3))
TIMEOUT = httpx.ConnectTimeout("made up")
BUSY = {"a": [load(ram=84)], "b": [load(cpu=100, ram=32, disk=95, temp=58)]}
CALM = {"a": lately(), "b": lately()}
UNUSUAL = {**CALM, "a": lately(cpu=60, ram=85)}
DISKS = {"a": [load(disks=[disk("SSD", life=97), disk(bad=6)])], "b": [load(disks=[disk("SSD", life=88)])]}
MANY_DISKS = {"a": [load(disks=[disk(bad=i) for i in range(6)])], "b": [load(disks=[disk("SSD", life=88)])]}
BROKEN_DISKS = {"a": [load(disks=[disk(ok=False), disk("SSD", ok=None), {"type": "HD", "ok": False, "gone": True}])]}
TWIN_DISKS = {"a": [load(disks=[disk(), disk(ok=False), disk("SSD", life=100), disk("SSD", ok=False)])]}
BACKUPS = {"a": [load(backup=NOW - 3 * DAY)], "b": [load(backup=NOW - 5 * 3600)]}
LATE = {"a": [load(backup=NOW - 12 * DAY)], "b": [load(backup=None)]}
FIVE = {**BUSY, "c": [load(cpu=12, temp=None)], "d": [load(cpu=95)], "e": [load(cpu=7)]}
MORE = "PVE1=c\nPVE2=d\nCloud = e"
FIVE_DISKS = {p: [load(disks=[disk(ok=p != "d")])] for p in "abcde"}
FIVE_BACKUPS = {p: [load(backup=NOW - (30 if p == "e" else 1) * DAY)] for p in "abcde"}
WORSE_DISKS = {"a": [load(disks=[disk(bad=7, new=1), disk("SSD", life=9)])]}
TORRENTS = qbittorrent(("Ubuntu.26.04_desktop", 0.42, 23_600_000, "downloading"), ("Debian", 0.99, 400_000, "forcedDL"))
NEWS = library(*(("Série de TV", f"Episode {i}", 0.2) for i in range(12)), (None, "Filme", 3), (None, "Old", 9))
ADS = adguard(8123, 45210)
MOVIE = jellyfin(("Ana", "Série de TV", 60, False), ("Leo", "Filme", 10, True))

# name: (seconds since it appeared, screen, what is behind it and its settings)
SCENES = {
    "clock": (0, "homelab_clock", dict(web=ALL_UP, weather=SUNNY, **KUMA)),
    "clock, no weather": (0, "homelab_clock", dict(web=ALL_UP, **KUMA)),
    "clock, Kuma fails": (0, "homelab_clock", dict(web=failing(ALL_UP, 500), weather=SUNNY, **KUMA)),
    "clock, alone": (0, "homelab_clock", {}),
    "status": (0, "homelab_status", dict(web=ALL_UP, **KUMA)),
    "status, checking": (0, "homelab_status", dict(web=kuma(("A", UP), ("B", PENDING), ("C", MAINTENANCE)), **KUMA)),
    "status, 120 services": (0, "homelab_status", dict(web=kuma(*((f"S{i}", UP) for i in range(120))), **KUMA)),
    "status, one down": (0.5, "homelab_status", dict(web=kuma(("A", UP), ("Photos", DOWN)), **KUMA)),
    "status, two down": (10.75, "homelab_status", dict(web=kuma(("Photos", DOWN), ("Router at home", DOWN)), **KUMA)),
    "status, just down": (0, "homelab_status", dict(web=down_for(0), **KUMA)),
    "status, down for a while": (0, "homelab_status", dict(web=down_for(59), **KUMA)),
    "status, down for long": (0, "homelab_status", dict(web=down_for(300), **KUMA)),
    "status, maintenance": (0, "homelab_status", dict(web=kuma(("A", UP), ("B", MAINTENANCE)), **KUMA)),
    "status, certificate": (0, "homelab_status", dict(web=certificates(60, 5, ""), **KUMA)),
    "status, whose certificate": (3, "homelab_status", dict(web=certificates(60, 5, ""), **KUMA)),
    "status, new version": (4, "homelab_status", dict(web={**ALL_UP, **release("v9.8.7")}, **KUMA)),
    "status, which version": (6, "homelab_status", dict(web={**ALL_UP, **release("v9.8.7")}, **KUMA)),
    "status, no address": (0, "homelab_status", {}),
    "status, Kuma fails": (0, "homelab_status", dict(web=failing(ALL_UP, TIMEOUT), **KUMA)),
    "status, old data": (0, "homelab_status", dict(web=ALL_UP, silent=121, **KUMA)),
    "internet": (0, "homelab_internet", dict(web=FAST, **KUMA)),
    "internet, speed": (0, "homelab_internet", dict(web={**FAST, **speedtest(628.0, 1234.0)}, **NET)),
    "internet, old speed": (0, "homelab_internet", dict(web={**FAST, **speedtest(628.0, 434.0, 27)}, **NET)),
    "internet, speed fails": (0, "homelab_internet", dict(web={**FAST, **failing(speedtest(1, 1), 500)}, **NET)),
    "internet, down": (0, "homelab_internet", dict(web=kuma(("Internet", DOWN, [14, 14])), **KUMA)),
    "internet, no ping yet": (0, "homelab_internet", dict(web=kuma(("Internet", PENDING)), **KUMA)),
    "internet, not on the page": (0, "homelab_internet", dict(web=ALL_UP, **KUMA)),
    "internet, no address": (0, "homelab_internet", {}),
    "internet, Kuma fails": (0, "homelab_internet", dict(web=failing(FAST, TIMEOUT), **KUMA)),
    "host": (0, "homelab_host", dict(files=BUSY, title="Media", **ONE)),
    "host, bars": (0, "homelab_host", dict(files=BUSY, path="b")),
    "host, no sensor": (0, "homelab_host", dict(files={"a": [load(temp=None)]}, title="Media", **ONE)),
    "host, silent": (0, "homelab_host", dict(files=BUSY, silent=121, title="Media", **ONE)),
    "host, no file": (0, "homelab_host", ONE),
    "hosts": (0, "homelab_hosts", dict(files=BUSY, **TWO)),
    "hosts, one silent": (0, "homelab_hosts", dict(files={"a": [load(temp=None)]}, **TWO)),
    "hosts, no file": (0, "homelab_hosts", TWO),
    "hosts, page 2 of 3": (5, "homelab_hosts", dict(files=FIVE, more=MORE, **TWO)),
    "hosts, page 3 of 3": (10, "homelab_hosts", dict(files=FIVE, more=MORE, **TWO)),
    "disks": (0, "homelab_disks", dict(files=DISKS, **TWO)),
    "disks, page 1": (0, "homelab_disks", dict(files=MANY_DISKS, **TWO)),
    "disks, page 2": (5, "homelab_disks", dict(files=MANY_DISKS, **TWO)),
    "disks, the failing one first": (0, "homelab_disks", dict(files=FIVE_DISKS, more=MORE, **TWO)),
    "disks, then the others": (5, "homelab_disks", dict(files=FIVE_DISKS, more=MORE, **TWO)),
    "disks, failing": (0, "homelab_disks", dict(files=BROKEN_DISKS, title="NAS", **ONE)),
    "disks, two of each": (0, "homelab_disks", dict(files=TWIN_DISKS, title="NAS", **ONE)),
    "disks, new defects": (0, "homelab_disks", dict(files=WORSE_DISKS, title="NAS", **ONE)),
    "disks, not sent": (0, "homelab_disks", dict(files=BUSY, **TWO)),
    "disks, no file": (0, "homelab_disks", ONE),
    "disks, no address": (0, "homelab_disks", dict(path="")),
    "backups": (0, "homelab_backups", dict(files=BACKUPS, **TWO)),
    "backups, late and none": (0, "homelab_backups", dict(files=LATE, **TWO)),
    "backups, not sent": (0, "homelab_backups", dict(files=BUSY, **ONE)),
    "backups, the late one first": (0, "homelab_backups", dict(files=FIVE_BACKUPS, more=MORE, **TWO)),
    "backups, page 3 of 3": (10, "homelab_backups", dict(files=FIVE_BACKUPS, more=MORE, **TWO)),
    "backups, silent": (0, "homelab_backups", dict(files=BACKUPS, silent=121, **TWO)),
    "weather": (0, "homelab_weather", dict(weather=SUNNY)),
    "weather, storm": (0, "homelab_weather", dict(weather={**SUNNY, "condition": "storm", "label": "STORM"})),
    "weather, no data": (0, "homelab_weather", {}),
    "anomaly, none": (0, "homelab_anomaly", dict(web=FAST, files=CALM, **KUMA, **TWO)),
    "anomaly, slow internet": (0, "homelab_anomaly", dict(web=SLOW, files=CALM, **KUMA, **TWO)),
    "anomaly, hot": (0, "homelab_anomaly", dict(web=SLOW, files={**CALM, "b": lately(temp=91)}, **KUMA, **TWO)),
    "anomaly, unusual": (0, "homelab_anomaly", dict(files=UNUSUAL, **TWO)),
    "anomaly, second one": (6, "homelab_anomaly", dict(files=UNUSUAL, **TWO)),
    "anomaly, disk full": (0, "homelab_anomaly", dict(files={"a": [load(disk=100)]}, **TWO)),
    "anomaly, no data": (0, "homelab_anomaly", dict(web=failing(FAST, 500), **KUMA, **TWO)),
    "downloads": (0, "homelab_downloads", dict(web=TORRENTS, **QBIT)),
    "downloads, scrolling": (3, "homelab_downloads", dict(web=TORRENTS, **QBIT)),
    "downloads, second one": (8, "homelab_downloads", dict(web=TORRENTS, **QBIT)),
    "downloads, stalled": (0, "homelab_downloads", dict(web=qbittorrent(("Debian", 0, 0, "stalledDL")), **QBIT)),
    "downloads, idle": (0, "homelab_downloads", dict(web=qbittorrent(("Debian", 0.5, 0, "stoppedDL")), **QBIT)),
    "downloads, no key": (0, "homelab_downloads", {}),
    "downloads, bad key": (0, "homelab_downloads", dict(web=failing(TORRENTS, 403), **QBIT)),
    "downloads, fails": (0, "homelab_downloads", dict(web=failing(TORRENTS, 500), **QBIT)),
    "downloads, old data": (0, "homelab_downloads", dict(web=TORRENTS, silent=121, **QBIT)),
    "watching": (0, "homelab_watching", dict(web=MOVIE, **JELLY)),
    "watching, paused": (8, "homelab_watching", dict(web=MOVIE, **JELLY)),
    "watching, idle": (0, "homelab_watching", dict(web=jellyfin(), **JELLY)),
    "watching, no key": (0, "homelab_watching", {}),
    "watching, bad key": (0, "homelab_watching", dict(web=failing(MOVIE, 401), **JELLY)),
    "watching, fails": (0, "homelab_watching", dict(web=failing(MOVIE, TIMEOUT), **JELLY)),
    "new media": (0, "homelab_library", dict(web=NEWS, **JELLY)),
    "new media, a film": (8, "homelab_library", dict(web=NEWS, **JELLY)),
    "new media, nothing": (0, "homelab_library", dict(web=library((None, "Old", 9)), **JELLY)),
    "new media, no key": (0, "homelab_library", {}),
    "new media, bad key": (0, "homelab_library", dict(web=failing(NEWS, 401), **JELLY)),
    "new media, fails": (0, "homelab_library", dict(web=failing(NEWS, 500), **JELLY)),
    "adguard": (0, "homelab_adguard", dict(web=ADS, **GUARD)),
    "adguard, just started": (0, "homelab_adguard", dict(web=adguard(0, 0), **GUARD)),
    "adguard, busy": (0, "homelab_adguard", dict(web=adguard(1_234_567, 2_000_000), **GUARD)),
    "adguard, no address": (0, "homelab_adguard", {}),
    "adguard, wrong password": (0, "homelab_adguard", dict(web=failing(ADS, 401), **GUARD)),
    "adguard, fails": (0, "homelab_adguard", dict(web=failing(ADS, TIMEOUT), **GUARD)),
}  # fmt: skip

# the pictures in the READMEs
SHOWN = (
    "clock", "status", "internet, speed", "hosts", "host", "disks",
    "backups", "weather", "downloads", "watching", "new media", "adguard",
    "anomaly, slow internet", "anomaly, hot", "disks, new defects", "backups, late and none",
    "status, down for a while", "status, certificate",
)  # fmt: skip
LANGUAGES = {"en": "screens.png", "pt": "screens.pt-BR.png"}
SHEET, DOCS = ROOT / "tests" / "screens.png", ROOT / "docs"
COLUMNS, ZOOM = 12, 4


def draw(name, lang):
    t, app, setup = SCENES[name]
    return Screen(app, lang=lang, **setup).draw(t).px


def sheet():
    """[(scene, language)] in the order of the picture."""
    return [(name, lang) for name in SCENES for lang in LANGUAGES]


def picture(cells, columns, zoom, gap):
    """The frames in a grid, over grey."""
    rows, size = -(-len(cells) // columns), 32 * zoom + gap
    out = np.full((rows * size, columns * size, 3), 70, np.uint8)
    for i, px in enumerate(cells):
        y, x = (i // columns) * size + gap // 2, (i % columns) * size + gap // 2
        out[y : y + 32 * zoom, x : x + 32 * zoom] = px.repeat(zoom, 0).repeat(zoom, 1)
    return Image.fromarray(out)


def docs_picture(lang):
    return picture([draw(n, lang) for n in SHOWN], 6, 10, 10)


def main():
    picture([draw(*c) for c in sheet()], COLUMNS, ZOOM, ZOOM).save(SHEET, optimize=True)
    for lang, name in LANGUAGES.items():
        docs_picture(lang).save(DOCS / name, optimize=True)


if __name__ == "__main__":
    main()
