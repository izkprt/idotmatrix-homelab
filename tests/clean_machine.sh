#!/bin/sh
# The installer on a real Linux, with systemd and SSH: installs, updates, goes back, breaks on purpose, sends numbers,
# warns the phone, checks and removes.
# usage: clean_machine.sh [released]    released = first installs the newest release from GitHub, and then updates it
# It changes the machine: run it as root, on one that you can throw away. DeskDot must be there, as a service.
set -eu

SERVICE=${HOMELAB_SERVICE:-deskdot}
API=http://127.0.0.1:${PORT:-8765}/api
NUMBERS=/var/lib/homelab-screens/numbers/one.json
TOOLS=/usr/local/bin
WEB=
COPY=$(mktemp -d)
trap '[ -z "$WEB" ] || kill "$WEB"; rm -rf "$COPY" "$TOOLS/systemd-detect-virt" "$TOOLS/smartctl"' EXIT
cp -R "$(dirname "$0")/../install.sh" "$(dirname "$0")/../plugins" "$(dirname "$0")/../scripts" "$COPY"

run() { HOMELAB_SERVICE=$SERVICE HOMELAB_YES=y sh "$@"; }
installer() { run "$COPY/install.sh" "$@"; }
language() { curl -fsS "$API/state" | grep -o '"homelab_status":{"lang":"[a-z]*"'; }
tool() { printf '#!/bin/sh\n%s\n' "$2" > "$TOOLS/$1" && chmod +x "$TOOLS/$1"; }
ok() { echo "ok - $1"; }
fail() {
  echo "FAILED - $1"
  journalctl -u "$SERVICE" -u homelab-screens -u homelab-screens-alert -n 40 --no-pager
  exit 1
}
within() { # seconds, and a command that must work before they end
  LEFT=$1
  shift
  until "$@"; do
    [ "$LEFT" -gt 0 ] || return 1
    LEFT=$((LEFT - 1))
    sleep 1
  done
}

[ ! -e /etc/homelab-screens ] || fail "this machine is not clean"
PLUGINS=$(systemctl show "$SERVICE" -p WorkingDirectory --value)/plugins
tool systemd-detect-virt 'exit 1' # it passes for a real machine, with disks to look after

if [ "${1:-}" = released ]; then
  curl -fsSL -o "$COPY/released" https://github.com/izkprt/idotmatrix-homelab/releases/latest/download/install.sh
  HOMELAB_LANG=pt run "$COPY/released"
  HOMELAB_NAME=one run "$COPY/released" server
  cp /etc/homelab-screens/key "$COPY/key"
  ok "installs the newest release"
fi

HOMELAB_LANG=pt installer
[ "$(language)" = '"homelab_status":{"lang":"pt"' ] || fail "the screens are not there, in Portuguese"
diff -r -x __pycache__ "$COPY/plugins/homelab_screens" "$PLUGINS/homelab_screens" || fail "they are not of this version"
ok "installs"

SAID=$(installer)
case $SAID in *"já são"*) ;; *) fail "it installed the same version again: $SAID" ;; esac
ok "does nothing the second time"

HOMELAB_NAME=one HOMELAB_BACKUPS="$COPY/*.sh" installer server
[ ! -f "$COPY/key" ] || cmp "$COPY/key" /etc/homelab-screens/key || fail "the update changed the key of the server"
grep -qE '"cpu":[0-9]+,"ram":[0-9]+,"disk":[0-9]+,"temp":([0-9]+|null),"backup":[0-9]+,"disks":\[\{"type"' "$NUMBERS" ||
  fail "numbers are missing: $(cat "$NUMBERS")"
curl -fsS "$API/state" | grep -q "\"path\":\"$NUMBERS\"" || fail "no screen shows this server"
FIRST=$(stat -c %Y "$NUMBERS")
sent_again() { [ "$(stat -c %Y "$NUMBERS")" -gt $((FIRST + 15)) ]; } # not the one that starts with the timer
within 45 sent_again || fail "it does not send on its own"
ok "sends the numbers every 30 seconds"

