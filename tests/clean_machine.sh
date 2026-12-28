#!/bin/sh
# The installer on a real Linux, with systemd and SSH: installs, updates, goes back, breaks on purpose, sends numbers,
# checks and removes.
# It changes the machine: run it as root, on one that you can throw away. DeskDot must be there, as a service.
set -eu

SERVICE=${HOMELAB_SERVICE:-deskdot}
API=http://127.0.0.1:${PORT:-8765}/api
NUMBERS=/var/lib/homelab-screens/numbers/one.json
COPY=$(mktemp -d)
trap 'rm -rf "$COPY"' EXIT
cp -R "$(dirname "$0")/../install.sh" "$(dirname "$0")/../plugins" "$(dirname "$0")/../scripts" "$COPY"

installer() { HOMELAB_SERVICE=$SERVICE HOMELAB_YES=y sh "$COPY/install.sh" "$@"; }
language() { curl -fsS "$API/state" | grep -o '"homelab_status":{"lang":"[a-z]*"'; }
ok() { echo "ok - $1"; }
fail() {
  echo "FAILED - $1"
  journalctl -u "$SERVICE" -u homelab-screens -n 40 --no-pager
  exit 1
}

[ ! -e /etc/homelab-screens ] || fail "this machine is not clean"
PLUGINS=$(systemctl show "$SERVICE" -p WorkingDirectory --value)/plugins

HOMELAB_LANG=pt installer
[ "$(language)" = '"homelab_status":{"lang":"pt"' ] || fail "the screens are not there, in Portuguese"
ok "installs"

installer | grep -q "já são" || fail "it installed the same version again"
ok "does nothing the second time"

HOMELAB_NAME=one HOMELAB_BACKUPS="$COPY/*.sh" installer server
grep -q '"cpu":[0-9]*,"ram":[0-9]*,"disk":[0-9]*,"temp":[a-z0-9]*,"backup":[0-9]' "$NUMBERS" || fail "no numbers"
curl -fsS "$API/state" | grep -q "\"path\":\"$NUMBERS\"" || fail "no screen shows this server"
FIRST=$(stat -c %Y "$NUMBERS")
sleep 40
[ "$(stat -c %Y "$NUMBERS")" -gt "$FIRST" ] || fail "it does not send on its own"
ok "sends the numbers every 30 seconds"

SAID=$(echo '{}' | ssh -T -i /etc/homelab-screens/key -o BatchMode=yes \
  -o UserKnownHostsFile=/etc/homelab-screens/known_hosts homelab-screens@localhost 'id; cat /etc/passwd')
[ -z "$SAID" ] || fail "the key of a server runs commands"
ok "the key of a server only writes its file"

CHECKED=$(installer check) || fail "check found a problem: $CHECKED"
case $CHECKED in *"Servidor ONE: ok"*"Os números chegam"*) ;; *) fail "check did not see the server: $CHECKED" ;; esac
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
  /etc/systemd/system/homelab-screens.timer "$PLUGINS/homelab.py" "$PLUGINS/homelab_screens"; do
  [ ! -e "$LEFT" ] || fail "$LEFT was left behind"
done
if id homelab-screens 2> /dev/null; then fail "the user was left behind"; fi
systemctl is-active -q "$SERVICE" || fail "DeskDot is not running"
ok "removes everything"
