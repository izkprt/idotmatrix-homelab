"""The guides say what is true: the files, links, screens and commands in them exist, in both languages."""

import re
import unittest
from types import SimpleNamespace

import numpy as np
from PIL import Image

from deskdot import providers as deskdot_providers
from deskdot.engine.app import REGISTRY
from deskdot.gfx import Frame
from plugin import ROOT, VERSION
from scenes import DOCS, LANGUAGES, docs_picture

GUIDES = ("README.md", "README.pt-BR.md", "CONTRIBUTING.md")
SCREENS = {cls.name for name, cls in REGISTRY.items() if name.startswith("homelab_")}


def text(name):
    return (ROOT / name).read_text()


def anchor(title):
    """The address GitHub gives to a heading."""
    return re.sub(r"[^\w\- ]", "", title.strip().lower()).replace(" ", "-")


class Guides(unittest.TestCase):
    def test_links_inside_the_project(self):
        anchors = {g: {anchor(t) for t in re.findall(r"^#+ (.+)$", text(g), re.M)} for g in GUIDES}
        for guide in GUIDES:
            for link in re.findall(r"\]\((?!https?:)([^)]+)\)", text(guide)):
                file, _, title = link.partition("#")
                with self.subTest(guide, link=link):
                    self.assertTrue((ROOT / (file or guide)).exists())
                    if title:
                        self.assertIn(title, anchors[file or guide])

    def test_both_languages_say_the_same(self):
        for what, find in {
            "links": r"https?://(?!127)[^\s)`'\"]+",
            "headings": r"(?m)^(#+) ",
            "code": r"```(\w+)",
            "steps": r"(?m)^ *(\d)\. ",
            "files": r"/(?:etc|usr|var|opt)/[\w./-]+[\w]",
        }.items():
            en, pt = (sorted(re.findall(find, text(g).replace("NOME", "NAME"))) for g in GUIDES[:2])
            with self.subTest(what):
                self.assertEqual(en, pt)

    def test_files_and_screens_exist(self):
        for guide in GUIDES:
            for file in re.findall(r"`((?:scripts|systemd|tests|docs|plugins)/[\w./-]*)`", text(guide)):
                with self.subTest(guide, file=file):
                    self.assertTrue(list(ROOT.glob(f"{file.rstrip('/')}*")))
            for name in re.findall(r"(?:\*\*|\| )(Homelab [A-Z][^*|]*?)(?:\*\*| \|)", text(guide).replace("\n", " ")):
                with self.subTest(guide, screen=name):
                    self.assertIn(name, SCREENS)
        for guide in GUIDES[:2]:
            table = re.findall(r"(?m)^\| (Homelab [^|]+?) \|", text(guide))
            self.assertEqual(sorted(table), sorted(SCREENS), guide)

    def test_settings_named_in_the_guide_exist(self):
        titles = {f.title for name in REGISTRY if name.startswith("homelab_")
                  for f in REGISTRY[name].Settings.model_fields.values()}  # fmt: skip
        for title in (
            "Server name",
            "Hold the panel for",
            "Tell when these screens have a new version",
            "More servers",
        ):
            for guide in GUIDES[:2]:
                self.assertIn(f"**{title}**", text(guide))
            self.assertTrue([t for t in titles if t and t.startswith(title)], title)

    def test_how_often_each_source_is_read(self):
        sources = {
            "Uptime Kuma": ["homelab_kuma"],
            "Your servers|Seus servidores": ["homelab_hostfile"],
            "qBittorrent": ["homelab_qbittorrent"],
            "Jellyfin": ["homelab_jellyfin", "homelab_library"],
            "AdGuard Home": ["homelab_adguard"],
            "Speedtest Tracker": ["homelab_speed"],
            "Open-Meteo": ["weather"],
        }
        every = {p.name: p.interval for p in deskdot_providers.ALL}
        for guide in GUIDES[:2]:
            for source, names in sources.items():
                told = re.search(rf"(?m)^\| (?:{source}) \| .* \| ([^|]+) \|$", text(guide))[1]
                seconds = [int(n) * {"s": 1, "min": 60}[unit] for n, unit in re.findall(r"(\d+) (s|min)\b", told)]
                self.assertEqual(seconds, [every[name] for name in names], (guide, source))

    def test_the_version_of_deskdot(self):
        """The one in the guide is the one that the tests use."""
        used = set(re.findall(r"v(3\.\d+\.\d+)", text("CONTRIBUTING.md") + text(".github/workflows/tests.yml")))
        for guide in GUIDES[:2]:
            self.assertEqual(used, set(re.findall(r"3\.\d+\.\d+(?= )", text(guide))))

    def test_the_example_screen_works(self):
        code = re.search(r"```python\n(.*?)```", text("CONTRIBUTING.md"), re.S)[1]
        before = set(REGISTRY)
        self.addCleanup(lambda: [REGISTRY.pop(name) for name in set(REGISTRY) - before])
        exec(compile(code, "CONTRIBUTING.md", "exec"), {"__name__": "example"})  # noqa: S102
        (mine,) = set(REGISTRY) - before
        cls = REGISTRY[mine]
        ctx = SimpleNamespace(provider=lambda _: None, shared=lambda key, make: make({}, None))
        frame = Frame()
        cls(ctx, cls.Settings()).render(frame, 0.0)
        self.assertTrue(frame.px.any())


class Installer(unittest.TestCase):
    def test_commands_in_the_guides(self):
        script = text("install.sh")
        known = set(re.findall(r"^    (\w+)\) \w+", script.split("\nmain() {")[1], re.M))
        self.assertEqual(known, {"server", "check", "undo", "allow", "remove"})
        for guide in GUIDES[:2]:
            used = set(re.findall(r"install\.sh \| sudo sh -s (\w+)|\| sudo sh -s (\w+)", text(guide)))
            self.assertEqual({a or b for a, b in used}, {"server", "check", "undo", "remove"}, guide)

    def test_the_screens_and_the_installer_are_the_same_version(self):
        self.assertIn(f"\nVERSION=v{VERSION} ", text("install.sh"))

    def test_every_downloaded_file_is_in_the_project(self):
        script = text("install.sh")
        self.assertRegex(script, r"(?m)^VERSION=v\d+\.\d+\.\d+ ")
        for file in re.findall(r"^ +get (scripts/\S+) ", script, re.M):
            self.assertTrue((ROOT / file).exists(), file)


class Pictures(unittest.TestCase):
    def test_same_as_the_screens(self):
        for lang, name in LANGUAGES.items():
            saved = np.asarray(Image.open(DOCS / name).convert("RGB"))
            self.assertTrue(np.array_equal(saved, np.asarray(docs_picture(lang))), f"{name}: run tests/scenes.py")


if __name__ == "__main__":
    unittest.main()
