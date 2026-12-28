"""install.sh on made-up machines: a folder for each one, with fake system tools and a real DeskDot on a simulator."""

import contextlib
import io
import json
import os
import pty
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import termios
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar
from urllib.parse import unquote_plus
from urllib.request import Request, urlopen

ROOT = Path(__file__).parents[1]

SYSTEMCTL = r"""
echo "$*" >> "$BOX/systemctl"
verb=$1; shift
while case ${1:-} in -q|--now) true;; *) false;; esac; do shift; done
unit=${1:-}
case $verb in
  show) cat "$BOX/service/$3" ;;
  stop|start)
    if [ "$unit" = homelab-screens.service ]; then
      # the ExecStart of the unit, with $$ as systemd reads it
      set -a; . "$BOX/etc/homelab-screens/server.conf" 2> /dev/null; set +a
      sed -n "s/^ExecStart=.bin.sh -c '\(.*\)'$/\1/p" "$BOX/etc/systemd/system/$unit" | sed 's/\$\$/$/g' > "$BOX/run"
      exec sh "$BOX/run"
    fi
    if [ -f "$BOX/pid" ]; then
      pid=$(cat "$BOX/pid") tries=0
      kill "$pid"
      while kill -0 "$pid" 2> /dev/null; do
        # rarely, DeskDot misses the signal while it starts: systemd does not wait forever either
        tries=$((tries + 1)); [ "$tries" != 200 ] || kill -9 "$pid"
        /usr/bin/sleep 0.05
      done
      rm "$BOX/pid"
    fi
    [ "$verb" = start ] || exit 0
    cd "$BOX/app"
    exec setsid ./deskdot serve --config deskdot.toml > "$BOX/log" 2>&1 < /dev/null &
    echo $! > "$BOX/pid" ;;
  is-active) case $unit in *.timer) [ ! -f "$BOX/no-timer" ] ;; *) [ ! -f "$BOX/no-ssh" ] ;; esac ;;
  is-failed) [ -f "$BOX/failed" ] ;;
  is-enabled) false ;;
esac
"""

SSH = r"""
echo "$*" >> "$BOX/ssh"
while [ $# -gt 1 ]; do [ "$1" = -i ] && key=$2; shift; done
case $1 in
  homelab-screens@panel) ;;
  homelab-screens@localhost) OTHER=$BOX ;;
  *) echo "ssh: no such machine" >&2; exit 255 ;;
esac
line=$(grep -F "$(cut -d' ' -f2 "$key.pub")" "$OTHER/var/lib/homelab-screens/.ssh/authorized_keys" 2> /dev/null) ||
  { echo "$1: Permission denied (publickey)." >&2; exit 255; }
echo "$line" | sed 's/^restrict,command="\(.*\)" ssh-ed25519 .*/\1/' > "$BOX/command"
exec sh "$BOX/command"
"""


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, check=False).stdout


class Kuma(BaseHTTPRequestHandler):
    pushed: ClassVar[list[str]] = []

    def do_GET(self):
        if self.path.startswith("/api/push/"):
            token, _, said = self.path.removeprefix("/api/push/").partition("?")
            self.send_response(200 if token == "s3cret" else 404)
            self.end_headers()
            self.pushed.append(unquote_plus(said))
            return
        names = ["Router", "Internet"] if "home" in self.path else ["Router", "Fibre"]
        found = self.path.startswith("/api/status-page/") and "missing" not in self.path
        page = {"publicGroupList": [{"monitorList": [{"id": i, "name": n} for i, n in enumerate(names)]}]}
        self.send_response(200 if found else 404)
        self.end_headers()
        self.wfile.write(json.dumps(page).encode() if found else b"")

    def log_message(self, *_):
        pass


def reserve_port(test):
    """For DeskDot. No other test takes it while DeskDot restarts: the same number in UDP stays with this one."""
    while True:
        port = random.randrange(20000, 32768)  # from there on, Linux gives them to anyone
        mine, free = socket.socket(type=socket.SOCK_DGRAM), socket.socket()
        try:
            mine.bind(("127.0.0.1", port))
            free.bind(("127.0.0.1", port))
        except OSError:
            mine.close()
            continue
        finally:
            free.close()
        test.addCleanup(mine.close)
        return port


