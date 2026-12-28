"""The rules behind the screens, checked against made-up readings."""

import asyncio
import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from deskdot.gfx.font import measure
from plugin import draw, providers, rules, texts

NOW = 1_000_000.0
LIMITS = types.SimpleNamespace(warn=80, crit=92, temp_warn=75, temp_crit=88)
CALM = {"cpu": 5, "ram": 30, "disk": 10, "temp": 40}


def history(minutes, last=0, change=None, **base):
    """One reading every 30 s; `change` applies to the `last` readings."""
    n = minutes * 2
    out = [{**CALM, **base, "_at": NOW - 30 * (n - 1 - i)} for i in range(n)]
    for d in out[n - last :]:
        d.update(change or {})
    return out


class HostRules(unittest.TestCase):
    def check(self, past, *expected, now=NOW):
        found = rules.host_anomalies(past, now, LIMITS)
        self.assertEqual([(a["key"], a["red"]) for a in found], list(expected))

    def test_calm(self):
        self.check(history(70))
        self.check([])

    def test_short_peak_is_ignored(self):
        self.check(history(70, 2, {"cpu": 100}))
        self.check(history(70, 6, {"cpu": 95}))

    def test_high_for_three_minutes(self):
        self.check(history(70, 8, {"cpu": 95}), ("cpu", False))

    def test_a_dip_restarts_the_count(self):
        past = history(70, 8, {"cpu": 95})
        past[-4]["cpu"] = 20
        self.check(past)

    def test_unusual_needs_history(self):
        self.check(history(70, 8, {"cpu": 50}), ("cpu", False))
        self.check(history(10, 8, {"cpu": 50}))
        self.check(history(70, cpu=50))

    def test_critical_is_red_and_first(self):
        self.check(history(70, 8, {"cpu": 95, "temp": 90, "disk": 93}), ("temp", True), ("disk", True), ("cpu", False))

    def test_disk_does_not_wait(self):
        self.check(history(1, disk=85), ("disk", False))

    def test_missing_sensor_and_old_data(self):
        self.check(history(70, temp=None))
        self.check(history(70, cpu=99), now=NOW + 200)

    def test_what_is_not_a_number(self):
        for odd in (float("inf"), float("-inf"), float("nan"), "99", [99]):
            self.check(history(70, 8, dict.fromkeys(("cpu", "ram", "disk", "temp"), odd)))


class PingRules(unittest.TestCase):
    def test_slow(self):
        self.assertEqual(rules.ping_anomaly([14] * 57 + [180] * 3)["value"], 180)

    def test_not_slow_enough(self):
        for h in ([14] * 60, [14] * 58 + [180] * 2, [14] * 57 + [40] * 3, [1] * 57 + [30] * 3, [180] * 3):
            self.assertIsNone(rules.ping_anomaly(h))


class KumaRules(unittest.TestCase):
    def parse(self, *beats, **monitor):
        page = {"publicGroupList": [{"monitorList": [{"id": 7, "name": "A", **monitor}]}]}
        [m] = providers.parse_kuma(page, {"heartbeatList": {"7": [{"status": s, "time": at} for s, at in beats]}})
        return m

    def test_when_an_outage_started(self):
        first, second = "1970-01-01 01:00:00.000", "1970-01-01 02:00:00"
        for beats, since, exact in (
            ([(1, first), (0, second)], 7200, True),
            ([(0, first), (1, first), (0, second), (0, "later")], 7200, True),
            ([(0, first), (0, second)], 3600, False),
            ([(1, first), (0, "1970-01-01T02:00:00+01:00")], 3600, True),
            ([(1, first), (0, None)], None, True),
            ([(1, first)], None, True),
            ([], None, False),
        ):
            m = self.parse(*beats)
            self.assertEqual((m["since"], m["exact"]), (since, exact), beats)

    def test_days_left_of_a_certificate(self):
        self.assertEqual(self.parse(certExpiryDaysRemaining=5, validCert=True)["cert"], 5)
        self.assertIsNone(self.parse(certExpiryDaysRemaining="", validCert=False)["cert"])
        self.assertIsNone(self.parse()["cert"])


