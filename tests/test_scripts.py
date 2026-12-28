"""The shell scripts, run on a made-up machine: a folder with its own /sys, /proc and /run, and fake disk tools."""

import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from plugin import ROOT, draw, rules

SMART = "SMART overall-health self-assessment test result: PASSED\n"
CLEAN = {"ok": True, "life": None, "bad": 0, "new": 0, "spin": 0, "events": 0, "pending": 0, "offline": 0}


def attribute(number, name, value=100, raw=0):
    return f"{number:3} {name} 0x0033 {value:03} 100 000 Pre-fail Always - {raw}\n"


@unittest.skipUnless(sys.platform == "linux", "the scripts are for Linux")
class Machine(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.known = self.root / "known"
        self.tool("smartctl", 'cat "$ROOT/smart/${3##*/}" 2>/dev/null')
        # `-o NAME,TYPE,TRAN` lists the disks, `-o SERIAL /dev/x` names one
        self.tool("lsblk", 'case "$2" in SERIAL) cat "$ROOT/serial/${3##*/}";; *) cat "$ROOT/lsblk";; esac')
        self.write("lsblk")
        for script in ("disk-health.sh", "host-metrics.sh", "disk-alert.sh"):
            text = (ROOT / "scripts" / script).read_text()
            for real in ("/sys/", "/proc/", "/run/", "/etc/"):
                text = text.replace(real, f"{self.root}{real}")
            self.write(script, text).chmod(0o755)

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def tool(self, name, script):
        self.write(f"bin/{name}", f"#!/bin/sh\n{script}\n").chmod(0o755)

    def start(self, name, *args):
        env = {**os.environ, "ROOT": str(self.root), "PATH": f"{self.root}/bin:{os.environ['PATH']}"}
        return subprocess.run(["sh", self.root / name, *args], env=env, capture_output=True, text=True, timeout=30)

    def run_script(self, name, *args):
        done = self.start(name, *args)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return json.loads(done.stdout)


class DiskHealth(Machine):
    def disks(self, **disks):
        """name=(rotational, smartctl output): what the script says about them."""
        self.write("lsblk", "".join(f"{d} disk {'nvme' if d[0] == 'n' else 'sata'}\n" for d in disks))
        for d, (rotational, smart) in disks.items():
            self.write(f"sys/block/{d}/queue/rotational", f"{rotational}\n")
            self.write(f"serial/{d}", f"S/N {d}\n")
            self.write(f"smart/{d}", smart)
        return self.run_script("disk-health.sh", str(self.known))

    def hard_drive(self, bad=0, **raw):
        numbers = {"spin": 10, "events": 196, "pending": 197, "offline": 198}
        rows = [
            attribute(5, "Reallocated_Sector_Ct", raw=bad),
            *(attribute(numbers[k], k, raw=v) for k, v in raw.items()),
        ]
        return 1, SMART + "".join(rows)

    def test_no_disks(self):
        self.assertEqual(self.disks(), [])

    def test_hard_drive(self):
        found = self.disks(sda=self.hard_drive(6, spin=10, events=1, pending=2, offline=3))
        self.assertEqual(
            found, [{"type": "HD", **CLEAN, "bad": 6, "spin": 10, "events": 1, "pending": 2, "offline": 3}]
        )

    def test_new_bad_sectors_count_from_the_first_time(self):
        for bad, new in ((6, 0), (6, 0), (9, 3), (10, 4), (2, 0)):
            [found] = self.disks(sda=self.hard_drive(bad))
            self.assertEqual((found["bad"], found["new"]), (bad, new))

    def test_failed(self):
        [found] = self.disks(sda=(1, SMART.replace("PASSED", "FAILED!")))
        self.assertIs(found["ok"], False)

    def test_life_of_each_kind_of_ssd(self):
        for rows, life in (
            ([attribute(202, "Percent_Lifetime_Remain", 88)], 88),  # Crucial, Micron
            ([attribute(233, "Media_Wearout_Indicator", 77)], 77),  # Intel
            ([attribute(177, "Wear_Leveling_Count", 97, 60)], 97),  # Samsung
            ([attribute(231, "SSD_Life_Left", 100, 95)], 95),  # Phison, Kingston
            ([attribute(231, "SSD_Life_Left", 93, 7000)], 93),
            ([attribute(231, "Temperature_Celsius", 70, 30)], None),
            ([attribute(n, "Unknown", raw=r) for n, r in ((160, 0), (161, 9), (169, 91))], 91),  # Silicon Motion
            ([attribute(5, "Reallocated_Sector_Ct")], None),
        ):
            with self.subTest(rows[-1]):
                self.assertEqual(self.disks(sda=(0, SMART + "".join(rows))), [{"type": "SSD", **CLEAN, "life": life}])

    def test_nvme(self):
        for used, errors, life, bad in ((3, "0", 97, 0), (104, "1,234", 0, 1234)):
            self.known = self.root / f"known{used}"
            smart = f"{SMART}Percentage Used:    {used}%\nMedia and Data Integrity Errors:    {errors}\n"
            self.assertEqual(self.disks(nvme0n1=(0, smart)), [{"type": "SSD", **CLEAN, "life": life, "bad": bad}])

    def test_silent_disk_is_not_remembered(self):
        self.assertEqual(self.disks(sda=(1, "")), [{"type": "HD", **CLEAN, "ok": None}])
        self.assertEqual(list(self.known.iterdir()), [])

    def test_missing_disk(self):
        self.disks(sda=self.hard_drive(), sdb=self.hard_drive())
        self.assertEqual(
            self.disks(sda=self.hard_drive()), [{"type": "HD", **CLEAN}, {"type": "HD", "ok": False, "gone": True}]
        )
        (self.known / "SNsdb").unlink()  # taken out on purpose
        self.assertEqual(self.disks(sda=self.hard_drive()), [{"type": "HD", **CLEAN}])

    def test_ignores_usb_partitions_and_the_rest(self):
        self.write("lsblk", "sdz disk usb\nsda1 part\nsr0 rom sata\nzd0 disk\nloop0 loop\n")
        self.assertEqual(self.run_script("disk-health.sh", str(self.known)), [])


class HostMetrics(Machine):
    def setUp(self):
        super().setUp()
        (self.root / "disk-health.sh").unlink()
        self.write("run/keep")
        self.write("proc/meminfo", "MemTotal: 1000 kB\nMemFree: 100 kB\nMemAvailable: 600 kB\n")
        self.write("proc/stat", "cpu  100 0 100 700 100 0 0 0 50 0\ncpu0 1 1 1 1 1 1 1 1\n")
        self.write("later", "cpu  120 0 105 770 105 0 0 0 50 0\n")  # 25 busy of 100
        self.tool("sleep", 'cp "$ROOT/later" "$ROOT/proc/stat"')
        self.tool("df", 'echo Filesystem; [ "$2" = /data ] && echo "/dev/x 100 55 45 55% /data"')

    def sensor(self, number, name, value):
        self.write(f"sys/class/hwmon/hwmon{number}/name", f"{name}\n")
        self.write(f"sys/class/hwmon/hwmon{number}/temp1_input", f"{value}\n")

    def test_numbers(self):
        self.sensor(0, "nvme", 60000)
        self.sensor(1, "coretemp", 47600)
        found = self.run_script("host-metrics.sh", "/data")
        self.assertEqual(found, {"cpu": 25, "ram": 40, "disk": 55, "temp": 48})

    def test_known_sensors(self):
        for name in ("coretemp", "k10temp", "zenpower", "cpu_thermal"):
            self.sensor(0, name, 26792)
            self.assertEqual(self.run_script("host-metrics.sh")["temp"], 27, name)

    def test_a_processor_without_a_sensor_for_the_whole_of_it(self):
        """Before 2011, Intel had one for each core, and they start at the second place."""
        self.write("sys/class/hwmon/hwmon0/name", "coretemp\n")
        self.assertIsNone(self.run_script("host-metrics.sh")["temp"])
        self.write("sys/class/hwmon/hwmon0/temp2_input", "51000\n")
        self.assertEqual(self.run_script("host-metrics.sh")["temp"], 51)

    def test_unknown_sensor_and_folder(self):
        self.sensor(0, "nvme", 60000)
        found = self.run_script("host-metrics.sh", "/nowhere")
        self.assertEqual((found["temp"], found["disk"]), (None, None))

    def test_newest_backup(self):
        self.assertNotIn("backup", self.run_script("host-metrics.sh", "/"))
        pattern = f"{self.root}/dump/*.zst"
        self.assertIsNone(self.run_script("host-metrics.sh", "/", pattern)["backup"])
        for name, at in (("a.zst", 1000), ("b.zst", 3000), ("c.zst", 2000), ("failed.log", 9000)):
            os.utime(self.write(f"dump/{name}"), (at, at))
        self.assertEqual(self.run_script("host-metrics.sh", "/", pattern)["backup"], 3000)
        self.assertEqual(self.run_script("host-metrics.sh", "/", f"{self.root}/dump/a.zst")["backup"], 1000)

    def test_disks_are_read_every_30_minutes(self):
        def disks():
            return self.run_script("host-metrics.sh").get("disks")

        def health(script):
            self.write("disk-health.sh", f"#!/bin/sh\n{script}\n").chmod(0o755)

        self.assertIsNone(disks())
        health("echo '[1]'")
        self.assertEqual(disks(), [1])
        health("echo '[2]'")
        self.assertEqual(disks(), [1])
        saved = self.root / "run" / "homelab-disks.json"
        os.utime(saved, (0, 0))
        self.assertEqual(disks(), [2])
        os.utime(saved, (0, 0))
        health("printf '[{'; exit 1")
        self.assertIsNone(disks())
        self.assertEqual(sorted(p.name for p in saved.parent.iterdir()), ["homelab-disks.json", "keep"])

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_without_root_only_the_disks_are_missing(self):
        self.write("disk-health.sh", "#!/bin/sh\necho '[1]'\n").chmod(0o755)
        run = self.root / "run"
        run.chmod(0o555)
        self.addCleanup(run.chmod, 0o755)
        found = self.run_script("host-metrics.sh", "/data")
        self.assertEqual(found, {"cpu": 25, "ram": 40, "disk": 55, "temp": None})


class DiskAlert(Machine):
    def setUp(self):
        super().setUp()
        self.write("etc/homelab-disk-alert", "http://kuma/api/push/secret?status=up&msg=OK&ping=\n")
        self.tool("sleep", 'echo "$1" >> "$ROOT/slept"')
        self.tool("curl", 'cat >> "$ROOT/curl"; for a; do echo "$a"; done >> "$ROOT/curl"; exit "${CURL:-0}"')

    def alert(self, disks, *args):
        """What the script says when disk-health.sh finds these disks."""
        self.write("disk-health.sh", f"#!/bin/sh\necho '{json.dumps(disks, separators=(',', ':'))}'\n").chmod(0o755)
        for old in ("curl", "slept"):
            (self.root / old).unlink(missing_ok=True)
        done = self.start("disk-alert.sh", *args)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        status, text = done.stdout.strip().split(" ", 1)
        sent = (self.root / "curl").read_text().splitlines()
        self.assertEqual(sent[0], 'url = "http://kuma/api/push/secret"')
        self.assertIn(f"status={status}", sent)
        self.assertIn(f"msg={text}", sent)
        self.assertNotIn("secret", "".join(sent[1:]))
        # it looks again before saying down, except in a test
        self.assertEqual((self.root / "slept").exists(), status == "down" and not args)
        return status, text

    def test_messages(self):
        hd, ssd = {"type": "HD", **CLEAN}, {"type": "SSD", **CLEAN, "life": 98}
        gone = {"type": "HD", "ok": False, "gone": True}
        self.assertEqual(self.alert([{**hd, "bad": 6, "spin": 10}, ssd]), ("up", "HD 65%; SSD 98%"))
        self.assertEqual(self.alert([{**hd, "bad": 7, "new": 1}, ssd]), ("down", "HD 93%: 1 new bad sectors"))
        self.assertEqual(self.alert([gone, {**ssd, "life": 9}]), ("down", "HD is missing; SSD 9%: worn out"))
        self.assertEqual(self.alert([{**hd, "ok": None}]), ("down", "HD does not answer"))
        self.assertEqual(self.alert([{**hd, "ok": False, "pending": 2}])[1], "HD 98%: failed SMART, 2 pending sectors")
        self.assertEqual(self.alert([]), ("down", "could not read the disks"))
        self.assertEqual(self.alert([hd], "test"), ("down", "test, ignore it"))

    def test_now_and_look(self):
        """What the installer uses. `now` does not wait to be sure, and `look` sends nothing."""
        old = [{"type": "SSD", **CLEAN, "life": 9}]
        self.assertEqual(self.alert(old, "now"), ("down", "SSD 9%: worn out"))
        self.assertNotIn("--retry", (self.root / "curl").read_text())
        for place in ("curl", "etc/homelab-disk-alert"):
            (self.root / place).unlink()
        done = self.start("disk-alert.sh", "look")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "down SSD 9%: worn out\n", ""))
        self.assertFalse((self.root / "curl").exists() or (self.root / "slept").exists())
        self.write("etc/homelab-screens/disk-alert", "http://kuma/api/push/secret\n")  # where the installer puts it
        self.assertEqual(self.alert(old, "now")[0], "down")

    def test_same_rule_as_the_panel(self):
        rnd = random.Random(1)
        few = {k: (0, 0, 0, 1, 7, 40, 600, 70000) for k in ("bad", "new", "spin", "events", "pending", "offline")}
        disks = [
            {"type": "HD", "ok": rnd.random() < 0.9, "life": None, **{k: rnd.choice(v) for k, v in few.items()}}
            for _ in range(40)
        ]
        disks += [{**d, "type": "SSD", "life": rnd.randint(0, 100)} for d in disks]
        for d in disks:
            status, text = self.alert([d])
            self.assertEqual(status == "down", rules.disk_color(d) == draw.RED, d)
            self.assertIn(f"{d['type']} {rules.disk_health(d)}%", text, d)

    def test_needs_an_address(self):
        (self.root / "etc/homelab-disk-alert").unlink()
        done = self.start("disk-alert.sh")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("homelab-disk-alert", done.stderr)

    def test_says_when_kuma_refuses(self):
        self.tool("curl", "exit 22")
        done = self.start("disk-alert.sh", "test")
        self.assertEqual((done.returncode, done.stdout), (1, ""))


if __name__ == "__main__":
    unittest.main()
