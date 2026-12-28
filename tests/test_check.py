"""`install.sh check`, the part of the screens: says what is wrong, never an address or a key, and changes nothing."""

import asyncio
import json
import os
import re
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from deskdot.engine import REGISTRY
from plugin import VERSION, check, providers, texts
from scenes import ADS, ALL_UP, MOVIE, NEWS, TORRENTS, disk, kuma, load, release, speedtest

SECRET = "s3cret"
KUMA = {"url": "http://kuma"}
WEB = {**ALL_UP, **TORRENTS, **MOVIE, **NEWS, **ADS, **speedtest(500, 50), **release(f"v{VERSION}")}
QBIT = {"homelab_downloads": {"url": "http://qbit", "key": SECRET}}
GUARD = {"homelab_adguard": {"url": "http://adguard", "user": "me", "password": SECRET}}
JELLY = {"url": "http://jelly", "key": SECRET}


class House:
    """DeskDot with these screens in the playlist, or only with settings. `web` is as in scenes.py."""

    def __init__(self, test, web=None, playlist=(), items=(), **apps):
        self.web, self.asked, self.apps = {**WEB, **(web or {})}, [], apps
        folder = tempfile.TemporaryDirectory()
        test.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "numbers").mkdir()
        hub = SimpleNamespace(http=SimpleNamespace(get=self._get))
        live = {p.name: p(hub) for p in providers.ALL}
        hub.get = live.__getitem__
        listed = [SimpleNamespace(app=f"homelab_{a}", settings={}, enabled=True) for a in playlist]
        listed += [SimpleNamespace(app=f"homelab_{a}", settings=s, enabled=True) for a, s in items]
        self.engine = SimpleNamespace(
            hub=hub,
            mode="playlist",
            playlist=SimpleNamespace(enabled=True, items=listed),
            device=SimpleNamespace(info=SimpleNamespace(kind="ble", status="connected", address="AA:BB")),
            base_settings=lambda name: dict(self.apps.get(name, {})),
            _make_settings=lambda name, own: REGISTRY[name].Settings(**{**self.apps.get(name, {}), **(own or {})}),
        )

    async def _get(self, url, headers=None, follow_redirects=True):
        self.asked.append(url)
        answer = self.web.get(url, 404)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, httpx.Response):
            return answer
        code = answer if isinstance(answer, int) else 200
        return httpx.Response(code, json=answer, request=httpx.Request("GET", url))

    def sends(self, name, seconds=5, folder="numbers", **numbers):
        path = self.root / folder / f"{name}.json"
        path.write_text(json.dumps(load(**numbers)))
        os.utime(path, (time.time() - seconds,) * 2)
        return str(path)

    def check(self, lang="en"):
        with patch.object(check, "NUMBERS", self.root / "numbers"):
            said = asyncio.run(check.report(self.engine, lang))
        return said["lines"], said["wrong"]