class Box:
    """A machine. `machine` is another one, when this is a server that sends to it."""

    def __init__(self, test, machine=None):
        folder = tempfile.TemporaryDirectory()
        test.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.env = {
            "PATH": f"{self.root}/bin:{os.environ['PATH']}",
            "HOME": str(self.root),
            "BOX": str(self.root),
            "OTHER": str(machine.root if machine else self.root),
            "PYTHONDONTWRITEBYTECODE": "1",
            "HOMELAB_WAIT": "0",
        }
        for name in ("etc/systemd/system", "var/lib", "usr/local/lib", "service"):
            (self.root / name).mkdir(parents=True)
        self.write("service/LoadState", "not-found\n")
        self.tool("systemctl", SYSTEMCTL)
        self.tool("ssh", SSH)
        self.tool("id", 'case $1 in -u) echo "${ROOT_ID:-0}";; *) [ -f "$BOX/account" ];; esac')
        self.tool("useradd", 'echo "$*" > "$BOX/account"')
        self.tool("usermod", ":")
        # the first try fails, while its last login ends
        self.tool("userdel", 'if [ -f "$BOX/ended" ]; then rm "$BOX/account"; else touch "$BOX/ended"; exit 8; fi')
        self.tool("runuser", 'echo "$2" >> "$BOX/runuser"; shift 3; exec "$@"')
        self.tool("chown", 'echo "$*" >> "$BOX/chown"')
        self.tool("sleep", "/usr/bin/sleep 0.05")
        self.tool("sshd", 'cat "$BOX/sshd" 2> /dev/null')
        self.tool("uname", "echo PVE.lan")
        self.tool("systemd-detect-virt", '[ ! -f "$BOX/real" ]')
        self.tool("lsblk", 'echo "sda disk $(cat "$BOX/bus" 2> /dev/null || echo sata)"')
        # a copy of the project, or only the installer with the files of the release
        for part in ("plugins", "scripts"):
            shutil.copytree(ROOT / part, self.root / "copy" / part, ignore=shutil.ignore_patterns("__pycache__"))
        script = (ROOT / "install.sh").read_text()
        for real in ("/etc/", "/usr/local/lib/", "/var/lib/"):
            script = re.sub(rf"(?<![\w}}]){real}", f"{self.root}{real}", script)
        for file, folder in (("plugins/homelab_screens/check.py", "/var/lib/"), ("scripts/disk-alert.sh", "/etc/")):
            path = self.root / "copy" / file
            path.write_text(re.sub(rf'(?<=[ "]){folder}', f"{self.root}{folder}", path.read_text()))
        self.write("copy/install.sh", script)
        self.write("alone/install.sh", script)
        self.write("copy/scripts/host-metrics.sh", 'echo "{\\"cpu\\":1,\\"disk\\":\\"$1\\",\\"backup\\":\\"$2\\"}"\n')

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def read(self, name):
        return (self.root / name).read_text()

    def tool(self, name, script):
        self.write(f"bin/{name}", f"#!/bin/sh\n{script}\n").chmod(0o755)

    def files(self, name):
        return sorted(str(p.relative_to(self.root / name)) for p in (self.root / name).rglob("*") if p.is_file())

    def install(self, *args, path="copy/install.sh", **answers):
        env = {**self.env, **{k if k.isupper() else f"HOMELAB_{k.upper()}": v for k, v in answers.items()}}
        return subprocess.run(
            ["sh", self.root / path, *args],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=90,
            start_new_session=True,  # no terminal to ask in
        )

    def with_deskdot(self, test, settings=None):
        """DeskDot as a service, on a simulated panel."""
        self.port = reserve_port(test)
        app = self.root / "app"
        (app / "plugins").mkdir(parents=True)
        self.write("app/plugins/other.py")
        self.write(
            "app/deskdot.toml", f'device = "sim"\nhost = "127.0.0.1"\nlan_handover = false\nport = {self.port}\n'
        )
        # GitHub only answers 60 questions an hour to each home, and every DeskDot asks about its own updates
        self.write("app/data/state.json", json.dumps({"apps": settings or {}, "updates": {"auto_check": False}}))
        self.write("app/deskdot", f'#!/bin/sh\nexec "{sys.executable}" -W ignore -m deskdot "$@"\n').chmod(0o755)
        self.write("app/python", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n').chmod(0o755)
        self.write("service/LoadState", "loaded\n")
        self.write("service/User", "someone\n")
        self.write("service/WorkingDirectory", f"{app}\n")
        run = f"{app}/deskdot serve --config {app}/deskdot.toml"
        self.write("service/ExecStart", f"{{ path={app}/deskdot ; argv[]={run} ; ignore_errors=no ; pid=1 }}\n")
        self.start_deskdot()
        test.addCleanup(self.stop)
        return self

    def put_screens(self, test, tag):
        """The screens of another version, in place of the ones that are there."""
        files = git("archive", f"{tag}:plugins")
        if not files:
            test.skipTest("a copy without the tags")
        plugins = self.root / "app/plugins"
        for old in plugins.iterdir():
            shutil.rmtree(old) if old.is_dir() else old.unlink()
        with tarfile.open(fileobj=io.BytesIO(files)) as archive:
            archive.extractall(plugins, filter="data")

    def start_deskdot(self):
        subprocess.run([self.root / "bin" / "systemctl", "start", "deskdot"], env=self.env, check=True)
        for _ in range(100):
            with socket.socket() as answers:
                if answers.connect_ex(("127.0.0.1", self.port)) == 0:
                    break
            time.sleep(0.1)

    def stop_deskdot(self):
        subprocess.run([self.root / "bin" / "systemctl", "stop", "deskdot"], env=self.env, check=True)

    def stop(self):
        if (self.root / "pid").exists():
            os.kill(int(self.read("pid")), signal.SIGKILL)

    def api(self, path, data=None):
        body = None if data is None else json.dumps(data).encode()
        method = "GET" if data is None else "PATCH"
        request = Request(
            f"http://127.0.0.1:{self.port}/api/{path}", body, {"Content-Type": "application/json"}, method=method
        )
        return json.load(urlopen(request, timeout=10))

    def screens(self):
        return {k[8:]: v for k, v in self.api("state")["apps"].items() if k.startswith("homelab_")}


@unittest.skipUnless(sys.platform == "linux", "the installer is for Linux")
class Install(unittest.TestCase):
    maxDiff = None

    def worked(self, done):
        self.assertEqual(done.returncode, 0, done.stdout)
        return done.stdout

    def failed(self, done):
        self.assertEqual(done.returncode, 1, done.stdout)
        return done.stdout

    def in_a_terminal(self, box, *args, **env):
        terminal, inside = pty.openpty()
        # Ctrl+C is off when the tests run in the background
        command = ["env", "--default-signal=INT", "setsid", "--ctty", "sh", box.root / "copy" / "install.sh", *args]
        child = subprocess.Popen(command, env={**box.env, **env}, stdin=inside, stdout=inside, stderr=inside)
        os.close(inside)
        return child, terminal

    def typed(self, box, args, answers, code=0):
        """The same in a terminal: [(question, answer or None)]. Returns all that showed up in it."""
        child, terminal = self.in_a_terminal(box, *args)
        said = before = ""
        for question, answer in answers:
            while question not in said:
                try:
                    said += os.read(terminal, 4096).decode(errors="ignore")
                except OSError:
                    self.fail(f"{question} did not show up in: {said}")
            seen, said = said.split(question, 1)
            before += seen + question
            if answer is not None:
                time.sleep(0.1)  # a person does not type before the question
                os.write(terminal, answer.encode() if answer == "\x03" else f"{answer}\n".encode())
        with open(terminal, "rb", buffering=0) as rest:
            with contextlib.suppress(OSError):  # it ended
                while more := rest.read(4096):
                    said += more.decode(errors="ignore")
            self.assertTrue(termios.tcgetattr(rest)[3] & termios.ECHO, "the terminal no longer shows what is typed")
        self.assertEqual(child.wait(), code, before + said)
        return before + said

    def kuma(self):
        server = HTTPServer(("127.0.0.1", 0), Kuma)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return f"127.0.0.1:{server.server_port}"


class OnTheDeskDotMachine(Install):
    def test_refuses_what_it_cannot_do(self):
        box = Box(self)
        self.assertIn("as root", self.failed(box.install(ROOT_ID="1000")))
        self.assertIn("docs/DEPLOY.md", self.failed(box.install(lang="en")))
        self.assertIn("docs/DEPLOY.md", self.failed(box.install("allow", "pve", "ssh-ed25519 " + "A" * 68)))
        self.assertIn("installed nothing", self.failed(box.install("remove")))
        self.assertIn("no server called", self.failed(box.install("remove", "pve")))
        self.assertIn("install.sh [server", self.failed(box.install("whatever")))
        self.assertIn("serviço", self.failed(box.install(lang="pt")))
        self.assertEqual(box.files("etc") + box.files("var") + box.files("usr"), [])

    def test_installs_updates_and_removes(self):
        box, kuma = Box(self).with_deskdot(self), self.kuma()
        said = self.worked(box.install(lang="pt", kuma=f"{kuma}/status/home/"))
        self.assertIn("instaladas", said)
        self.assertEqual(set(box.read("runuser").split()), {"someone"})
        self.assertIn(f"-R --reference={box.root}/app/plugins", box.read("chown"))
        now = box.screens()
        self.assertEqual(now["status"]["lang"], "pt")
        for screen in ("status", "internet", "clock", "anomaly"):
            self.assertEqual((now[screen]["url"], now[screen]["slug"]), (f"http://{kuma}", "home"), screen)
        self.assertEqual(now["internet"]["monitor"], "Internet")

        # what was chosen in the studio stays, and nothing restarts when there is nothing new
        box.api("apps/homelab_status/settings", {"lang": "en", "slug": "mine"})
        pid = box.read("pid")
        self.assertIn("já são", self.worked(box.install(kuma="http://other")))
        self.assertEqual((box.screens()["status"]["slug"], box.screens()["status"]["lang"]), ("mine", "en"))
        self.assertEqual(box.read("pid"), pid)

        # an older version goes to the previous folder, with everything of the new one in its place
        old = box.root / "app/plugins/homelab_screens"
        box.write("app/plugins/homelab_screens/old.py", "# old\n")
        self.worked(box.install())
        self.assertNotEqual(box.read("pid"), pid)
        self.assertFalse((old / "old.py").exists())
        self.assertEqual(box.read("var/lib/homelab-screens/previous/homelab_screens/old.py"), "# old\n")
        self.assertEqual(box.screens()["status"]["slug"], "mine")

        self.assertIn("Nada foi mudado", self.failed(box.install("remove")))
        self.assertIn("removidas", self.worked(box.install("remove", yes="s")))
        self.assertEqual(box.files("app/plugins"), ["other.py"])
        self.assertEqual(box.files("etc") + box.files("var") + box.files("usr"), [])

    def test_a_version_that_does_not_load_changes_nothing(self):
        box = Box(self).with_deskdot(self)
        box.write("copy/plugins/homelab.py", "import nothing_like_this\n")
        self.assertIn("Nothing was changed", self.failed(box.install()))
        self.assertEqual(box.files("app/plugins"), ["other.py"])
        self.assertEqual(box.read("systemctl").count("st"), 1)  # only the start of this test

    def test_a_version_that_fails_later_is_undone(self):
        box = Box(self).with_deskdot(self)
        broken = "import sys\nif 'serve' in sys.argv:\n    raise RuntimeError\n"
        good = box.read("copy/plugins/homelab.py")
        box.write("copy/plugins/homelab.py", broken + good)
        # with nothing before it, over an old version of only one file, and then over one that works
        self.assertIn("as it was before", self.failed(box.install()))
        self.assertEqual(box.files("app/plugins"), ["other.py"])
        box.write("app/plugins/homelab.py", "# old\n")
        said = self.failed(box.install())
        self.assertNotIn("cannot", said)
        self.assertEqual(
            (box.files("app/plugins"), box.read("app/plugins/homelab.py")), (["homelab.py", "other.py"], "# old\n")
        )
        box.write("copy/plugins/homelab.py", good)
        self.worked(box.install())
        box.write("copy/plugins/homelab.py", broken + good)
        self.assertIn("as it was before", self.failed(box.install()))
        self.assertEqual(box.read("app/plugins/homelab.py"), good)
        self.assertIn("status", box.screens())

    def test_updates_from_every_version(self):
        tags = shutil.which("git") and git("tag", "--list", "v*").decode().split()
        if not tags:
            self.skipTest("a copy without the tags")
        box = Box(self).with_deskdot(self, {"homelab_status": {"url": "http://mine", "slug": "mine", "hold": 7}})
        for tag in tags:
            with self.subTest(tag):
                box.stop_deskdot()
                box.put_screens(self, tag)
                before = box.files("app/plugins")
                self.assertIn("installed", self.worked(box.install(lang="en")))
                self.assertEqual(box.files("var/lib/homelab-screens/previous"), before)
                now = box.screens()
                self.assertEqual(len(now), 13)
                self.assertEqual({k: now["status"][k] for k in ("url", "slug", "hold")},
                                 {"url": "http://mine", "slug": "mine", "hold": 7})  # fmt: skip

    def test_goes_back_and_forth(self):
        box = Box(self).with_deskdot(self)
        self.assertIn("no previous version", self.failed(box.install("undo", lang="en")))
        self.assertEqual(box.files("app/plugins"), ["other.py"])
        self.worked(box.install(lang="en"))
        self.assertIn("no previous version", self.failed(box.install("undo")))
        self.assertIn("status", box.screens())
        box.stop_deskdot()
        box.put_screens(self, "v1.5.1")
        box.write("etc/homelab-screens/panel.conf", "LANGUAGE=en\nVERSION=v1.5.1\n")  # as its installer left it
        box.start_deskdot()
        old = {f: box.read(f"app/plugins/{f}") for f in box.files("app/plugins")}
        self.assertIn("undo", self.worked(box.install()))
        new = {f: box.read(f"app/plugins/{f}") for f in box.files("app/plugins")}
        self.assertNotEqual(old, new)
        box.api("apps/homelab_disks/settings", {"more": "NAS=/nas.json", "title": "MINE"})
        version = re.search(r"^VERSION=(v\S+)", (ROOT / "install.sh").read_text(), re.M)[1]
        for files, now in ((old, "v1.5.1"), (new, version), (old, "v1.5.1")):
            self.assertIn(f"Back to the screens of {now}", self.worked(box.install("undo")))
            self.assertEqual({f: box.read(f"app/plugins/{f}") for f in box.files("app/plugins")}, files)
            self.assertIn(f"VERSION={now}\n", box.read("etc/homelab-screens/panel.conf"))
            self.assertEqual({k: box.screens()["disks"][k] for k in ("more", "title")},
                             {"more": "NAS=/nas.json", "title": "MINE"})  # fmt: skip
        self.assertIn("installed", self.worked(box.install()))  # and an update still works
        self.assertEqual({f: box.read(f"app/plugins/{f}") for f in box.files("app/plugins")}, new)
        self.worked(box.install("remove", yes="y"))
        self.assertEqual(box.files("etc") + box.files("var"), [])

    def test_a_previous_version_that_fails_is_not_kept(self):
        box = Box(self).with_deskdot(self)
        self.worked(box.install(lang="en"))
        good = box.read("app/plugins/homelab.py")
        box.write(
            "var/lib/homelab-screens/previous/homelab.py", "import sys\nif 'serve' in sys.argv:\n    raise OSError\n"
        )
        self.assertIn("as it was before", self.failed(box.install("undo")))
        self.assertFalse((box.root / "var/lib/homelab-screens/now").exists())
        self.assertEqual(box.read("app/plugins/homelab.py"), good)
        self.assertIn("status", box.screens())

    def test_a_failed_update_keeps_the_previous_version(self):
        box = Box(self).with_deskdot(self)
        good = box.read("copy/plugins/homelab.py")
        self.worked(box.install(lang="en"))
        box.write("copy/plugins/homelab.py", f"{good}# 2\n")
        self.worked(box.install())
        box.write("copy/plugins/homelab.py", "import sys\nif 'serve' in sys.argv:\n    raise OSError\n" + good)
        self.failed(box.install())
        self.worked(box.install("undo"))
        self.assertEqual(box.read("app/plugins/homelab.py"), good)

    def interrupted(self, how, steps, *args):
        """Something happens at each copy, stop and start: DeskDot must be running with the screens it had."""
        box = Box(self).with_deskdot(self)
        self.worked(box.install(lang="en"))
        box.write("copy/plugins/homelab.py", box.read("copy/plugins/homelab.py") + "# new\n")
        if args:  # going back needs a previous one
            self.worked(box.install())
        good = {f: box.read(f"app/plugins/{f}") for f in box.files("app/plugins")}
        (box.root / "bin/systemctl").rename(box.root / "bin/systemctl.real")
        for tool, real in (("cp", "/usr/bin/cp"), ("systemctl", f"{box.root}/bin/systemctl.real")):
            box.tool(
                tool,
                f'''
case $1 in show|is-active) exec {real} "$@";; esac
n=$(($(cat "$BOX/step") - 1)); echo $n > "$BOX/step"
[ $n != 0 ] || {{ {how}; }}
exec {real} "$@"''',
            )
        for step in range(1, steps + 1):
            with self.subTest(step=step):
                box.write("step", f"{step}\n")
                self.failed(box.install(*args))
                self.assertEqual({f: box.read(f"app/plugins/{f}") for f in box.files("app/plugins")}, good)
                self.assertIn("status", box.screens())
        box.write("step", "99\n")
        self.worked(box.install(*args))
        self.assertNotEqual(box.read("app/plugins/homelab.py"), good["homelab.py"])

    FULL = 'case $0 in */cp) echo "cp: No space left on device" >&2; esac; exit 1'

    def test_stopped_at_any_step(self):
        self.interrupted("kill -TERM $PPID", 7)

    def test_full_disk_at_any_step(self):
        self.interrupted(self.FULL, 7)

    def test_going_back_stopped_at_any_step(self):
        self.interrupted("kill -TERM $PPID", 6, "undo")

    def test_going_back_with_a_full_disk_at_any_step(self):
        self.interrupted(self.FULL, 6, "undo")

    def test_the_connection_is_lost(self):
        """The terminal goes away with DeskDot stopped: the messages have nowhere to go, but DeskDot must come back."""
        box = Box(self).with_deskdot(self)
        self.worked(box.install(lang="en"))
        good = box.read("app/plugins/homelab.py")
        (box.root / "tmp").mkdir()
        box.env["TMPDIR"] = f"{box.root}/tmp"
        real = f"{box.root}/bin/systemctl.real"
        (box.root / "bin/systemctl").rename(real)
        box.tool(
            "systemctl",
            f"""{real} "$@" || exit
[ "$1" != "$(cat "$BOX/at")" ] || {{ echo > "$BOX/at"; touch "$BOX/now"; while [ -f "$BOX/now" ]; do :; done; }}""",
        )

        def lose_it(at, *args):
            box.write("at", at)
            child, terminal = self.in_a_terminal(box, *args, HOMELAB_YES="y")
            while not (box.root / "now").exists():
                time.sleep(0.02)
            os.close(terminal)
            time.sleep(0.1)
            (box.root / "now").unlink()
            child.wait()

        for at in ("stop", "start"):
            with self.subTest(at):
                box.write("copy/plugins/homelab.py", f"{good}# {at}\n")
                lose_it(at)
                self.assertIn("status", box.screens())
                self.assertEqual(box.read("app/plugins/homelab.py"), good)
                self.assertEqual(list((box.root / "tmp").iterdir()), [])
        box.write("copy/plugins/homelab.py", f"{good}# another\n")
        self.worked(box.install())
        for at in ("stop", "start"):
            with self.subTest(f"undo, {at}"):
                lose_it(at, "undo")
                self.assertIn("status", box.screens())
                self.assertEqual(box.read("app/plugins/homelab.py"), f"{good}# another\n")
        self.worked(box.install("undo"))
        self.assertEqual(box.read("app/plugins/homelab.py"), good)
        # the same when what reads its messages ends first, as in `| head -1`
        subprocess.run(f"sh {box.root}/copy/install.sh | true", shell=True, env=box.env, check=True)
        self.assertEqual(list((box.root / "tmp").iterdir()), [])
        self.worked(box.install())
        self.assertIn("status", box.screens())
        lose_it("stop", "remove")
        for _ in range(50):  # nothing waits for DeskDot to start here
            with contextlib.suppress(OSError):
                self.assertEqual(box.screens(), {})
                break
            time.sleep(0.1)
        else:
            self.fail("DeskDot did not come back")
        self.assertEqual(box.files("app/plugins"), ["other.py"])

    def test_works_again_after_a_power_cut(self):
        box = Box(self).with_deskdot(self)
        self.worked(box.install(lang="en"))
        # DeskDot stopped, and only half of the files copied
        box.stop_deskdot()
        (box.root / "app/plugins/homelab.py").unlink()
        (box.root / "app/plugins/homelab_screens/rules.py").unlink()
        self.worked(box.install())
        self.assertIn("status", box.screens())

    def test_downloads_its_own_version(self):
        box = Box(self).with_deskdot(self)
        box.tool("curl", 'for a; do case $a in https:*) echo "$a" >> "$BOX/curl"; from=${a##*/};; esac; done\n'
                 'while [ "$1" != -o ]; do shift; done; cp "$BOX/release/$from" "$2"')  # fmt: skip
        said = self.failed(box.install(path="alone/install.sh"))
        self.assertIn("Could not download homelab.zip", said)
        (box.root / "release").mkdir()
        shutil.make_archive(str(box.root / "release" / "homelab"), "zip", box.root / "copy" / "plugins")
        self.worked(box.install(path="alone/install.sh"))
        self.assertIn("status", box.screens())
        version = re.search(r"^VERSION=(v\S+)", (ROOT / "install.sh").read_text(), re.M)[1]
        self.assertTrue(box.read("curl").strip().endswith(f"/releases/download/{version}/homelab.zip"))

    def test_asks_in_a_terminal(self):
        box, kuma = Box(self).with_deskdot(self), self.kuma()
        answers = [
            ("Language", "pt"),
            ("Uptime Kuma", f"{kuma}/status/missing"),
            ("Ela é pública", None),
            ("Uptime Kuma", f"{kuma}"),
            ("  Fibre", None),
            ("Qual deles", "fibre"),
            ("Pronto", None),
        ]
        self.typed(box, [], answers)
        now = box.screens()
        self.assertEqual((now["status"]["slug"], now["internet"]["monitor"]), ("default", "Fibre"))


class Check(Install):
    """It says what is wrong, and shows nothing that cannot go to a bug report."""

    SECRET = "s3cret"
    NUMBERS = '{"cpu":12,"ram":40,"disk":55,"temp":null,"backup":1700000000,"disks":[{"type":"HD","ok":true}]}'

    def right(self, box):
        said = self.worked(box.install("check"))
        self.assertNotIn("!", said)
        self.assertIn("All is well", said)
        return said

    def wrong(self, box, *told, **answers):
        said = self.failed(box.install("check", **answers))
        lines = [line for line in said.splitlines() if line.startswith("! ")]
        self.assertEqual(len(lines), len(told), said)
        for line, words in zip(lines, told, strict=True):
            self.assertIn(words, line)
        for private in (self.SECRET, "127.0.0.1", "10.0.0.7", "panel.lan", "http"):
            self.assertNotIn(private, said)

    def test_on_the_deskdot_machine(self):
        box, kuma = Box(self), self.kuma()
        self.assertIn("installed nothing", self.failed(box.install("check", lang="en")))
        box.with_deskdot(self)
        self.wrong(box, "from before v1.6.0", lang="en")
        self.worked(box.install(lang="en", kuma=f"{kuma}/status/home"))
        box.api("apps/homelab_status/settings", {"updates": False})  # the tests ask nothing to GitHub
        before = (box.screens(), box.files("etc") + box.files("var") + box.files("app/plugins"), box.read("pid"))
        said = self.right(box)
        self.assertRegex(said, r"Screens v\S+, DeskDot \S+, simulated panel\n  Uptime Kuma: ok, 2 monitors\n")
        self.assertIn("No problem in: Clock, Status, Internet", said)
        self.assertEqual(
            (box.screens(), box.files("etc") + box.files("var") + box.files("app/plugins"), box.read("pid")), before
        )

        # a server that was only allowed, then sends, and then stops
        self.worked(box.install("allow", "nas", "ssh-ed25519 " + "A" * 68))
        self.wrong(box, "NAS", "Server nas: allowed, but it has not sent anything yet")
        file = box.write("var/lib/homelab-screens/numbers/nas.json", self.NUMBERS)
        self.assertIn("Server NAS: ok, ", self.right(box))
        os.utime(file, (time.time() - 7200,) * 2)
        self.wrong(box, "Server NAS: it stopped sending 2 h ago")
        box.write("no-ssh")
        self.wrong(box, "Server NAS", "SSH is off here")
        (box.root / "no-ssh").unlink()
        os.utime(file)

        # a service that refuses the key, or is not there
        box.api("apps/homelab_downloads/settings", {"url": f"http://{kuma}/missing", "key": self.SECRET})
        self.wrong(box, "Downloads - not found (error 404)")
        box.api("apps/homelab_downloads/settings", {"url": f"http://me:{self.SECRET}@127.0.0.1:9", "key": self.SECRET})
        self.wrong(box, "Downloads - não consegui conectar", lang="pt")
        box.api("apps/homelab_downloads/settings", {"url": "http://127.0.0.1:9", "key": ""})
        self.wrong(box, "Downloads - set the address and the API key")
        box.api("apps/homelab_status/settings", {"url": f"http://{kuma}", "slug": "missing"})
        self.wrong(box, "Downloads", "Status - Uptime Kuma: not found (error 404)")

        box.stop_deskdot()
        self.wrong(box, "DeskDot does not answer. See: journalctl -u deskdot")
        box.put_screens(self, "v1.5.1")
        box.start_deskdot()
        self.wrong(box, "from before v1.6.0")

    def test_on_a_server(self):
        panel = Box(self).with_deskdot(self)
        self.worked(panel.install(lang="en"))
        box = Box(self, panel)
        box.write("copy/scripts/host-metrics.sh", f"echo '{self.NUMBERS}'\n")
        name, key = re.search(
            r"allow (\S+) '([^']+)'", self.failed(box.install("server", lang="en", panel="panel"))
        ).groups()
        self.wrong(box, "do not arrive at the DeskDot machine: homelab-screens@***: Permission denied")
        self.worked(panel.install("allow", name, key))
        self.worked(box.install("server"))
        said = self.right(box)
        self.assertIn("CPU 12%, RAM 40%, disk 55%, temperature --\n  Last backup: 2023-11-1", said)
        self.assertIn("The numbers arrive", said)

        box.write("no-timer")
        self.wrong(box, "systemctl enable --now homelab-screens.timer")
        (box.root / "no-timer").unlink()
        conf = box.read("etc/homelab-screens/server.conf")
        box.write("etc/homelab-screens/server.conf", conf.replace("BACKUPS=", "BACKUPS=/dump/*.zst"))
        box.write("usr/local/lib/homelab-screens/host-metrics.sh", '#!/bin/sh\necho \'{"cpu":1,"backup":null}\'\n')
        self.wrong(box, "No backup file in /dump/*.zst")
        box.write("etc/homelab-screens/server.conf", re.sub("VERSION=.*", "VERSION=v1.5.0", conf))
        self.assertIn("run this script with: server", self.right(box))
        for said in ("ssh: connect to host panel.lan port 22: No route", "Connection closed by 10.0.0.7 port 22",
                     "Connection closed by fe80::1:2 port 22"):  # fmt: skip
            box.tool("ssh", f'echo "{said}" >&2; exit 255')
            box.write("etc/homelab-screens/server.conf", conf.replace("PANEL=panel", "PANEL=panel.lan"))
            self.wrong(box, "***")

    def test_both_in_the_same_machine(self):
        box = Box(self).with_deskdot(self)
        self.worked(box.install(lang="pt"))
        box.write("copy/scripts/host-metrics.sh", f"echo '{self.NUMBERS}'\n")
        self.worked(box.install("server"))
        box.api("apps/homelab_status/settings", {"updates": False})
        said = self.worked(box.install("check"))
        for words in (
            "Telas v",
            "Servidor PVE: ok, há",
            "Servidor pve, com os scripts",
            "Os números chegam",
            "Tudo certo",
        ):
            self.assertIn(words, said)


class OnAServer(Install):
    def allow_line(self, said):
        """The name and the key in the line to paste."""
        return re.search(r" allow (\S+) '(ssh-ed25519 \S+)'", said).groups()

    def test_sends_after_the_line_is_pasted(self):
        panel = Box(self).with_deskdot(self)
        self.worked(panel.install(lang="en"))
        first, second, third = (Box(self, panel) for _ in range(3))
        said = self.failed(first.install("server", lang="en", panel="panel", backups="/dump/*.zst"))
        self.assertIn("not allowed yet", said)
        self.assertEqual(first.files("etc/systemd"), [])
        name, key = self.allow_line(said)
        self.assertEqual(name, "pve")

        self.assertIn(
            "These screens show it: host hosts disks backups anomaly", self.worked(panel.install("allow", name, key))
        )
        self.assertIn("every 30 seconds", self.worked(first.install("server")))  # the answers were saved
        sent = json.loads(panel.read("var/lib/homelab-screens/numbers/pve.json"))
        self.assertEqual(sent, {"cpu": 1, "disk": "/", "backup": "/dump/*.zst"})
        self.assertIn("enable -q --now homelab-screens.timer", first.read("systemctl"))
        file = f"{panel.root}/var/lib/homelab-screens/numbers/pve.json"
        self.assertEqual((panel.screens()["host"]["path"], panel.screens()["host"]["title"]), (file, "PVE"))

        # the same name from another machine does not take its place
        name, other = self.allow_line(self.failed(second.install("server", lang="en", panel="panel")))
        self.assertIn("choose another name", self.failed(panel.install("allow", name, other)))
        self.assertIn(key, panel.read("var/lib/homelab-screens/.ssh/authorized_keys"))
        name, other = self.allow_line(self.failed(second.install("server", name="Media")))
        self.assertIn("show it: hosts disks backups anomaly", self.worked(panel.install("allow", name, other)))
        self.assertIn("show it: hosts", self.worked(panel.install("allow", name, other)))  # twice is fine
        self.assertEqual(panel.read("var/lib/homelab-screens/.ssh/authorized_keys").count("\n"), 2)
        self.worked(second.install("server"))
        self.assertEqual(panel.files("var/lib/homelab-screens/numbers"), ["media.json", "pve.json"])

        # another name needs a new line, or the numbers would still go to the old one
        name, other = self.allow_line(self.failed(second.install("server", name="movies")))
        self.assertEqual(name, "movies")
        self.assertIn("remove media", self.failed(second.install("server", name="tv")).replace("movies", "media"))
        name, other = self.allow_line(self.failed(second.install("server", name="media")))
        self.worked(panel.install("allow", name, other, yes="y"))
        self.worked(second.install("server"))

        # there is room for a third one, and for any other
        name, other = self.allow_line(self.failed(third.install("server", lang="en", panel="panel", name="third")))
        for _ in range(2):  # twice is fine
            self.assertIn("show it: hosts disks backups anomaly", self.worked(panel.install("allow", name, other)))
        numbers = f"{panel.root}/var/lib/homelab-screens/numbers"
        self.assertEqual(panel.screens()["disks"]["more"], f"THIRD={numbers}/third.json")

        # removing: the server stops, the panel forgets it, the others stay
        self.assertIn("remove pve", self.worked(first.install("remove", yes="y")))
        self.assertEqual(first.files("etc") + first.files("usr") + first.files("var"), [])
        self.worked(panel.install("remove", "PVE"))  # as the panel and check show it
        self.assertEqual(panel.files("var/lib/homelab-screens/numbers"), ["media.json"])
        self.assertEqual((panel.screens()["host"]["path"], panel.screens()["host"]["title"]), ("data/host.json", ""))
        for app in ("hosts", "disks", "backups", "anomaly"):  # the third takes the place of the first
            now = panel.screens()[app]
            self.assertEqual((now["path"], now["more"]), (f"{numbers}/third.json", ""), app)
            self.assertEqual((now["path2"], now["title"]), (f"{numbers}/media.json", "THIRD"[: len(now["title"])]), app)
        self.worked(second.install("server"))

    def test_screens_already_in_use_stay(self):
        mine = {"path": "/mine.json", "path2": "/mine2.json", "title": "X"}
        apps = {f"homelab_{s}": mine for s in ("host", "hosts", "disks", "backups", "anomaly")}
        panel = Box(self).with_deskdot(self, apps)
        self.worked(panel.install(lang="en"))
        before = panel.screens()
        # the same server, that already sent its numbers in another way
        said = self.worked(panel.install("allow", "x", "ssh-ed25519 " + "A" * 68))
        self.assertIn("already had other files", said)
        self.assertEqual(panel.screens(), before)
        # another one is added to them, and taken away
        said = self.worked(panel.install("allow", "pve", "ssh-ed25519 " + "B" * 68))
        self.assertIn("show it: hosts disks backups anomaly", said)
        for app, now in panel.screens().items():
            self.assertTrue(now.items() >= {k: v for k, v in before[app].items() if k != "more"}.items(), app)
        self.worked(panel.install("remove", "pve"))
        after = panel.screens()
        self.assertEqual([after[app].pop("more") for app in ("hosts", "disks", "backups", "anomaly")], [""] * 4)
        for app, now in after.items():
            self.assertEqual({k: now[k] for k in before[app]}, before[app])

    def test_ten_servers(self):
        panel = Box(self).with_deskdot(self)
        self.worked(panel.install(lang="en"))
        for i in range(10):
            self.worked(panel.install("allow", f"pve{i}", f"ssh-ed25519 {str(i) * 68}"))
        now = panel.screens()["hosts"]
        self.assertEqual((now["title"], now["title2"], len(now["more"].splitlines())), ("PV0", "PV1", 8))
        for i in (1, 5, 0):
            self.worked(panel.install("remove", f"pve{i}"))
        now = panel.screens()["hosts"]
        self.assertEqual((now["title"], now["title2"]), ("PV3", "PV2"))
        left = [line.partition("=")[0] for line in now["more"].splitlines()]
        self.assertEqual(left, ["PVE4", "PVE6", "PVE7", "PVE8", "PVE9"])

    def test_screens_of_before_with_two_servers_at_most(self):
        """The line that a server shows can come from a newer version than the screens."""
        panel = Box(self).with_deskdot(self)
        panel.stop_deskdot()
        panel.put_screens(self, "v1.5.1")
        panel.start_deskdot()
        self.assertEqual(len(panel.screens()), 13)
        for i in range(3):
            said = self.worked(panel.install("allow", f"pve{i}", f"ssh-ed25519 {str(i) * 68}"))
        self.assertIn("already had other files", said)
        self.assertNotIn("more", panel.screens()["hosts"])
        self.worked(panel.install("remove", "pve0"))

    def test_the_key_only_writes_one_small_file(self):
        panel = Box(self).with_deskdot(self)
        self.worked(panel.install(lang="en"))
        for name, key in (("../x", "ssh-ed25519 " + "A" * 68), ("pve", "ssh-rsa AAAA"), ("pve", 'ssh-ed25519 A" sh')):
            self.assertIn("whole line", self.failed(panel.install("allow", name, key)))
        self.worked(panel.install("allow", "pve", "ssh-ed25519 " + "A" * 68))
        line = panel.read("var/lib/homelab-screens/.ssh/authorized_keys")
        self.assertTrue(line.startswith('restrict,command="'), line)
        command = re.match(r'restrict,command="([^"]*)" ', line)[1]
        subprocess.run(["sh", "-c", command], input=b"x" * 99999, check=True)
        self.assertEqual((panel.root / "var/lib/homelab-screens/numbers/pve.json").stat().st_size, 20000)

    def test_deskdot_and_server_in_the_same_machine(self):
        box = Box(self).with_deskdot(self)
        self.worked(box.install(lang="en"))
        self.assertIn("can send its numbers now", self.worked(box.install("server")))
        self.assertIn("numbers/pve.json", box.screens()["host"]["path"])
        self.worked(box.install("remove", "pve"))
        self.assertEqual((box.files("usr"), box.files("etc")), ([], ["homelab-screens/panel.conf"]))
        self.worked(box.install("server"))
        self.assertTrue((box.root / "account").exists())
        self.worked(box.install("remove", yes="y"))
        self.assertFalse((box.root / "account").exists())
        # the screens do not wait for a server that is gone
        self.worked(box.install())
        self.assertEqual(box.screens()["host"]["path"], "data/host.json")
        self.worked(box.install("remove", yes="y"))
        self.assertEqual(box.files("etc") + box.files("usr") + box.files("var"), [])

    def test_nothing_is_left_with_screens_installed_by_hand(self):
        box = Box(self).with_deskdot(self)
        self.worked(box.install(lang="en"))
        for folder in ("etc", "var/lib"):  # as if it had not been the installer
            shutil.rmtree(box.root / folder / "homelab-screens")
        name, key = self.allow_line(self.failed(box.install("server", lang="en", panel="localhost")))
        self.worked(box.install("allow", name, key))
        self.worked(box.install("server"))
        self.assertTrue((box.root / "account").exists())
        self.worked(box.install("remove", name))
        self.assertFalse((box.root / "account").exists())
        for folder in ("etc", "usr/local/lib", "var/lib"):
            self.assertFalse((box.root / folder / "homelab-screens").exists(), folder)
        self.assertEqual(box.screens()["host"]["path"], "data/host.json")

    def test_suggests_the_backups_of_proxmox_only_if_there_are_any(self):
        """An empty folder would show as a backup that was never made, in red."""
        for file, suggested in ((None, ""), ("dump.log", ""), ("vm.vma.zst", "/var/lib/vz/dump/*.zst")):
            with self.subTest(file):
                box = Box(self)
                if file:
                    box.write(f"var/lib/vz/dump/{file}")
                self.failed(box.install("server", lang="en", panel="panel"))
                saved = box.read("etc/homelab-screens/server.conf").split("BACKUPS=")[1].strip()
                self.assertEqual(saved.replace(str(box.root), ""), suggested)

    def test_disks_of_a_real_machine(self):
        box = Box(self)
        box.tool("apt-get", 'echo "$*" >> "$BOX/apt"; [ -f "$BOX/net" ] && ln -sf /bin/true "$BOX/bin/smartctl"')
        lib = "usr/local/lib/homelab-screens"
        # only the tools of the system, without smartctl if this machine has it
        for tool in Path("/usr/bin").iterdir():
            if tool.name != "smartctl" and not (box.root / "bin" / tool.name).exists():
                (box.root / "bin" / tool.name).symlink_to(tool)
        box.env["PATH"] = f"{box.root}/bin"
        self.failed(box.install("server", lang="en", panel="panel"))
        self.assertEqual(box.files(lib), ["host-metrics.sh"])  # a virtual machine has no disks of its own
        box.write("real")
        box.write("bus", "usb")
        self.failed(box.install("server"))
        self.assertFalse((box.root / "apt").exists())  # nor has a Raspberry Pi that starts from a USB disk
        (box.root / "bus").unlink()
        self.failed(box.install("server", yes="n"))
        self.assertFalse((box.root / "apt").exists())
        self.assertIn("left out", self.failed(box.install("server")))
        self.assertEqual(box.files(lib), ["host-metrics.sh"])
        box.write("net")
        self.failed(box.install("server"))
        self.assertEqual(box.files(lib), ["disk-alert.sh", "disk-health.sh", "host-metrics.sh"])

    def with_disks(self, health="98"):
        """A server with a disk of its own, that already sends its numbers."""
        box = Box(self).with_deskdot(self)
        self.worked(box.install(lang="en"))
        box.api("apps/homelab_status/settings", {"updates": False})
        box.write("real")
        box.tool("smartctl", ":")
        box.write("copy/scripts/disk-health.sh", '#!/bin/sh\ncat "$BOX/disks"\n')
        box.write("disks", f'[{{"type":"SSD","ok":true,"life":{health}}}]\n')
        Kuma.pushed.clear()
        return box

    def test_the_phone_alert(self):
        box, push = self.with_disks(), f"http://{self.kuma()}/api/push/"
        conf, timer = "etc/homelab-screens/disk-alert", "etc/systemd/system/homelab-screens-alert.timer"
        self.worked(box.install("server"))  # nobody to ask
        for wrong, said in ((push, "not the address"), ("http://kuma/status/x", "not the address"),
                            ('http://k/api/push/x"\noutput = "/x', "not the address"),
                            (f"{push}other", "did not take it")):  # fmt: skip
            self.assertIn(said, self.worked(box.install("server", push=wrong)))
            self.assertFalse((box.root / conf).exists() or (box.root / timer).exists(), wrong)
        Kuma.pushed.clear()
        said = self.worked(box.install("server", push=f"{push}s3cret?status=up&msg=OK&ping="))
        self.assertIn("Uptime Kuma got it: up SSD 98%", said)
        self.assertNotIn("s3cret", said)
        self.assertEqual(Kuma.pushed, ["status=up&msg=SSD 98%"])
        self.assertEqual((box.read(conf), (box.root / conf).stat().st_mode & 0o777), (f"{push}s3cret\n", 0o600))
        self.assertIn("enable -q --now homelab-screens-alert.timer", box.read("systemctl"))

        # what the unit runs, and the test that the installer suggests
        alert = re.search("ExecStart=(.*)", box.read(timer.replace(".timer", ".service")))[1]
        for args, sent in (([], "status=up&msg=SSD 98%"), (["test"], "status=down&msg=test, ignore it")):
            subprocess.run([alert, *args], env=box.env, check=True, capture_output=True)
            self.assertEqual(Kuma.pushed[-1], sent)

        # an update keeps it, with nothing to answer
        box.write("systemctl")
        self.assertNotIn("Kuma", self.worked(box.install("server")))
        self.assertEqual(box.read(conf), f"{push}s3cret\n")
        self.assertIn("homelab-screens-alert.timer", box.read("systemctl"))

        # check tells about it, and sends nothing
        Kuma.pushed.clear()
        said = self.worked(box.install("check"))
        self.assertIn("  Disks: SSD 98%\n  The phone alert is on.", said)
        box.write("disks", '[{"type":"HD","ok":false,"gone":true}]\n')
        box.write("failed")
        said = self.failed(box.install("check"))
        self.assertIn("! Disks: HD is missing\n! The last phone alert did not reach", said)
        self.assertEqual((Kuma.pushed, "s3cret" in said), ([], False))

        self.assertIn("delete the Push monitor", self.worked(box.install("remove", yes="y")))
        self.assertEqual(box.files("etc") + box.files("usr") + box.files("var"), [])

    def test_the_phone_alert_set_up_by_hand_stays(self):
        box = self.with_disks()
        box.write("etc/homelab-disk-alert", "http://mine\n")
        said = self.worked(box.install("server", push=f"http://{self.kuma()}/api/push/s3cret"))
        self.assertNotIn("Push", said)
        self.assertEqual((Kuma.pushed, box.files("etc/systemd/system")),
                         ([], ["homelab-screens.service", "homelab-screens.timer"]))  # fmt: skip

    def test_the_push_address_does_not_show_up_when_typed(self):
        box, push = self.with_disks("5"), f"http://{self.kuma()}/api/push/"
        self.worked(box.install("server"))
        said = self.typed(box, ["server"], [
            ("Address of the DeskDot", ""), ("Short name", ""), ("Backup files", ""), ("7200 seconds", None),
            ("Push address", f"{push}wr0ng"), ("did not take it", None), ("Push address", f"{push}s3cret"),
            ("got it: down SSD 5%: worn out", None), ("Done", None),
        ])  # fmt: skip
        self.assertNotIn("wr0ng", said)
        self.assertNotIn("s3cret", said)
        self.assertEqual(Kuma.pushed[-1], "status=down&msg=SSD 5%: worn out")
        # stopped with the question open, the terminal shows again what is typed
        (box.root / "etc/homelab-screens/disk-alert").unlink()
        questions = [("Address of the DeskDot", ""), ("Short name", ""), ("Backup files", ""), ("Push address", "\x03")]
        self.typed(box, ["server"], questions, code=1)

    def test_says_what_is_wrong(self):
        box = Box(self)
        self.assertIn("name or IP", self.failed(box.install("server", lang="en")))
        self.assertIn("name or IP", self.failed(box.install("server", lang="en", panel="x; reboot")))
        self.assertIn("up to 20", self.failed(box.install("server", lang="en", panel="panel", name="a b")))
        self.assertIn("ssh: no such machine", self.failed(box.install("server", lang="en", panel="wrong", wait="9")))


class SshOnThePanel(Install):
    def test_warnings(self):
        panel = Box(self).with_deskdot(self)
        self.worked(panel.install(lang="en"))
        key = "ssh-ed25519 " + "A" * 68
        self.assertNotIn("SSH", self.worked(panel.install("allow", "pve", key)))
        panel.write("no-ssh")
        panel.write("sshd", "port 22\nallowusers me\n")
        said = self.worked(panel.install("allow", "pve", key))
        self.assertIn("SSH is off", said)
        self.assertIn("Add homelab-screens to: allowusers", said)
        self.assertNotIn("me\n", said.split("allowusers")[1])


if __name__ == "__main__":
    unittest.main()