SAID=$(echo '{}' | ssh -T -i /etc/homelab-screens/key -o BatchMode=yes \
  -o UserKnownHostsFile=/etc/homelab-screens/known_hosts homelab-screens@localhost 'id; cat /etc/passwd')
[ -z "$SAID" ] || fail "the key of a server runs commands"
ok "the key of a server only writes its file"

# a healthy disk, and what answers like a Push monitor of Uptime Kuma
command -v smartctl > /dev/null || fail "smartmontools was not installed"
tool smartctl 'echo "SMART overall-health self-assessment test result: PASSED"; echo "Percentage Used: 2%"'
mkdir -p "$COPY/www/api/push"
echo ok > "$COPY/www/api/push/x"
python3 -m http.server 8799 --bind 127.0.0.1 --directory "$COPY/www" 2> "$COPY/pushed" > /dev/null &
WEB=$!
within 10 curl -fs -o /dev/null http://127.0.0.1:8799/ || fail "the made-up Uptime Kuma did not start"
HOMELAB_PUSH=http://127.0.0.1:8799/api/push/x installer server
pushed() { grep -c "status=$1" "$COPY/pushed" || :; }
[ "$(pushed up)" -ge 1 ] || fail "the alert did not get there"
[ "$(stat -c '%a %U' /etc/homelab-screens/disk-alert)" = "600 root" ] || fail "others can read the push address"
BEFORE=$(pushed up)
systemctl start homelab-screens-alert.service || fail "the alert does not run as a service"
[ "$(pushed up)" -gt "$BEFORE" ] || fail "the service sent no alert"
/usr/local/lib/homelab-screens/disk-alert.sh test
[ "$(pushed down)" = 1 ] || fail "the test of the alert did not get there"
ok "warns the phone"

CHECKED=$(installer check) || fail "check found a problem: $CHECKED"
for SAYS in "Servidor ONE: ok" "Discos: " "O aviso no celular está ligado" "Os números chegam" "Tudo certo"; do
  case $CHECKED in *"$SAYS"*) ;; *) fail "check did not say \"$SAYS\": $CHECKED" ;; esac
done
systemctl stop homelab-screens.timer
if CHECKED=$(installer check 2>&1); then fail "check did not notice that nothing is sent: $CHECKED"; fi
systemctl start homelab-screens.timer
ok "checks"

cp "$COPY/plugins/homelab.py" "$COPY/good"
echo "# newer" >> "$COPY/plugins/homelab.py"
installer
installer undo
cmp "$COPY/good" "$PLUGINS/homelab.py" || fail "undo did not bring back the previous version"
[ "$(language)" = '"homelab_status":{"lang":"pt"' ] || fail "undo lost the settings"
ok "goes back to the previous version"

{ printf 'import sys\n\nif "serve" in sys.argv:\n    raise RuntimeError("broken on purpose")\n' && cat "$COPY/good"; } \
  > "$COPY/plugins/homelab.py"
if installer; then fail "it accepted a version that does not work"; fi
[ "$(language)" = '"homelab_status":{"lang":"pt"' ] || fail "the version that worked did not come back"
cmp "$COPY/good" "$PLUGINS/homelab.py" || fail "the files that worked did not come back"
ok "undoes a version that does not work"

installer remove
for LEFT in /etc/homelab-screens /var/lib/homelab-screens /usr/local/lib/homelab-screens \
  /etc/systemd/system/homelab-screens.timer /etc/systemd/system/homelab-screens-alert.timer \
  "$PLUGINS/homelab.py" "$PLUGINS/homelab_screens"; do
  [ ! -e "$LEFT" ] || fail "$LEFT was left behind"
done
if id homelab-screens 2> /dev/null; then fail "the user was left behind"; fi
systemctl is-active -q "$SERVICE" || fail "DeskDot is not running"
ok "removes everything"