class Check(unittest.TestCase):
    maxDiff = None

    def test_all_is_well(self):
        house = House(self, playlist=("status", "internet", "clock", "downloads", "adguard", "library", "disks"), **{
            "homelab_status": KUMA, "homelab_clock": KUMA, **QBIT, **GUARD, "homelab_library": JELLY,
            "homelab_internet": {**KUMA, "monitor": "Service 1", "speed_url": "http://speed"},
        })  # fmt: skip
        house.apps["homelab_disks"] = {"title": "PVE1", "path": house.sends("pve1", disks=[disk()])}
        house.apps["homelab_hosts"] = {"title": "PV1", "path": house.sends("pve1", disks=[disk()])}
        lines, wrong = house.check()
        self.assertEqual(wrong, 0, lines)
        self.assertRegex(lines[0], rf"^  Screens v{VERSION} \(the newest\), DeskDot \S+, panel connected$")
        self.assertEqual(lines[1:], [
            "  Uptime Kuma: ok, 25 monitors",
            "  Server PVE1: ok, 5 s ago",
            "  No problem in: Status, Internet, Clock, Downloads, AdGuard, New Media, Disks, Two Hosts",
            "  Not in the playlist: Two Hosts",
        ])  # fmt: skip

    def test_in_portuguese(self):
        house = House(
            self, web={"http://qbit" + providers.QbittorrentProvider.path: 401}, playlist=("downloads",), **QBIT
        )
        house.sends("rede", 3 * 86400)
        lines, wrong = house.check("pt")
        self.assertEqual((wrong, lines[1:]), (2, [
            "! Servidor REDE: parou de enviar há 3 dias",
            "! Downloads - a chave de API foi recusada",
        ]))  # fmt: skip

    def test_each_thing_that_can_be_wrong(self):
        page = "http://kuma/api/status-page/default"
        guard = "http://adguard" + providers.AdguardProvider.path
        for web, playlist, apps, told in (
            ({page: httpx.ConnectError(f"http://me:{SECRET}@kuma")}, ("status", "clock"),
             {"homelab_status": KUMA, "homelab_clock": KUMA}, "Status, Clock - Uptime Kuma: could not connect"),
            ({page: 404}, ("status",), {"homelab_status": KUMA}, "Status - Uptime Kuma: not found (error 404)"),
            ({}, ("status",), {}, "Status - set the Uptime Kuma address"),
            ({}, ("internet",), {"homelab_internet": {**KUMA, "monitor": "Fibre"}},
             "Internet - the Uptime Kuma status page has no monitor named Fibre"),
            (kuma(), ("status",), {"homelab_status": KUMA}, "Status - the Uptime Kuma status page has no monitors"),
            ({guard: 403}, ("adguard",), GUARD, "AdGuard - the user or the password was refused"),
            ({guard: httpx.ReadTimeout(SECRET)}, ("adguard",), GUARD, "AdGuard - it did not answer in time"),
            ({}, ("adguard",), {}, "AdGuard - set the address, the user and the password"),
            ({}, ("disks",), {}, "Disks - it has no server yet, see Your servers in the README"),
            ({}, ("host",), {"homelab_host": {"title": "NAS", "path": "/no/nas.json"}},
             "Server NAS: /no/nas.json does not exist"),
        ):  # fmt: skip
            for lang in ("en", "pt"):
                with self.subTest(told, lang=lang):
                    lines, wrong = House(self, web=web, playlist=playlist, **apps).check(lang)
                    self.assertEqual(wrong, 1, lines)
                    [line] = (x for x in lines if x.startswith("! "))
                    self.assertNotIn(SECRET, "".join(lines))
                    if lang == "en":
                        self.assertEqual(line, f"! {told}")
                    else:  # all of it is translated
                        self.assertNotRegex(line, r"\b(the|it|not|is|with|server)\b")

    def test_every_reason_is_translated(self):
        """The texts of the screens and the ones of this list are the same, so that none is left behind."""
        code = "".join(p.read_text() for p in Path(providers.__file__).parent.glob("*.py") if p.name != "texts.py")
        code = re.sub(r'"\s*\n\s*f?"', "", code)
        for english in texts.REASONS_PT:
            words = english.split(" (error")[0]
            self.assertIn(words, code)

    def test_servers(self):
        house = House(self, playlist=("backups",))
        mine = house.sends("nas", 3, folder=".", backup=None)
        house.sends("silent", 7200)
        house.sends("unused", 1)
        (house.root / "numbers/broken.json").write_text("{")
        house.apps["homelab_backups"] = {"title": "", "path": mine, "more": f"box={house.sends('box', 2)}"}
        lines, wrong = house.check()
        self.assertEqual((wrong, lines[1:]), (2, [
            "  Server NAS: ok, 3 s ago",
            "  Server BOX: ok, 2 s ago",
            "! Server BROKEN: the file is not JSON",
            "! Server SILENT: it stopped sending 2 h ago",
            "  Server UNUSED: ok, 1 s ago, but no screen shows it",
            "  No problem in: Backups",
        ]))  # fmt: skip

    def test_what_no_server_sends(self):
        """A virtual machine has no disks of its own, and not every server has backups."""
        house = House(self, playlist=("disks",))
        house.apps["homelab_disks"] = house.apps["homelab_backups"] = {"path": house.sends("vm"), "path2": ""}
        lines, wrong = house.check()
        self.assertEqual((wrong, lines[2:]), (1, ["! Disks - it sends no disks, see Disk health in the README"]))
        house.sends("pve", disks=[disk()])
        house.apps["homelab_disks"]["path2"] = str(house.root / "numbers/pve.json")
        self.assertEqual(house.check()[1], 0)

    def test_the_panel_and_the_playlist(self):
        house = House(self)
        house.engine.device.info.status, house.engine.mode = "error", "manual"
        lines, wrong = house.check()
        self.assertEqual((wrong, lines[1:]), (1, ["  The playlist is off, so only one screen shows"]))
        self.assertTrue(lines[0].startswith("! ") and lines[0].endswith("the panel is not connected"))
        house.engine.device.info.kind = "sim"
        self.assertTrue(house.check()[0][0].endswith("simulated panel"))

    def test_what_is_out_of_the_playlist(self):
        """The installer fills the address in screens that the person may never use. If it does not work, it counts."""
        page = "http://kuma/api/status-page/default"
        house = House(self, homelab_status={"lang": "pt"}, homelab_anomaly=KUMA, homelab_disks={"title": "X"})
        self.assertEqual(house.check()[0][1:], [])
        house.apps["homelab_status"] = KUMA
        self.assertIn("  Not in the playlist: Status", house.check()[0])
        house.web[page] = 500
        self.assertEqual(house.check()[1], 1)

    def test_a_screen_of_yours_does_not_break_it(self):
        class Mine(check.HomelabApp):
            Settings = REGISTRY["homelab_weather"].Settings
            name = "Mine"

            def problems(self):
                raise RuntimeError

        for name in ("homelab_mine", "mine"):  # without an address, or not one of these
            with patch.dict(REGISTRY, {name: Mine}):
                house = House(self, playlist=("status",), homelab_status=KUMA)
                if name == "mine":
                    house.engine.playlist.items.append(SimpleNamespace(app=name, settings={}, enabled=True))
                self.assertEqual(house.check()[1], 0)

    def test_anomaly_also_needs_its_uptime_kuma(self):
        house = House(self, web={"http://kuma/api/status-page/default": 404}, playlist=("anomaly",))
        for more, told in (
            ({}, []),
            (KUMA, ["! Anomaly - Uptime Kuma: not found (error 404)"]),
        ):
            house.apps["homelab_anomaly"] = {"title": "PV1", "path": house.sends("pve1"), **more}
            lines, wrong = house.check()
            self.assertEqual((wrong, [x for x in lines if x.startswith("!")]), (len(told), told))

    def test_versions(self):
        for answer, said in (
            (release("v99.0.0"), "(v99.0.0 is out: "),
            ({providers.RELEASE: 403}, f"v{VERSION} (GitHub did not"),
        ):
            for playlist in ("status",), ():
                self.assertIn(said, House(self, web=answer, playlist=playlist).check()[0][0])
        house = House(self, playlist=("status",), homelab_status={**KUMA, "updates": False})
        self.assertIn(f"v{VERSION}, ", house.check()[0][0])
        self.assertNotIn(providers.RELEASE, house.asked)

    def test_the_panel_does_not_notice(self):
        house = House(self, playlist=("status", "adguard"), homelab_status=KUMA, **GUARD)
        house.check()
        for p in (house.engine.hub.get(name) for name in (x.name for x in providers.ALL)):
            self.assertEqual((p.value, p.updated, p.error), (None, 0.0, None), p.name)
            self.assertFalse(getattr(p, "wanted", False) or any(getattr(p, "target", ())), p.name)

    def test_adguard_is_not_asked_again_with_a_wrong_password(self):
        guard = "http://adguard" + providers.AdguardProvider.path
        house = House(self, web={guard: 401}, playlist=("adguard",), **GUARD)
        live = house.engine.hub.get("homelab_adguard")
        live.configure("http://adguard", f"me:{SECRET}")
        live.value, live.updated = asyncio.run(live.fetch()), time.time()
        for _ in range(3):
            self.assertEqual(house.check()[1], 1)
        self.assertEqual(house.asked.count(guard), 1)
        house.web[guard], house.apps["homelab_adguard"]["password"] = ADS[guard], "right"  # it was corrected
        self.assertEqual(house.check()[1], 0)

    def test_the_same_screen_twice_in_the_playlist(self):
        house = House(self, web={"http://b/control/stats?recent=86400000": 500}, items=[
            ("adguard", {"url": "http://adguard", "user": "me", "password": SECRET}),
            ("adguard", {"url": "http://b", "user": "me", "password": SECRET}),
        ])  # fmt: skip
        lines, wrong = house.check()
        self.assertEqual(
            (wrong, lines[1:]), (1, ["! AdGuard - it answered with error 500", "  No problem in: AdGuard"])
        )

    def test_the_action(self):
        house = House(self)
        app = REGISTRY["homelab_status"](SimpleNamespace(_engine=house.engine), REGISTRY["homelab_status"].Settings())
        with patch.object(check, "NUMBERS", house.root):
            self.assertIn("Telas", asyncio.run(app.action("check", {"lang": "pt"}))["lines"][0])
            self.assertIn("Screens", asyncio.run(app.action("check", {"lang": ["x"]}))["lines"][0])
        with self.assertRaises(KeyError):
            asyncio.run(app.action("other", {}))


if __name__ == "__main__":
    unittest.main()