class SpeedRules(unittest.TestCase):
    GOOD = {"download": 627.97, "upload": 434.1, "failed": False, "created_at": "2026-01-01T12:00:01.000000-03:00"}

    def fetch(self, body, before=None):
        """One fetch against a fake server; returns the provider's new value."""
        seen = []

        async def get(url, headers):
            seen.append(url)
            return types.SimpleNamespace(raise_for_status=lambda: None, json=lambda: body)

        p = providers.SpeedProvider(types.SimpleNamespace(http=types.SimpleNamespace(get=get)))
        p.configure("http://speedtest.local/ ")
        p.value = before
        value = asyncio.run(p.fetch())
        self.assertEqual(seen, ["http://speedtest.local/api/speedtest/latest"])
        return value

    def test_good(self):
        self.assertEqual(self.fetch({"data": self.GOOD}), {"down": 627.97, "up": 434.1, "at": 1767279601.0})

    def test_failed_keeps_the_last_good_one(self):
        old = {"down": 1.0, "up": 1.0, "at": 0.0}
        for bad in ({**self.GOOD, "failed": True}, {**self.GOOD, "download": None}, None):
            self.assertEqual(self.fetch({"data": bad}, old), old)
            self.assertEqual(self.fetch({"data": bad}), {})

    def test_newer_api(self):
        new = {"download": 78_496_250, "upload": 54_262_500, "download_bits": 627_970_000, "upload_bits": 434_100_000}
        new.update(status="completed", created_at="2026-01-01 15:00:01", data={})
        found = {"down": 627.97, "up": 434.1, "at": 1767279601.0}
        self.assertEqual(providers.parse_speed({"data": new}), found)
        # the test's own time wins: `created_at` is in the time zone of that server
        exact = {**new, "created_at": "2026-01-01 12:00:01", "data": {"timestamp": "2026-01-01T15:00:01Z"}}
        self.assertEqual(providers.parse_speed({"data": exact}), found)
        running = {"download": None, "upload": None, "status": "running", "created_at": "2026-01-01 15:00:01"}
        self.assertIsNone(providers.parse_speed({"data": running}))

    def test_text_fits(self):
        for mbps, text in ((0.4, "0"), (627.97, "628"), (999.6, "1.0"), (1234, "1.2"), (9960, "10G"), (25000, "25G")):
            self.assertEqual(draw.speed_text(mbps), text)
            self.assertLessEqual(measure(text, "tiny"), 11, text)


class HostFiles(unittest.TestCase):
    def test_reads_only_what_makes_sense(self):
        read = providers.HostProvider._read
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "host.json")
            self.assertEqual(read(str(path)), f"{path} does not exist")
            for text, why in (
                ("", "the file is not JSON"),
                ('{"cpu": 1', "the file is not JSON"),
                ("[1, 2]", "the file has no numbers"),
                ("null", "the file has no numbers"),
            ):
                path.write_text(text)
                self.assertEqual(read(str(path)), why, text)
            self.assertEqual(read(folder), "DeskDot is not allowed to read the file")
            path.write_text(json.dumps(CALM))
            os.utime(path, (NOW, NOW))
            self.assertEqual(read(str(path)), {**CALM, "disks": [], "_at": NOW})

    def test_a_wrong_list_of_disks_does_not_stop_the_panel(self):
        good = {"type": "HD", "ok": True, "life": None, "bad": 0}
        gone = {"type": "HD", "ok": False, "gone": True}
        wrong = (
            3.7,
            None,
            [],
            {},
            {"ok": True},
            {"type": 1},
            {**good, "bad": "x"},
            {**good, "life": float("inf")},
            {**good, "ok": []},
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "host.json")
            for disks, left in (([good, *wrong, gone], [good, gone]), ("x", []), (5, []), (None, []), ({}, [])):
                path.write_text(json.dumps({**CALM, "disks": disks}))
                found = providers.HostProvider._read(str(path))["disks"]
                self.assertEqual(found, left, disks)
                self.assertTrue(all(rules.disk_color(d) for d in found))


