"""Every screen in every state, against made-up servers. See scenes.py."""

import itertools
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import numpy as np
from PIL import Image

import plugin
from deskdot.engine.app import REGISTRY
from deskdot.gfx import Frame
from deskdot.gfx.font import measure
from homelab_screens.base import language
from scenes import (
    ADS,
    ALL_UP,
    BACKUPS,
    CALM,
    COLUMNS,
    DAY,
    DISKS,
    DOWN,
    FAST,
    GUARD,
    JELLY,
    KUMA,
    LANGUAGES,
    LATE,
    MAINTENANCE,
    MORE,
    MOVIE,
    NET,
    NEWS,
    NOW,
    ONE,
    PENDING,
    QBIT,
    SCENES,
    SHEET,
    SLOW,
    TORRENTS,
    TWO,
    UP,
    WORSE_DISKS,
    Screen,
    certificates,
    disk,
    down_for,
    draw,
    failing,
    jellyfin,
    kuma,
    lately,
    library,
    load,
    moved,
    picture,
    qbittorrent,
    release,
    sheet,
    speedtest,
    speedtest_v1,
)  # fmt: skip


class Pictures(unittest.TestCase):
    def test_same_as_the_sheet(self):
        cells = sheet()
        blank = picture([np.zeros((32, 32, 3), np.uint8)] * len(cells), COLUMNS, 1, 0)
        saved = Image.open(SHEET).convert("RGB")
        zoom, gap = 4, 4
        self.assertEqual(saved.size, tuple(n * (32 * zoom + gap) // 32 for n in blank.size), "run tests/scenes.py")
        px = np.asarray(saved)[gap // 2 :: zoom, gap // 2 :: zoom]
        for i, (name, lang) in enumerate(cells):
            y, x = i // COLUMNS * 33, i % COLUMNS * 33
            with self.subTest(name, lang=lang):
                self.assertTrue(np.array_equal(draw(name, lang), px[y : y + 32, x : x + 32]), "looks different")

    def test_every_screen_has_scenes(self):
        ours = {i for i in REGISTRY if i.startswith("homelab_")}
        self.assertEqual({app for _, app, _ in SCENES.values()}, ours)
        self.assertEqual(len(ours), 13)

    def test_disk_names_do_not_touch_the_values(self):
        states = [{}, {"life": 100}, {"life": 9}, {"ok": None}, {"ok": False}, {"ok": False, "gone": True}]
        for lang, state, hds, ssds in itertools.product(LANGUAGES, states, range(3), range(3)):
            disks = [disk("HD", **state)] * hds + [disk("SSD", **state)] * ssds
            px = Screen("homelab_disks", files={"a": [{"disks": disks}]}, path="a", lang=lang).draw().px
            for i in range(len(disks)):
                row = px[7 + 6 * i : 12 + 6 * i]
                name = (row == plugin.draw.GREY).all(2).any(0)
                value = row.any(2).any(0) & ~name
                gap = value.nonzero()[0].min() - name.nonzero()[0].max() - 1
                self.assertGreaterEqual(gap, 2, (lang, state, hds, ssds, i))


class Playlist(unittest.TestCase):
    """When a screen is skipped, and when it takes over the panel."""

    def check(self, app, relevant=True, focus=False, **setup):
        s = Screen(app, **setup)
        self.assertEqual((s.ask("relevant"), s.ask("wants_focus")), (relevant, focus))
        return s

    def test_status(self):
        outage = kuma(("A", UP), ("B", DOWN))
        self.check("homelab_status", web=ALL_UP, **KUMA)
        self.check("homelab_status", web=outage, focus=True, **KUMA)
        self.check("homelab_status", web=outage, takeover=False, **KUMA)
        self.check("homelab_status", web=outage, silent=121, **KUMA)
        self.check("homelab_status", web=failing(outage, 500), **KUMA)

    def test_disks(self):
        self.check("homelab_disks", files=DISKS, **TWO)
        self.check("homelab_disks", files=WORSE_DISKS, focus=True, **TWO)
        self.check("homelab_disks", files=WORSE_DISKS, takeover=False, **TWO)
        self.check("homelab_disks", files=WORSE_DISKS, silent=121, **TWO)

    def test_backups(self):
        self.check("homelab_backups", files=BACKUPS, takeover=True, **TWO)
        self.check("homelab_backups", files=BACKUPS, takeover=True, days=2, focus=True, **TWO)
        self.check("homelab_backups", files=LATE, takeover=True, focus=True, **TWO)
        self.check("homelab_backups", files=LATE, **TWO)
        self.check("homelab_backups", files=LATE, takeover=True, silent=121, **TWO)
        self.check("homelab_backups", files=DISKS, takeover=True, **TWO)

    def test_anomaly(self):
        hot, setup = {**CALM, "b": lately(temp=91)}, {**KUMA, **TWO}
        self.check("homelab_anomaly", web=FAST, files=CALM, relevant=False, **setup)
        self.check("homelab_anomaly", web=SLOW, files=CALM, **setup)
        self.check("homelab_anomaly", web=FAST, files=hot, focus=True, **setup)
        self.check("homelab_anomaly", web=FAST, files=hot, silent=121, relevant=False, **setup)
        # an outage belongs to Homelab Status
        self.check("homelab_anomaly", web=kuma(("Internet", DOWN, [14] * 40 + [900] * 3)), relevant=False, **setup)

    def test_an_alert_lets_go_of_the_panel(self):
        outage, both = kuma(("A", DOWN), ("B", UP)), kuma(("A", DOWN), ("B", DOWN))
        s = Screen("homelab_status", web=outage, hold=10, **KUMA)
        self.assertTrue(s.ask("wants_focus"))
        s.later(599)
        self.assertTrue(s.ask("wants_focus"))
        s.later(1)
        self.assertFalse(s.ask("wants_focus"))
        s.later(60, both)
        self.assertTrue(s.ask("wants_focus"), "another service went down")
        s.later(600, outage)
        self.assertFalse(s.ask("wants_focus"), "one came back, the other is old news")
        s.later(60, ALL_UP)
        self.assertFalse(s.ask("wants_focus"))
        s.later(60, outage)
        self.assertTrue(s.ask("wants_focus"), "down again")

    def test_an_alert_can_stay_until_it_is_solved(self):
        s = Screen("homelab_status", web=kuma(("A", DOWN)), hold=0, **KUMA)
        for _ in range(3):
            self.assertTrue(s.ask("wants_focus"))
            s.later(5 * DAY)
        s.later(60, ALL_UP)
        self.assertFalse(s.ask("wants_focus"))

    def test_no_news_is_not_good_news(self):
        outage = kuma(("A", DOWN))
        s = Screen("homelab_status", web=outage, hold=10, **KUMA)
        self.assertTrue(s.ask("wants_focus"))
        s.later(900, failing(outage, 500))
        self.assertFalse(s.ask("wants_focus"))
        s.later(60, outage)
        self.assertFalse(s.ask("wants_focus"), "the same outage, already shown")

    def test_a_disk_that_gets_worse_is_a_new_alert(self):
        def server(**now):
            return {"a": [load(disks=[disk(bad=7, **now)])]}

        s = Screen("homelab_disks", files=server(new=1), hold=10, **ONE)
        self.assertTrue(s.ask("wants_focus"))
        s.later(600)
        self.assertFalse(s.ask("wants_focus"))
        s.later(60, files=server(new=2))
        self.assertTrue(s.ask("wants_focus"))

    def turns(self, screens, seconds):
        """Who holds the panel at each second, asked like DeskDot does: the first screen that wants it, else None."""
        seen = []
        for _ in range(seconds):
            seen.append(next((name for name, s in screens if s.ask("wants_focus")), None))
            for _, s in screens:
                s.later(1)
        return seen

    def alerts(self, **hold):
        common = {}
        return [
            ("clock", Screen("homelab_clock", web=ALL_UP, common=common, **KUMA)),
            ("status", Screen("homelab_status", web=kuma(("A", DOWN)), common=common, **KUMA, **hold)),
            ("disks", Screen("homelab_disks", files=WORSE_DISKS, common=common, **ONE, **hold)),
            (
                "anomaly",
                Screen("homelab_anomaly", files={"a": lately(temp=91, last=140)}, common=common, **ONE, **hold),
            ),
        ]

    def test_alerts_take_turns(self):
        for hold in (0, 10):
            screens = self.alerts(hold=hold)
            seen = self.turns(screens, 110)
            self.assertNotIn(None, seen)
            for name in ("status", "disks", "anomaly"):
                self.assertGreaterEqual(seen.count(name), 20, (hold, name))
            self.assertLessEqual(sum(a != b for a, b in zip(seen, seen[1:], strict=False)), 6)

    def test_an_alert_older_than_the_playlist_does_not_hide_the_others(self):
        screens = self.alerts(hold=0)
        for _, s in screens:
            s.common.clear()  # as if DeskDot had asked none of them yet
        seen = self.turns(screens, 61)
        self.assertEqual((seen[0], set(seen[1:])), (None, {"status", "disks", "anomaly"}))

    def test_a_screen_taken_out_of_the_playlist_does_not_get_a_turn(self):
        screens = self.alerts(hold=0)
        self.turns(screens, 60)
        seen = self.turns(screens[:2], 110)
        self.assertLessEqual(seen.count(None), 2, "at most one step for each one that left")
        self.assertEqual(set(seen[-60:]), {"status"})

    def test_lists(self):
        for app, web, idle, setup in (
            ("homelab_library", NEWS, library((None, "Old", 9)), JELLY),
            ("homelab_downloads", TORRENTS, qbittorrent(), QBIT),
            ("homelab_watching", MOVIE, jellyfin(), JELLY),
        ):
            self.check(app, web=web, **setup)
            self.check(app, web=idle, relevant=False, **setup)
            self.check(app, web=web, silent=1501, relevant=False, **setup)
            for error in (401, 500):
                self.check(app, web=failing(web, error), relevant=False, **setup)

    def test_adguard_is_never_skipped(self):
        self.check("homelab_adguard", web=ADS, **GUARD)
        self.check("homelab_adguard", web=failing(ADS, 500), **GUARD)

    def test_new_media_groups_the_episodes(self):
        new = [
            ("Show", "1", 1),
            (None, "Show", 2),
            ("Show", "2", 3),
            ("Show", "3", 8),
            *((None, f"F{i}", 4) for i in range(9)),
        ]
        found = Screen("homelab_library", web=library(*new), **JELLY).ask("items")
        self.assertEqual(
            [(x["name"], x["episode"], x["count"]) for x in found[:3]],
            [("SHOW", True, 2), ("SHOW", False, 1), ("F0", False, 1)],
        )
        self.assertEqual(len(found), 5)

    def test_data_keeps_coming_while_another_screen_is_shown(self):
        watching = {i for i in REGISTRY if i.startswith("homelab_") and Screen(i).ask("watches_focus")}
        self.assertEqual(
            watching,
            {f"homelab_{i}" for i in ("status", "disks", "anomaly", "downloads", "watching", "library", "adguard")},
        )
        for app in ("homelab_status", "homelab_disks", "homelab_backups"):
            self.assertFalse(Screen(app, takeover=False).ask("watches_focus"))


def words(screen, t=0.0):
    """Every text this screen writes."""
    with patch.object(Frame, "text", autospec=True, side_effect=Frame.text) as text:
        screen.draw(t)
    return [call.args[3] for call in text.call_args_list]


class ManyServers(unittest.TestCase):
    SCREENS = ("homelab_hosts", "homelab_disks", "homelab_backups")

    def servers(self, n):
        """n servers, the first two in their own fields. Their names only differ at the end."""
        names = [f"S{i:02}" for i in range(n)]
        files = {f"/{x}": [load(disks=[disk()], backup=NOW - DAY)] for x in names}
        first = dict(zip(("path", "path2"), files, strict=False)) | dict(zip(("title", "title2"), names, strict=False))
        return names, dict(files=files, more="\n".join(f"{x}=/{x}" for x in names[2:]), **first)

    def test_every_one_is_shown(self):
        for app, n in itertools.product(self.SCREENS, (1, 2, 3, 7, 50)):
            names, setup = self.servers(n)
            s = Screen(app, **setup)
            seen = [w for t in range(0, 5 * n, 5) for w in words(s, t) if w in names]
            self.assertEqual(set(seen), set(names), (app, n))
            self.assertEqual(len(words(s, 2)), len(words(s, 0)), "a page lasts 5 seconds")

    def test_a_short_turn_hides_nobody(self):
        """The playlist gives 12 seconds, enough for two pages: the next time it goes on from there."""
        for app in self.SCREENS:
            names, setup = self.servers(7)
            s, seconds = Screen(app, **setup), dict.fromkeys(names, 0.0)
            for _ in range(4):
                for t, _ in enumerate(s.turn(12)):
                    for w in words(s, t / 2):
                        if w in names:
                            seconds[w] += 0.5
            self.assertGreaterEqual(min(seconds.values()), 5, (app, seconds))

    def test_the_shortest_turn_hides_nobody(self):
        """DeskDot accepts 3 seconds, less than a page."""
        for app in self.SCREENS:
            names, setup = self.servers(7)
            s, seen = Screen(app, **setup), set()
            for _ in range(4):
                for t, _ in enumerate(s.turn(3)):
                    seen.update(words(s, t / 2))
            self.assertLessEqual(set(names), seen, app)

    def test_wide_letters_do_not_touch(self):
        """N, M and W are wider: NUVEM and 10D need more than the 32 columns."""

        def gap(px, y, left, right):
            a, b = ((px[y : y + 5] == color).all(2).any(0).nonzero()[0] for color in (left, right))
            return b.min() - a.max() - 1

        names = ("NAS", "NUV", "MMM", "WMN", "PV1", "III", "N", "NUVEM", "MMMMM", "PVE10", "MWMW9")
        for a, b in itertools.product(names, repeat=2):  # the second one sends nothing, so it is amber
            s = Screen("homelab_hosts", files={"/a": [load()]}, path="/a", path2="/b", title=a[:3], title2=b[:3])
            self.assertGreaterEqual(gap(s.draw().px, 0, plugin.draw.BLUE, plugin.draw.AMBER), 2, (a, b))
        ages = ((None, plugin.draw.GREEN), (0, plugin.draw.GREEN), (10, plugin.draw.RED), (400, plugin.draw.RED))
        for name, (days, color), lang in itertools.product(names, ages, LANGUAGES):
            files = {"/a": [load(backup=None if days is None else NOW - days * DAY)]}  # None = there was never one
            px = Screen("homelab_backups", files=files, path="/a", title=name, lang=lang).draw().px
            self.assertGreaterEqual(
                gap(px, 10, plugin.draw.GREY, color if days is not None else plugin.draw.RED), 2, name
            )

    def test_headings_fit(self):
        class Paper:
            def text(self, x, y, text, color):
                columns.extend((x, x + measure(text) - 1))

            def text_center(self, y, text, color):
                self.text((32 - measure(text)) // 2, y, text, color)

            def vline(self, x, y, h, color):
                columns.append(x)

        names = ("NAS", "SRV", "MMM", "WMN", "PV1", "PROXMOX1", "SERVIDOR", "MMMMMMMM", "IIIIIIII")
        for name, label in itertools.product(names, ("", " CPU", " RAM", " TEMP", " DISK", " DISCO")):
            columns = []
            plugin.draw.heading(Paper(), 0, plugin.draw.with_label(name, label), (1, 1, 1))
            self.assertTrue(0 <= min(columns) and max(columns) <= 31, (name, label, columns))
            self.assertTrue(plugin.draw.with_label(name, label).endswith(label))

    def test_the_list(self):
        found = Screen("homelab_disks", more=" Média = /a b.json \n\n/var/x/nas.json\n=\nNO PATH=\n x=y=/c").ask(
            "hosts"
        )
        self.assertEqual(
            found, [("A", "data/a.json"), ("MEDIA", "/a b.json"), ("NAS", "/var/x/nas.json"), ("X=Y", "/c")]
        )
        self.assertEqual(Screen("homelab_backups", path="", more="").ask("hosts"), [])

    def test_names_that_do_not_fit(self):
        for app, cut in (("hosts", ["A", "B", "PV1", "PV2", "CL9"]), ("backups", ["A", "PVE1", "PVE2", "CLOU9"])):
            found = Screen(f"homelab_{app}", more="PVE1=c\nPVE2=d\nCloud9=e").ask("hosts")
            self.assertEqual([name for name, _ in found], cut)

    def test_what_is_wrong_comes_first(self):
        for app, bad in (("homelab_disks", {"disks": [disk(ok=False)]}), ("homelab_backups", {"backup": None})):
            names, setup = self.servers(7)
            setup["files"]["/S06"] = [load(**bad)]
            s = Screen(app, takeover=True, **setup)
            self.assertTrue(s.ask("wants_focus"))
            for _ in range(3):  # each time it is shown
                self.assertIn("S06", words(s), app)
                self.assertFalse([w for w in words(s, 5) if w == "S06"])
                list(s.turn(12))

    def test_no_page_for_what_a_server_does_not_have(self):
        """Such as the disks of a virtual machine. With one or two servers, all of them are there, as always."""
        for app, has in (("homelab_disks", {"disks": [disk()]}), ("homelab_backups", {"backup": NOW - DAY})):
            names, setup = self.servers(4)
            setup["files"] = {f"/{x}": [load(**(has if x in ("S01", "S03") else {}))] for x in names}
            s = Screen(app, **setup)
            self.assertEqual({w for t in range(0, 40, 5) for w in words(s, t) if w in names}, {"S01", "S03"}, app)
            s.app.settings.more = ""
            self.assertEqual({w for t in range(0, 40, 5) for w in words(s, t) if w in names}, {"S00", "S01"}, app)
            files = {f"/{x}": [load()] for x in names}
            self.assertTrue([w for w in words(Screen(app, **{**setup, "files": files})) if w in names], app)

    def test_anomalies_of_all_of_them(self):
        files = {p: lately(temp=91) for p in "abcde"}
        s = Screen("homelab_anomaly", files=files, more=MORE, **TWO)
        self.assertEqual({a["host"] for a in s.ask("found")}, {"NAS", "PI", "PV1", "PV2", "CLO"})
        same = Screen("homelab_hosts", more="cloud=c\nclose=d").ask("hosts")
        self.assertEqual([name for name, _ in same], ["A", "B", "CLD", "CLE"])
        self.assertEqual(len({"".join(words(s, t)) for t in range(0, 30, 6)}), 5)

    def test_what_is_kept_of_each_server_is_small(self):
        s = Screen("homelab_anomaly", files={"a": lately(minutes=300)}, **ONE)
        kept = s.providers["homelab_hostfile"].history["a"]
        self.assertLess(len(kept), 140)
        self.assertGreater(kept[-1]["_at"] - kept[0]["_at"], 3780, "an hour, and the last three minutes")

    def test_the_studio_does_not_list_fifty(self):
        _, setup = self.servers(50)
        found = Screen("homelab_hosts", **{**setup, "files": {}}).ask("status")["problem"]
        self.assertTrue(found.startswith("S00: no file; ") and found.endswith("and 45 more"), found)


class Status(unittest.TestCase):
    def monitor(self, s):
        [m] = s.ask("monitors")
        return round((s.at - m["since"]) / 60), m["exact"]

    def test_a_long_outage_keeps_its_start(self):
        s = Screen("homelab_status", web=down_for(50), **KUMA)
        self.assertEqual(self.monitor(s), (50, True))
        # hours later Kuma's list has only the outage: the start seen before is the right one
        s.later(300 * 60)
        for answer in s.web.values():
            for beats in answer.get("heartbeatList", {}).values():
                beats[:] = [{"status": DOWN, "time": "2027-01-15 12:00:00"}]
        s.later(60)
        self.assertEqual(self.monitor(s), (351, True))
        # DeskDot started in the middle of it: at least this long
        s = Screen("homelab_status", web=down_for(300), **KUMA)
        self.assertEqual(self.monitor(s), (99, False))
        s.later(3600)
        self.assertEqual(self.monitor(s), (159, False))

    def test_certificates(self):
        def same(a, b, t=0.0, **setup):
            a, b = (Screen("homelab_status", web=web, **KUMA, **setup).draw(t).px for web in (a, b))
            return (a == b).all()

        fine = certificates(60, 90)
        self.assertTrue(same(certificates(8, ""), fine))
        self.assertFalse(same(certificates(7, ""), fine))
        self.assertTrue(same(certificates(7, 0), fine, cert_days=0))
        self.assertTrue(same(certificates(9, 3), certificates(3, 60)), "the first to end comes first")
        self.assertFalse(Screen("homelab_status", web=certificates(1), **KUMA).ask("wants_focus"))


class NewVersion(unittest.TestCase):
    """Homelab Status says when these screens have a new version."""

    def status(self, answer, web=ALL_UP, **setup):
        return Screen("homelab_status", web={**web, **answer}, **KUMA, **setup)

    def told(self, s):
        """Is it on the panel? And what does the studio say?"""
        fine = Screen("homelab_status", web=s.web, updates=False, **KUMA)
        panel = [t for t in range(8) if (s.draw(t).px != fine.draw(t).px).any()]
        return panel, s.ask("status").get("new version", "")

    def times_asked(self, s):
        return s.asked.count(plugin.providers.RELEASE)

    def test_only_a_newer_one(self):
        now = tuple(map(int, plugin.VERSION.split(".")))
        for tag in (f"v{now[0]}.{now[1]}.{now[2] + 1}", f"v{now[0]}.{now[1] + 10}.0", f"{now[0] + 1}.0.0"):
            panel, studio = self.told(self.status(release(tag)))
            self.assertEqual(panel, [4, 5, 6, 7], "half of the time it still says that all is ok")
            self.assertTrue(studio.startswith(tag.strip("v")), studio)
        for tag in (f"v{plugin.VERSION}", "v1.0.0", "v0.99.99", "v9.9.9-rc1", "nightly", "", "v9.9.9/x"):
            self.assertEqual(self.told(self.status(release(tag))), ([], ""), tag)

    def test_what_is_wrong_comes_first(self):
        for web in (kuma(("A", DOWN)), kuma(("A", PENDING)), kuma(("A", MAINTENANCE)), certificates(5)):
            self.assertEqual(self.told(self.status(release("v9.9.9"), web))[0], [])
        s = self.status(release("v9.9.9"))
        self.assertFalse(s.ask("wants_focus"), "it never takes over the panel")

    def test_once_a_day(self):
        s = self.status(release("v9.9.9"))
        for _ in range(23):
            s.later(3600)
        self.assertEqual(self.times_asked(s), 1)
        s.later(3600, {**ALL_UP, **release("v9.10.0")})
        self.assertEqual(self.times_asked(s), 2)
        self.assertTrue(self.told(s)[1].startswith("9.10.0"))

    def test_turned_off_it_asks_nothing(self):
        s = self.status(release("v9.9.9"), updates=False)
        s.later(3 * DAY)
        self.assertEqual((self.times_asked(s), self.told(s)), (0, ([], "")))
        s.app.settings.updates = True
        s.ask("on_settings")
        s.later(1)
        self.assertEqual(self.times_asked(s), 1)
        s.app.settings.updates = False
        s.ask("on_settings")
        s.later(3 * DAY)
        self.assertEqual((self.times_asked(s), self.told(s)), (1, ([], "")))

    def test_without_an_answer_it_says_nothing_and_tries_again(self):
        elsewhere = moved("https://github.com/izkprt/idotmatrix-homelab/releases")[plugin.providers.RELEASE]
        for error in (200, 403, 404, 429, 500, httpx.ConnectError("no internet"), httpx.ReadTimeout("slow"), elsewhere):
            s = self.status({plugin.providers.RELEASE: error})
            self.assertEqual((self.told(s), s.ask("status")), (([], ""), {}), error)
            s.later(60)
            self.assertEqual(self.times_asked(s), 1, "not again right away")
            s.later(3600, {**ALL_UP, **release("v9.9.9")})
            self.assertTrue(self.told(s)[1])
            s.later(DAY, {**ALL_UP, plugin.providers.RELEASE: error})
            self.assertTrue(self.told(s)[1], "what it already knows stays")


class Reasons(unittest.TestCase):
    """What the studio shows under the preview when something is missing."""

    def check(self, app, problem=None, **setup):
        found = Screen(app, **setup).ask("status")
        self.assertEqual(found, {"problem": problem} if problem else {}, (app, setup.keys()))

    def test_nothing_to_say(self):
        for name, (_, app, setup) in SCENES.items():
            if name in ("clock", "clock, alone", "status", "status, one down", "internet, speed", "hosts", "disks",
                        "backups", "anomaly, none", "downloads", "downloads, idle", "adguard"):  # fmt: skip
                self.check(app, **setup)

    def test_kuma(self):
        self.check("homelab_status", "set the Uptime Kuma address")
        self.check("homelab_status", "the Uptime Kuma status page has no monitors", web=kuma(), **KUMA)
        self.check("homelab_status", "Uptime Kuma: no data yet", web=ALL_UP, silent=121, **KUMA)
        missing = "the Uptime Kuma status page has no monitor named Internet"
        self.check("homelab_internet", missing, web=ALL_UP, **KUMA)
        self.check("homelab_anomaly", missing, web=ALL_UP, files=CALM, **KUMA, **TWO)

    def test_why_a_request_failed(self):
        for error, why in (
            (404, "not found (error 404)"),
            (500, "it answered with error 500"),
            (httpx.ReadTimeout("http://me:secret@kuma"), "it did not answer in time"),
            (httpx.ConnectError("http://me:secret@kuma"), "could not connect"),
            (httpx.UnsupportedProtocol("secret"), "the address is not valid, it must start with http:// or https://"),
            (httpx.InvalidURL("secret"), "the address is not valid, it must start with http:// or https://"),
            (ValueError("secret"), "the answer is not what was expected, check the address"),
        ):
            for app in ("homelab_status", "homelab_clock"):
                self.check(app, f"Uptime Kuma: {why}", web=failing(ALL_UP, error), **KUMA)
            self.check("homelab_adguard", why, web=failing(ADS, error), **GUARD)
            self.check("homelab_downloads", why, web=failing(TORRENTS, error), **QBIT)
            speed = {**FAST, **failing(speedtest(1, 1), error)}
            self.check("homelab_internet", f"Speedtest Tracker: {why}", web=speed, **NET)
        old = {**FAST, **speedtest(1, 1, 27)}
        self.check("homelab_internet", "Speedtest Tracker: no result in the last 26 hours", web=old, **NET)

    def test_speedtest_did_not_answer_yet(self):
        s = Screen("homelab_internet", web={**FAST, **speedtest(628, 434)}, **NET)
        s.app.settings.speed_url = "http://other"
        s.ask("on_settings")
        self.assertEqual(s.ask("status"), {"problem": "Speedtest Tracker: no data yet"})

    def test_speedtest_needs_a_token_now(self):
        gone = failing(speedtest(1, 1), 410)
        problem = "Speedtest Tracker: it now needs an API token (error 410)"
        self.check("homelab_internet", problem, web={**FAST, **gone}, **NET)
        s = Screen("homelab_internet", web={**FAST, **speedtest(628, 434)}, **NET)
        s.later(60, {**FAST, **gone})
        self.assertEqual(s.ask("status"), {"problem": problem}, "it says so before the numbers get too old")
        self.assertTrue(s.ask("speed"))

        new = {**FAST, **gone, **speedtest_v1(628, 434)}
        self.check("homelab_internet", web=new, speed_key="t", **NET)
        old = Screen("homelab_internet", web={**FAST, **speedtest(628, 434)}, **NET).draw().px
        self.assertTrue((Screen("homelab_internet", web=new, speed_key="t", **NET).draw().px == old).all())
        refused = {**FAST, **failing(speedtest_v1(1, 1), 401)}
        problem = "Speedtest Tracker: access refused (error 401)"
        self.check("homelab_internet", problem, web=refused, speed_key="t", **NET)

    def test_it_goes_away(self):
        for app, web, setup in (("homelab_status", ALL_UP, KUMA), ("homelab_adguard", ADS, GUARD)):
            s = Screen(app, web=failing(web, 500), **setup)
            self.assertIn("problem", s.ask("status"))
            s.later(60, web)
            self.assertEqual(s.ask("status"), {})

    def test_keys(self):
        self.check("homelab_library", "set the address and the API key")
        self.check("homelab_library", "the API key was refused", web=failing(NEWS, 401), **JELLY)
        self.check("homelab_adguard", "set the address, the user and the password")
        self.check("homelab_adguard", "the user or the password was refused", web=failing(ADS, 403), **GUARD)

    def test_servers(self):
        self.check("homelab_host", "no file", **ONE)
        self.check("homelab_host", "set the JSON file", path="")
        self.check("homelab_hosts", "PI: no file", files={"a": [load()]}, **TWO)
        self.check("homelab_hosts", "NAS: no news for 8 min; PI: no news for 8 min", files=CALM, silent=500, **TWO)
        self.check("homelab_host", "no news for 3 h", files=CALM, silent=3 * 3600 + 5, **ONE)
        self.check("homelab_host", "no news for 2 days", files=CALM, silent=2 * DAY + 5, **ONE)
        disks = "A: it sends no disks, see Disk health in the README"
        self.check("homelab_disks", disks, files={"a": [load()]}, **ONE)
        backups = "A: it does not say when the last backup was, see Backups in the README"
        self.check("homelab_backups", backups, files={"a": [load()]}, **ONE)
        self.check("homelab_backups", files={"a": [load(backup=None)]}, **ONE)


class Settings(unittest.TestCase):
    def test_new_address_drops_the_old_data(self):
        for app, web, setup in (("homelab_downloads", TORRENTS, QBIT), ("homelab_watching", MOVIE, JELLY)):
            s = Screen(app, web=web, **setup)
            provider = s.providers[s.app.uses[0]]
            s.ask("on_settings")
            self.assertTrue(provider.value["items"], "same settings: nothing to drop")
            s.app.settings.url = "http://other"
            s.ask("on_settings")
            self.assertIsNone(provider.value)

    def test_the_key_only_travels_in_the_header(self):
        fields = {"homelab_adguard": "password", "homelab_internet": "speed_key"}
        for app, setup, header in (
            ("homelab_downloads", QBIT, "Bearer secret"),
            ("homelab_watching", JELLY, 'MediaBrowser Token="secret"'),
            ("homelab_library", JELLY, 'MediaBrowser Token="secret"'),
            ("homelab_adguard", GUARD, "Basic bWU6c2VjcmV0"),
            ("homelab_internet", {"speed_url": "http://speed"}, "Bearer secret"),
        ):
            sent = []

            async def get(url, headers, sent=sent):
                sent.append((url, headers))
                raise TimeoutError

            with patch.object(Screen, "_get", staticmethod(get)), self.assertRaises(TimeoutError):
                Screen(app, **{**setup, fields.get(app, "key"): "secret"})
            [(url, headers)] = sent
            self.assertNotIn("secret", url)
            self.assertEqual(headers["Authorization"], header)

    def test_a_wrong_password_is_not_insisted_on(self):
        for web, wait in ((ADS, 60), (failing(ADS, 401), 3600), (failing(ADS, 500), 60)):
            s = Screen("homelab_adguard", web=web, **GUARD)
            self.assertEqual(s.providers["homelab_adguard"].next_interval(), wait)

    def test_one_language_for_all_screens(self):
        def words(name, lang, main):
            s = Screen(name, lang=lang)
            saved = {"homelab_status": {"lang": main} if main else {}}
            s.app.ctx._engine = SimpleNamespace(base_settings=lambda app: saved.get(app, {}))
            return language(s.app)

        for name in (i for i in REGISTRY if i.startswith("homelab_") and i != "homelab_status"):
            self.assertEqual(REGISTRY[name].Settings().lang, "auto", name)
            for lang, main, found in (
                ("auto", "pt", "pt"),
                ("auto", "en", "en"),
                ("auto", None, "en"),
                ("auto", "xx", "en"),
                ("en", "pt", "en"),
                ("pt", "en", "pt"),
            ):
                self.assertEqual(words(name, lang, main), found, (name, lang, main))
            self.assertEqual(language(Screen(name).app), "en", "a bare preview")
        self.assertEqual(REGISTRY["homelab_status"].Settings().lang, "en")

    def test_secrets_are_masked(self):
        for name in (i for i in REGISTRY if i.startswith("homelab_")):
            for field, schema in REGISTRY[name].Settings.model_json_schema()["properties"].items():
                self.assertEqual(
                    schema.get("format") == "password", field in ("key", "password", "speed_key"), (name, field)
                )

    def test_bare_preview(self):
        """DeskDot draws its library without our providers."""
        for name in (i for i in REGISTRY if i.startswith("homelab_")):
            s = Screen(name)
            s.providers.clear()
            s.app.on_start()
            s.draw()


if __name__ == "__main__":
    unittest.main()