class NewAddress(unittest.IsolatedAsyncioTestCase):
    """In DeskDot's own polling loop, a new address is read at once, not at the next round."""

    PAGE = {"publicGroupList": [{"monitorList": [{"id": 1, "name": "nas"}]}]}
    SPEED = {"data": {"download": 1, "upload": 1, "created_at": "2027-01-15T12:00:00"}}

    async def asyncSetUp(self):
        self.gave_up = asyncio.Event()  # until then, `old` does not answer
        self.asked = []

    async def get(self, url, headers=None):
        self.asked.append(url)
        if "old" in url:
            await self.gave_up.wait()
            raise httpx.ConnectTimeout("")
        answer = self.SPEED if "speedtest" in url else self.PAGE
        return httpx.Response(200, json=answer, request=httpx.Request("GET", url))

    def start(self, provider):
        p = provider(types.SimpleNamespace(http=types.SimpleNamespace(get=self.get), on_change=lambda _: None))
        self.addAsyncCleanup(p.stop)
        return p

    async def test_of_a_screen_that_is_not_on_the_panel(self):
        kuma, files = self.start(providers.KumaProvider), self.start(providers.HostProvider)
        with patch.object(providers.HostProvider, "_read", staticmethod(lambda _: dict(CALM, _at=NOW))):
            for p, first, second in ((kuma, ("http://a", "s"), ("http://b", "s")), (files, "a", "b")):
                p.want(self, [first])
                p.acquire()
                await asyncio.sleep(0.05)
                p.release()
                p.want(self, [second])
                await asyncio.sleep(0.05)
                p.acquire()
                await asyncio.sleep(0.05)
                self.assertIn(second, p.value, p.name)

    async def test_the_old_one_is_left_alone(self):
        kuma, other = self.start(providers.KumaProvider), type("Screen", (), {})()
        kuma.acquire()
        for screen, server in ((self, "http://a"), (other, "http://a"), (self, "http://b")):
            kuma.want(screen, [(server, "s")])
        self.assertEqual(kuma.wanted, {("http://a", "s"), ("http://b", "s")}, "another screen still uses it")
        kuma.want(other, [("http://b", "s")])
        await asyncio.sleep(0.05)
        self.asked.clear()
        kuma.refresh()
        await asyncio.sleep(0.05)
        self.assertEqual({url[:8] for url in self.asked}, {"http://b"})
        del other
        kuma.want(self, [])
        self.assertEqual(kuma.wanted, set(), "nor is one of a screen that is gone")

    async def test_while_the_old_one_does_not_answer(self):
        kuma, speed = self.start(providers.KumaProvider), self.start(providers.SpeedProvider)
        for server in ("http://old", "http://new"):
            kuma.want(self, [(server, "s")])
            speed.configure(server)
            kuma.acquire()
            speed.acquire()
            await asyncio.sleep(0.05)
        self.gave_up.set()
        await asyncio.sleep(0.05)
        self.assertTrue(kuma.monitors("http://new", "s"))
        self.assertEqual((speed.value or {}).get("down"), 1)
        self.assertEqual(speed.why, "")


class DiskRules(unittest.TestCase):
    HD = {"type": "HD", "ok": True, "life": None, "bad": 6, "new": 0, "spin": 10, "events": 0, "pending": 0}
    SSD = {**HD, "type": "SSD", "life": 98, "bad": 0, "spin": 0}

    def check(self, disk, health, color, **change):
        d = {**disk, **change}
        self.assertEqual((rules.disk_health(d), rules.disk_color(d)), (health, color), change)

    def test_published_examples(self):
        clean = {**self.HD, "bad": 0, "spin": 0}
        self.assertEqual(rules.disk_health(clean), 100)
        self.assertEqual(rules.disk_health({**clean, "bad": 2}), 98)
        self.assertEqual(rules.disk_health({**clean, "bad": 2, "pending": 5}), 95)
        self.assertEqual(rules.disk_health({**clean, "offline": 512}), 30)

    def test_hard_drive(self):
        self.check(self.HD, 97, draw.GREEN, bad=3, spin=0)
        self.check(self.HD, 65, draw.AMBER)
        self.check(self.HD, 65, draw.RED, bad=7, new=1)
        self.check(self.HD, 65, draw.RED, pending=1)
        self.check(self.HD, 28, draw.RED, bad=500, spin=2)
        self.check(self.HD, 65, draw.RED, ok=False)

    def test_ssd(self):
        self.check(self.SSD, 98, draw.GREEN)
        self.check(self.SSD, 98, draw.AMBER, bad=1, new=1)
        self.check(self.SSD, 20, draw.AMBER, life=20)
        self.check(self.SSD, 10, draw.RED, life=10)
        self.check(self.SSD, 100, draw.GREEN, life=None)

    def test_silent_and_missing(self):
        self.check(self.HD, None, draw.AMBER, ok=None)
        gone = {"type": "HD", "ok": False, "gone": True}
        self.assertEqual((rules.disk_health(gone), rules.disk_color(gone)), (None, draw.RED))


class Texts(unittest.TestCase):
    def test_every_text_fits_the_panel(self):
        words = [t for lang in texts.TEXT.values() for t in lang.values()] + list(texts.CONDITIONS_PT.values())
        for text in words:
            self.assertLessEqual(draw.heading_width(text), 32, text)
        for text in texts.CONDITIONS_PT.values():  # drawn by DeskDot, without the narrow I
            self.assertLessEqual(measure(text, "tiny"), 32, text)


if __name__ == "__main__":
    unittest.main()
