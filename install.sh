#!/bin/sh
# Homelab screens for DeskDot: https://github.com/izkprt/idotmatrix-homelab
#
#   install.sh                on the DeskDot machine: installs the screens, or updates them
#   install.sh server         on each server: sends its numbers to the DeskDot machine every 30 seconds
#   install.sh check          on any of them: says what is right and what is wrong, and changes nothing
#   install.sh undo           on the DeskDot machine: back to the screens before the last update
#   install.sh allow NAME KEY on the DeskDot machine: the line that `server` shows
#   install.sh remove [NAME]  takes away what this installed here, or only one server on the DeskDot machine
#
# Run it as root. It asks what it needs; without a terminal, the answers come from HOMELAB_LANG, HOMELAB_KUMA,
# HOMELAB_MONITOR, HOMELAB_PANEL, HOMELAB_NAME, HOMELAB_DISK, HOMELAB_BACKUPS, HOMELAB_PUSH and HOMELAB_YES.
# It never reads or copies the file where DeskDot keeps your keys.
set -eu

VERSION=v1.6.0 # each version installs itself
FILES=https://github.com/izkprt/idotmatrix-homelab/releases/download/$VERSION
SERVICE=${HOMELAB_SERVICE:-deskdot}

CONF=/etc/homelab-screens          # what was answered, and the key of a server
LIB=/usr/local/lib/homelab-screens # on a server: the scripts that read its numbers
DATA=/var/lib/homelab-screens      # on the DeskDot machine: the numbers of each server, and the previous screens
UNIT=/etc/systemd/system/homelab-screens
ACCOUNT=homelab-screens # on the DeskDot machine: the servers log in as this, only to leave their numbers

# ---------------------------------------------------------------- talking
say() { if [ "$TONGUE" = pt ]; then printf '%s\n' "$2"; else printf '%s\n' "$1"; fi; }
die() { say "$@" >&2; exit 1; }

# ask VARIABLE "question" "pergunta" default: the answer goes to ANSWER
ask() {
  eval "ANSWER=\${$1:-}"
  [ -z "$ANSWER" ] || return 0
  ANSWER=$4
  [ -n "$TTY" ] || return 0
  printf '%s' "$(say "$2" "$3")${4:+ [$4]}: " > /dev/tty
  IFS= read -r TYPED < /dev/tty || exit 1
  ANSWER=${TYPED:-$4}
}

# the same, for what works like a password: what is typed does not show up
ask_secret() {
  [ -z "$TTY" ] || { HIDDEN=1 && stty -echo < /dev/tty; }
  ask "$@"
  [ -z "$TTY" ] || { show_typing && echo > /dev/tty; }
}

show_typing() { HIDDEN='' && stty echo < /dev/tty; }

agree() {
  ask HOMELAB_YES "$1 (y/n)" "$2 (s/n)" "$3"
  case $ANSWER in [YySs1]*) ;; *) return 1 ;; esac
}

saved() { sed -n "s/^$1=//p" "$CONF/$2.conf" 2> /dev/null || :; }

choose_language() {
  case ${HOMELAB_LANG:-$(saved LANGUAGE panel)$(saved LANGUAGE server)${LC_ALL:-${LANG:-}}} in
    pt*) TONGUE=pt ;;
    *) TONGUE=en ;;
  esac
}

ask_language() {
  ask HOMELAB_LANG "Language / Idioma: en, pt" "Language / Idioma: en, pt" "$TONGUE"
  case $ANSWER in pt*) TONGUE=pt ;; *) TONGUE=en ;; esac
}

# ---------------------------------------------------------------- files
get() { # a file of the project, where to put it
  if [ -n "$HERE" ]; then
    cp "$HERE/$1" "$2"
  else
    curl -fsSL --proto '=https' --retry 2 -o "$2" "$FILES/${1##*/}" ||
      die "Could not download ${1##*/} from GitHub. Nothing was changed." \
        "Não consegui baixar ${1##*/} do GitHub. Nada foi mudado."
  fi
}

finish() {
  CODE=$?
  trap - EXIT
  # from here on nothing stops it, not even a message with no terminal to go to
  trap '' INT TERM HUP PIPE
  set +e
  [ -z "$HIDDEN" ] || show_typing
  [ -z "$SWAPPING" ] || put_back
  rm -rf "$TMP"
  exit "$CODE"
}

# ---------------------------------------------------------------- DeskDot
of_service() { systemctl show "$SERVICE" -p "$1" --value 2> /dev/null || :; }

as_owner() ( # in DeskDot's folder, as the user it runs as
  cd "$APP"
  if [ "$OWNER" = root ]; then exec "$@"; else exec runuser -u "$OWNER" -- "$@"; fi
)

find_deskdot() {
  [ "$(of_service LoadState)" = loaded ] ||
    die "There is no \"$SERVICE\" service here. Install DeskDot first, as a service:
https://github.com/shivpatel2468/idotmatrix/blob/main/docs/DEPLOY.md" \
      "Não há um serviço \"$SERVICE\" aqui. Instale antes o DeskDot, como serviço:
https://github.com/shivpatel2468/idotmatrix/blob/main/docs/DEPLOY.md"
  APP=$(of_service WorkingDirectory) OWNER=$(of_service User) RUN=$(of_service ExecStart)
  APP=${APP#!} OWNER=${OWNER:-root}
  APP=${APP:-/}
  PY=$APP/.venv/bin/python
  [ -x "$PY" ] || PY=$(printf '%s\n' "$RUN" | sed -n 's|^{ path=\([^ ;]*\)/[^ ;/]* .*|\1/python|p')
  FOUND=$(as_owner "${PY:-false}" - "$(printf '%s\n' "$RUN" | sed -n 's/.*--config[ =]\([^ ;]*\).*/\1/p')" << 'EOF'
import sys
from pathlib import Path

from deskdot import __version__
from deskdot.config import load_config

config = load_config(Path(sys.argv[1]) if sys.argv[1] else None)
print(config.plugins_dir.resolve(), config.port, __version__, sep="\n")
EOF
  ) || die "I found the service, but not DeskDot's Python in $APP." \
    "Achei o serviço, mas não o Python do DeskDot em $APP."
  PLUGINS=$(printf '%s\n' "$FOUND" | sed -n 1p)
  PORT=$(printf '%s\n' "$RUN" | sed -n 's/.*--port[ =]\([0-9]*\).*/\1/p')
  PORT=${PORT:-$(printf '%s\n' "$FOUND" | sed -n 2p)}
  DESKDOT=$(printf '%s\n' "$FOUND" | sed -n 3p)
}

# Everything that talks to DeskDot or Uptime Kuma. 1 = no answer, 2 = DeskDot answers, but without the screens
api() {
  as_owner "$PY" - "http://127.0.0.1:$PORT/api" "$@" << 'EOF'
import json
import sys
from urllib.parse import quote
from urllib.request import Request, urlopen

api, what, *args = sys.argv[1:]


def call(path, data=None, method="PATCH", timeout=10):
    body = None if data is None else json.dumps(data).encode()
    request = Request(api + path, body, {"Content-Type": "application/json"}, method=method if body else "GET")
    return json.load(urlopen(request, timeout=timeout))


def change(app, **settings):
    call(f"/apps/homelab_{app}/settings", settings)


def screens():
    """The settings of each screen. DeskDot keeps them as they were saved, so what is newer has its default."""
    fields = {x["id"]: x["schema"]["properties"] for x in call("/meta")["apps"]}
    defaults = {x: {k: field.get("default") for k, field in fields[x].items()} for x in fields}
    kept = call("/state")["apps"]
    return {x[8:]: {**defaults.get(x, {}), **kept[x]} for x in kept if x.startswith("homelab_")}


# how each screen comes: its files, its titles, and the room for a title
HOST = ({"path": "data/host.json"}, {"title": ""}, 8)
FILES = {"path": "data/a.json", "path2": "data/b.json"}
ONE = {"path": "data/a.json", "path2": ""}
TITLES = {"title": "A", "title2": "B"}
SERVERS = {
    "host": HOST,
    "hosts": (FILES, TITLES, 3),
    "disks": (ONE, TITLES, 8),
    "backups": (ONE, TITLES, 5),
    "anomaly": (FILES, TITLES, 3),
}


def cut(name, room):
    """In the room of a title: PVE1 and PVE2 become PV1 and PV2 where only three letters fit."""
    return name[: room - 1] + name[-1] if len(name) > room and name[-1].isdigit() else name[:room]


def more(now):
    """The rest of the servers of a screen, from its list with NAME=file on each line: [(name, file)]."""
    lines = (line.rpartition("=") for line in now.get("more", "").splitlines())
    return [(name.strip(), file.strip()) for name, _, file in lines if file.strip()]


def point(name, path):
    """Shows this file in the screens, unless they show a server with its name. Prints the ones that show it."""
    settings, name, ours = screens(), name.upper(), path.rpartition("/")[0] + "/"
    for app, (files, titles, room) in SERVERS.items():
        now = settings[app]
        free = [pair for pair in zip(files, titles) if now[pair[0]] == files[pair[0]]]
        used = [(now[t], now[f]) for f, t in zip(files, titles) if (f, t) not in free] + more(now)
        if path not in (file for _, file in used):
            if any(n.upper() in (name, cut(name, room)) for n, file in used if not file.startswith(ours)):
                continue
            if free:
                file, title = free[0]
                change(app, **{file: path}, **({title: cut(name, room)} if now[title] == titles[title] else {}))
            elif "more" in now:
                change(app, more="\n".join([*now["more"].splitlines(), f"{name}={path}"]))
            else:
                continue
        print(app)


def forget(path):
    """Takes this file away from the screens. The next one of the list takes its place, or else the example."""
    settings = screens()
    for app, (files, titles, room) in SERVERS.items():
        now = settings[app]
        rest, new = [x for x in more(now) if x[1] != path], {}
        for file, title in zip(files, titles):
            if now[file] == path:
                name, other = rest.pop(0) if rest else (titles[title], files[file])
                new |= {file: other, title: cut(name, room)}
        if rest != more(now):
            new["more"] = "\n".join(map("=".join, rest))
        if new:
            change(app, **new)


try:
    if what == "up":
        sys.exit(0 if "status" in screens() else 2)
    elif what == "alone":
        call("/health")
    elif what == "address":
        print(screens()["status"]["url"])
    elif what == "language":
        change("status", lang=args[0])
    elif what == "kuma":
        url, slug = args
        page = json.load(urlopen(f"{url.rstrip('/')}/api/status-page/{quote(slug, safe='')}", timeout=10))
        for group in page["publicGroupList"]:
            for monitor in group["monitorList"]:
                print(monitor["name"])
    elif what == "setup":
        url, slug, monitor = args
        now = screens()
        for app in ("status", "internet", "clock", "anomaly"):
            if not now[app]["url"]:
                watch = {"monitor": monitor} if monitor and "monitor" in now[app] else {}
                change(app, url=url, slug=slug, **watch)
    elif what == "check":
        said = call("/apps/homelab_status/actions/check", {"lang": args[0]}, "POST", 60)["result"]
        print(*said["lines"], sep="\n")
        sys.exit(3 if said["wrong"] else 0)
    elif what == "point":
        point(*args)
    elif what == "forget":
        forget(*args)
except (OSError, ValueError, KeyError, TypeError) as error:
    unknown = getattr(error, "code", 0) in (400, 404)  # such as `check`, in screens that do not have it
    sys.exit(f"  {error}" if what == "kuma" else 2 if unknown else 1)
EOF
}

wait_for() { # up or alone
  TRY=0
  while :; do
    api "$1" && return 0
    [ $? != 2 ] && [ "$TRY" -lt 60 ] || return 1
    TRY=$((TRY + 1))
    sleep 1
  done
}

put() { # a folder with the screens; an empty one only takes away what is there
  for PART in homelab.py homelab_screens; do
    rm -rf "${PLUGINS:?}/$PART"
    [ ! -e "$1/$PART" ] || {
      cp -R "$1/$PART" "$PLUGINS/"
      chown -R --reference="$PLUGINS" "$PLUGINS/$PART"
    }
  done
}

put_back() {
  SWAPPING=
  say "Something went wrong. Putting back what was there..." "Algo deu errado. Devolvendo o que estava lá..."
  systemctl stop "$SERVICE" || :
  put "$DATA/now" || :
  systemctl start "$SERVICE" || :
  if wait_for alone; then
    rm -rf "$DATA/now"
    say "DeskDot is running again, as it was before." "O DeskDot voltou a funcionar, como estava antes."
  else
    say "DeskDot did not answer. See: journalctl -u $SERVICE" "O DeskDot não respondeu. Veja: journalctl -u $SERVICE"
  fi
}

swap() { # puts the screens of a folder in place of the ones of now, which become the previous ones
  rm -rf "$DATA/now"
  mkdir "$DATA/now"
  for PART in homelab.py homelab_screens; do
    [ ! -e "$PLUGINS/$PART" ] || cp -R "$PLUGINS/$PART" "$DATA/now/"
  done
  SWAPPING=1
  systemctl stop "$SERVICE"
  put "$1"
  systemctl start "$SERVICE"
  wait_for up || exit 1 # finish() puts everything back
  SWAPPING=
  rm -rf "$DATA/previous"
  mv "$DATA/now" "$DATA/previous"
}

save_panel() { # the version that is there now, and the one before
  printf 'LANGUAGE=%s\nVERSION=%s\nPREVIOUS=%s\n' "$TONGUE" "$1" "$2" > "$CONF/panel.conf"
}

same_screens() {
  cmp -s "$TMP/new/homelab.py" "$PLUGINS/homelab.py" &&
    diff -r -x __pycache__ "$TMP/new/homelab_screens" "$PLUGINS/homelab_screens" > /dev/null 2>&1
}

# ---------------------------------------------------------------- on the DeskDot machine
install_screens() {
  FIRST=
  [ -f "$CONF/panel.conf" ] || { FIRST=1 && ask_language; }
  find_deskdot
  say "DeskDot $DESKDOT found, with its screens in $PLUGINS" "DeskDot $DESKDOT encontrado, com as telas em $PLUGINS"

  mkdir "$TMP/new"
  if [ -n "$HERE" ]; then
    cp -R "$HERE/plugins/homelab.py" "$HERE/plugins/homelab_screens" "$TMP/new/"
  else
    get homelab.zip "$TMP/homelab.zip"
    "$PY" -m zipfile -e "$TMP/homelab.zip" "$TMP/new"
  fi
  chmod -R a+rX "$TMP"
  as_owner env PYTHONDONTWRITEBYTECODE=1 "$PY" -W ignore - "$TMP/new" << 'EOF' ||
import sys
from pathlib import Path

from deskdot.apps import load_plugins

sys.exit(load_plugins(Path(sys.argv[1])) != ["homelab"])
EOF
    die "These screens do not work in DeskDot $DESKDOT. Nothing was changed." \
      "Estas telas não funcionam no DeskDot $DESKDOT. Nada foi mudado."

  mkdir -p "$CONF" "$DATA"
  if same_screens && api up; then
    say "The screens are already the ones of $VERSION." "As telas já são as da $VERSION."
    save_panel "$VERSION" "$(saved PREVIOUS panel)"
  else
    swap "$TMP/new"
    say "Screens of $VERSION installed." "Telas da $VERSION instaladas."
    [ ! -f "$DATA/previous/homelab.py" ] ||
      say "To go back to the ones before, run this script with: undo" "Para voltar às de antes, rode este script com: undo"
    save_panel "$VERSION" "$(saved VERSION panel)"
  fi

  if [ -z "$(api address)" ]; then
    [ -z "$FIRST" ] || api language "$TONGUE" || :
    connect_kuma
  fi
  say "Done. Now add the screens you want to the playlist, in the DeskDot studio.
To show the numbers of a server, run this script there with: server" \
    "Pronto. Agora ponha as telas que quiser na playlist, no painel do DeskDot.
Para mostrar os números de um servidor, rode este script nele com: server"
}

undo() {
  [ -f "$DATA/previous/homelab.py" ] ||
    die "There is no previous version here. Nothing was changed." "Não há uma versão anterior aqui. Nada foi mudado."
  find_deskdot
  swap "$DATA/previous"
  save_panel "$(saved PREVIOUS panel)" "$(saved VERSION panel)"
  OLD=$(saved VERSION panel) # unknown if they were installed by hand
  say "Back to the screens ${OLD:+of }${OLD:-from before}. To undo this, run it again." \
    "De volta às telas ${OLD:+da }${OLD:-de antes}. Para desfazer isto, rode de novo."
}

connect_kuma() {
  while :; do
    ask HOMELAB_KUMA "Uptime Kuma status page, such as http://kuma.local:3001/status/default (Enter = later)" \
      "Página de status do Uptime Kuma, como http://kuma.local:3001/status/default (Enter = depois)" ""
    [ -n "$ANSWER" ] || return 0
    URL=${ANSWER%/} SLUG=default
    case $URL in *://*) ;; *) URL=http://$URL ;; esac
    case $URL in */status/*) SLUG=${URL##*/status/} URL=${URL%/status/*} ;; esac
    if MONITORS=$(api kuma "$URL" "$SLUG" 2>&1); then break; fi
    say "I could not read that status page. Is it public?" "Não consegui ler essa página de status. Ela é pública?"
    printf '%s\n' "$MONITORS" | tail -n 1
    [ -n "$TTY" ] && [ -z "${HOMELAB_KUMA:-}" ] || return 0
  done
  MONITOR=$(printf '%s\n' "$MONITORS" | grep -ixm 1 internet || :)
  if [ -z "$MONITOR" ]; then
    printf '%s\n' "$MONITORS" | sed 's/^/  /'
    ask HOMELAB_MONITOR "Which one shows if your internet is up? (Enter = none)" \
      "Qual deles mostra se a internet está no ar? (Enter = nenhum)" ""
    MONITOR=$(printf '%s\n' "$MONITORS" | grep -ixFm 1 -e "$ANSWER" || :)
    [ -z "$ANSWER" ] || [ -n "$MONITOR" ] || say "There is no \"$ANSWER\" in that page." "Não há \"$ANSWER\" nessa página."
  fi
  api setup "$URL" "$SLUG" "$MONITOR" ||
    die "DeskDot did not take that address. Set it in the studio." "O DeskDot não aceitou esse endereço. Preencha no painel."
  say "Status, Internet, Clock and Anomaly are connected to Uptime Kuma." \
    "Status, Internet, Clock e Anomaly ligadas ao Uptime Kuma."
}

allow_server() {
  NAME=${1:-} KEY=${2:-}
  { valid_name "$NAME" && printf '%s\n' "$KEY" | grep -qxE 'ssh-ed25519 [A-Za-z0-9+/=]{60,80}'; } ||
    die "Copy the whole line that the server showed." "Copie a linha inteira que o servidor mostrou."
  find_deskdot
  api up || die "Install the screens here first." "Instale antes as telas aqui."
  KEYS=$DATA/.ssh/authorized_keys FILE=$DATA/numbers/$NAME
  if grep -qs " homelab-$NAME\$" "$KEYS" && ! grep -qF " $KEY homelab-$NAME" "$KEYS"; then
    agree "There is already a server called $NAME here. Replace it?" "Já existe um servidor chamado $NAME aqui. Trocar?" n ||
      die "Nothing was changed. On the new server, choose another name." "Nada foi mudado. No servidor novo, escolha outro nome."
  fi
  id "$ACCOUNT" > /dev/null 2>&1 || {
    useradd --system --home-dir "$DATA" --shell /bin/sh "$ACCOUNT"
    usermod -p '*' "$ACCOUNT" # no password works, and it is not a locked account, which SSH may refuse
  }
  mkdir -p "$DATA/numbers" "$DATA/.ssh"
  chown "$ACCOUNT:" "$DATA/numbers"
  [ ! -f "$KEYS" ] || sed -i -e "/ homelab-$NAME\$/d" -e "\\| $KEY |d" "$KEYS"
  # this key can only write one small file, and the folder of the keys belongs to root
  printf 'restrict,command="umask 022; head -c 20000 > %s.new && mv -f %s.new %s.json" %s homelab-%s\n' \
    "$FILE" "$FILE" "$FILE" "$KEY" "$NAME" >> "$KEYS"
  say "$NAME can send its numbers now." "$NAME já pode enviar os números."
  SHOWN=$(api point "$NAME" "$FILE.json" | tr '\n' ' ')
  if [ -n "$SHOWN" ]; then
    say "These screens show it: $SHOWN" "Estas telas mostram ele: $SHOWN"
  else
    say "Your screens already had other files. To show this one, use $FILE.json" \
      "Suas telas já tinham outros arquivos. Para mostrar este, use $FILE.json"
  fi
  ssh_accepts || :
}

ssh_accepts() { # the servers come in through SSH
  GOOD=0
  systemctl is-active -q ssh sshd ssh.socket sshd.socket || {
    GOOD=1
    say "! SSH is off here, and the numbers come through it. Install and turn on: openssh-server" \
      "! O SSH está desligado aqui, e os números chegam por ele. Instale e ligue: openssh-server"
  }
  LIMITS=$(sshd -T 2> /dev/null | grep -iE '^(allowusers|allowgroups) ' || :)
  case $LIMITS in
    "" | *"$ACCOUNT"*) ;;
    *)
      GOOD=1
      say "! Your SSH only accepts some users. Add $ACCOUNT to: ${LIMITS%% *}" \
        "! Seu SSH só aceita alguns usuários. Inclua $ACCOUNT em: ${LIMITS%% *}"
      ;;
  esac
  return "$GOOD"
}

# ---------------------------------------------------------------- on a server
lower() { printf '%s\n' "$1" | tr '[:upper:]' '[:lower:]'; }
valid_name() { printf '%s\n' "$1" | grep -qxE '[a-z0-9][a-z0-9-]{0,19}'; }

OPTIONS="-T -i $CONF/key -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=5"
# the first answer from that address is the one it trusts from now on
OPTIONS="$OPTIONS -o UserKnownHostsFile=$CONF/known_hosts -o StrictHostKeyChecking=accept-new"

send() {
  # shellcheck disable=SC2029,SC2086 # one word for each option
  "$LIB/host-metrics.sh" "$DISK" "$BACKUPS" | ssh $OPTIONS "$ACCOUNT@$PANEL"
}

install_server() {
  command -v ssh > /dev/null || die "Install the SSH client first: openssh-client" "Instale antes o SSH: openssh-client"
  [ -f "$CONF/server.conf" ] || ask_language
  PANEL=$(saved PANEL server)
  [ -n "$PANEL" ] || [ ! -f "$CONF/panel.conf" ] || PANEL=localhost
  ask HOMELAB_PANEL "Address of the DeskDot machine" "Endereço da máquina do DeskDot" "$PANEL"
  PANEL=$ANSWER
  printf '%s\n' "$PANEL" | grep -qxE '[A-Za-z0-9][A-Za-z0-9.:-]*' ||
    die "I need its name or IP address." "Preciso do nome ou do endereço IP dela."
  NAME=$(saved NAME server)
  ask HOMELAB_NAME "Short name of this server" "Nome curto deste servidor" \
    "${NAME:-$(lower "$(uname -n)" | cut -d. -f1 | tr -cd 'a-z0-9-' | cut -c1-20)}"
  NAME=$(lower "$ANSWER")
  valid_name "$NAME" || die "Use up to 20 letters, numbers and dashes." "Use até 20 letras, números e traços."
  BACKUPS=$(saved BACKUPS server)
  # on Proxmox, only if it has any: with no file, the screen would say that there was never a backup
  if [ ! -f "$CONF/server.conf" ] && ls /var/lib/vz/dump/*.zst > /dev/null 2>&1; then BACKUPS='/var/lib/vz/dump/*.zst'; fi
  ask HOMELAB_BACKUPS "Backup files, to show when the last one was made (- = none)" \
    "Arquivos de backup, para mostrar quando foi o último (- = nenhum)" "${BACKUPS:--}"
  BACKUPS=${ANSWER#-}
  DISK=${HOMELAB_DISK:-$(saved DISK server)}
  DISK=${DISK:-/}

  get scripts/host-metrics.sh "$TMP/host-metrics.sh"
  get scripts/disk-health.sh "$TMP/disk-health.sh"
  get scripts/disk-alert.sh "$TMP/disk-alert.sh"
  mkdir -p "$LIB" "$CONF"
  install -m 755 "$TMP/host-metrics.sh" "$LIB/host-metrics.sh"
  if real_disks; then
    install -m 755 "$TMP/disk-health.sh" "$TMP/disk-alert.sh" "$LIB"
    alert
  else
    rm -f "$LIB/disk-health.sh" "$LIB/disk-alert.sh"
  fi
  WAS=$(saved NAME server)
  if [ -n "$WAS" ] && [ "$WAS" != "$NAME" ]; then
    rm -f "$CONF/key" "$CONF/key.pub" # the DeskDot machine knows the old name by this key
    say "To take the old name away, on the DeskDot machine, run this script with: remove $WAS" \
      "Para tirar o nome antigo, na máquina do DeskDot, rode este script com: remove $WAS"
  fi
  [ -f "$CONF/key" ] || ssh-keygen -q -t ed25519 -N '' -C "homelab-$NAME" -f "$CONF/key"
  # read at each run: a change here works right away
  printf 'LANGUAGE=%s\nVERSION=%s\nPANEL=%s\nNAME=%s\nDISK=%s\nBACKUPS=%s\n' \
    "$TONGUE" "$VERSION" "$PANEL" "$NAME" "$DISK" "$BACKUPS" > "$CONF/server.conf"
  rm -f "$CONF/known_hosts"

  pair
  write_units
  systemctl daemon-reload
  systemctl enable -q --now homelab-screens.timer
  systemctl start homelab-screens.service ||
    die "The first send failed. See: journalctl -u homelab-screens" \
      "O primeiro envio falhou. Veja: journalctl -u homelab-screens"
  say "Done: $NAME sends its numbers every 30 seconds. To change the disk or the backups, edit $CONF/server.conf" \
    "Pronto: $NAME envia os números a cada 30 segundos. Para mudar o disco ou os backups, edite $CONF/server.conf"
  if systemctl is-enabled -q homelab-metrics.timer 2> /dev/null; then
    say "The one you set up by hand is still on. To turn it off: systemctl disable --now homelab-metrics.timer" \
      "O que você configurou na mão continua ligado. Para desligar: systemctl disable --now homelab-metrics.timer"
  fi
}

real_disks() { # a virtual machine has none to look after
  systemd-detect-virt -q 2> /dev/null && return 1
  # the same ones that disk-health.sh reads
  lsblk -dnro NAME,TYPE,TRAN 2> /dev/null | grep -E '^(sd|nvme).* disk' | grep -qv ' usb$' || return 1
  command -v smartctl > /dev/null && return 0
  if command -v apt-get > /dev/null &&
    agree "Install smartmontools, to show the health of the disks?" \
      "Instalar o smartmontools, para mostrar a saúde dos discos?" y; then
    install_smartmontools > /dev/null || { apt-get update -qq && install_smartmontools > /dev/null; } || :
  fi
  command -v smartctl > /dev/null && return 0
  say "Without smartmontools, the health of the disks is left out." "Sem o smartmontools, a saúde dos discos fica de fora."
  return 1
}

install_smartmontools() { DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends smartmontools; }

alert() { # Uptime Kuma warns the phone when a disk gets worse, or when this server says nothing for 2 hours
  if [ -z "${HOMELAB_PUSH:-}" ] && [ -s "$CONF/disk-alert" ]; then
    write_alert_units
    return 0
  fi
  # the one that was set up by hand stays
  [ ! -e /etc/homelab-disk-alert ] && command -v curl > /dev/null || return 0
  [ -z "$TTY" ] || say "
Uptime Kuma can warn your phone when a disk gets worse. Create a monitor there, of the type Push, with a heartbeat
interval of 7200 seconds, and copy its address." "
O Uptime Kuma pode avisar seu celular quando um disco piorar. Crie um monitor lá, do tipo Push, com intervalo de
7200 segundos, e copie o endereço dele."
  while :; do
    ask_secret HOMELAB_PUSH "Push address, which does not show up here (Enter = no)" \
      "Endereço push, que não aparece aqui (Enter = não)" ""
    [ -n "$ANSWER" ] || return 0
    PUSH=${ANSWER%%\?*}
    if printf '%s\n' "$PUSH" | grep -qxE 'https?://[A-Za-z0-9._:/@%-]+/api/push/[A-Za-z0-9_-]+'; then
      (umask 077 && printf '%s\n' "$PUSH" > "$CONF/disk-alert.new")
      mv "$CONF/disk-alert.new" "$CONF/disk-alert"
      if SAID=$("$LIB/disk-alert.sh" now 2>&1); then
        write_alert_units
        say "Uptime Kuma got it: $SAID. To see the alert on your phone, run: $LIB/disk-alert.sh test" \
          "O Uptime Kuma recebeu: $SAID. Para ver o aviso no celular, rode: $LIB/disk-alert.sh test"
        return 0
      fi
      rm -f "$CONF/disk-alert"
      say "Uptime Kuma did not take it: $SAID" "O Uptime Kuma não aceitou: $SAID"
    else
      say "That is not the address of a Push monitor, such as http://kuma.local:3001/api/push/..." \
        "Esse não é o endereço de um monitor Push, como http://kuma.local:3001/api/push/..."
    fi
    [ -n "$TTY" ] && [ -z "${HOMELAB_PUSH:-}" ] || return 0
  done
}

write_alert_units() {
  cat > "$UNIT-alert.service" << EOF
[Unit]
Description=Tell Uptime Kuma how the disks are

[Service]
Type=oneshot
ExecStart=$LIB/disk-alert.sh
EOF
  cat > "$UNIT-alert.timer" << EOF
[Unit]
Description=Check the disks every hour

[Timer]
OnBootSec=6min
OnUnitActiveSec=1h

[Install]
WantedBy=timers.target
EOF
  systemctl daemon-reload
  systemctl enable -q --now homelab-screens-alert.timer
}

pair() {
  WHY=$(send 2>&1) && return 0
  PUBLIC=$(cut -d' ' -f1,2 "$CONF/key.pub")
  if [ "$PANEL" = localhost ] && [ -f "$CONF/panel.conf" ]; then
    allow_server "$NAME" "$PUBLIC"
    WHY=$(send 2>&1) && return 0
    die "$WHY" "$WHY"
  fi
  if [ -n "$HERE" ]; then LINE="sh install.sh"; else LINE="curl -fsSL $FILES/install.sh | sudo sh -s"; fi
  say "
On the DeskDot machine, paste this line, whole (as root, leave out sudo):
" "
Na máquina do DeskDot, cole esta linha inteira (como root, tire o sudo):
"
  printf "%s allow %s '%s'\n\n" "$LINE" "$NAME" "$PUBLIC"
  say "Waiting for it. To stop, press Ctrl+C; you can run this again later." \
    "Esperando. Para parar, aperte Ctrl+C; dá para rodar de novo depois."
  LEFT=${HOMELAB_WAIT:-900}
  SAID=
  while [ "$LEFT" -gt 0 ]; do
    sleep 3
    LEFT=$((LEFT - 5)) # a send takes 2 seconds
    WHY=$(send 2>&1) && return 0
    case $WHY in
      *"Permission denied"* | "$SAID") ;;
      *) printf '  %s\n' "$WHY" && SAID=$WHY ;; # such as a wrong address or a firewall
    esac
  done
  die "It was not allowed yet. Run this again after pasting that line." \
    "Ainda não foi autorizado. Rode de novo depois de colar a linha."
}

write_units() {
  cat > "$UNIT.service" << EOF
[Unit]
Description=Send the numbers of this server to the DeskDot screens
After=network-online.target

[Service]
Type=oneshot
TimeoutStartSec=30
EnvironmentFile=$CONF/server.conf
ExecStart=/bin/sh -c '$LIB/host-metrics.sh "\$\$DISK" "\$\$BACKUPS" | ssh $OPTIONS $ACCOUNT@"\$\$PANEL"'
EOF
  cat > "$UNIT.timer" << EOF
[Unit]
Description=Send the numbers of this server every 30 seconds

[Timer]
OnBootSec=60
OnUnitActiveSec=30
AccuracySec=1

[Install]
WantedBy=timers.target
EOF
}

# ---------------------------------------------------------------- checking, with nothing that a bug report cannot show
check() {
  WRONG='' HERE_IS=''
  if [ -f "$CONF/panel.conf" ] || [ "$(of_service LoadState)" = loaded ]; then
    HERE_IS=1
    check_screens || WRONG=1
  fi
  if [ -f "$CONF/server.conf" ]; then
    HERE_IS=1
    check_server || WRONG=1
  fi
  [ -n "$HERE_IS" ] || die "This script installed nothing here." "Este script não instalou nada aqui."
  [ -z "$WRONG" ] || die "The lines with ! need your attention." "As linhas com ! precisam da sua atenção."
  say "All is well." "Tudo certo."
}

check_screens() {
  GOOD_HERE=0 KEYS=$DATA/.ssh/authorized_keys
  find_deskdot
  api check "$TONGUE" || {
    GOOD_HERE=$?
    case $GOOD_HERE in
      1) say "! DeskDot does not answer. See: journalctl -u $SERVICE" \
        "! O DeskDot não responde. Veja: journalctl -u $SERVICE" ;;
      2) say "! The screens are not here, or are from before v1.6.0. To install the new ones, run this script alone." \
        "! As telas não estão aqui, ou são de antes da v1.6.0. Para instalar as novas, rode este script sozinho." ;;
    esac
  }
  [ -s "$KEYS" ] || return "$GOOD_HERE"
  # shellcheck disable=SC2013 # a name has no spaces
  for NAME in $(sed -n 's/.* homelab-//p' "$KEYS"); do
    [ -f "$DATA/numbers/$NAME.json" ] || {
      GOOD_HERE=1
      say "! Server $NAME: allowed, but it has not sent anything yet" \
        "! Servidor $NAME: autorizado, mas ainda não enviou nada"
    }
  done
  ssh_accepts || GOOD_HERE=1
  return "$GOOD_HERE"
}

field() { printf '%s\n' "$NUMBERS" | sed -n "s/.*\"$1\":\([0-9][0-9]*\).*/\1/p"; }

check_server() {
  GOOD_HERE=0
  PANEL=$(saved PANEL server) NAME=$(saved NAME server) DISK=$(saved DISK server) BACKUPS=$(saved BACKUPS server)
  SCRIPTS=$(saved VERSION server)
  say "Server $NAME, with the scripts of $SCRIPTS" "Servidor $NAME, com os scripts da $SCRIPTS"
  [ "$SCRIPTS" = "$VERSION" ] ||
    say "  To update them to $VERSION, run this script with: server" "  Para passar para a $VERSION, rode este script com: server"
  NUMBERS=$("$LIB/host-metrics.sh" "$DISK" "$BACKUPS" || :)
  CPU=$(field cpu) RAM=$(field ram) USED=$(field disk) HOT=$(field temp) LAST=$(field backup)
  say "  CPU ${CPU:---}%, RAM ${RAM:---}%, disk ${USED:---}%, temperature ${HOT:---}" \
    "  CPU ${CPU:---}%, RAM ${RAM:---}%, disco ${USED:---}%, temperatura ${HOT:---}"
  if [ -n "$LAST" ]; then
    LAST=$(date -d "@$LAST" '+%Y-%m-%d %H:%M')
    say "  Last backup: $LAST" "  Último backup: $LAST"
  elif [ -n "$BACKUPS" ]; then
    GOOD_HERE=1
    say "! No backup file in $BACKUPS" "! Nenhum arquivo de backup em $BACKUPS"
  fi
  if [ -x "$LIB/disk-alert.sh" ]; then
    DISKS=$("$LIB/disk-alert.sh" look || :)
    case $DISKS in
      "up "*) say "  Disks: ${DISKS#* }" "  Discos: ${DISKS#* }" ;;
      *)
        GOOD_HERE=1
        say "! Disks: ${DISKS#* }" "! Discos: ${DISKS#* }"
        ;;
    esac
  fi
  if [ -s "$CONF/disk-alert" ]; then
    if ! systemctl is-active -q homelab-screens-alert.timer; then
      GOOD_HERE=1
      say "! The phone alert is off. To turn it on: systemctl enable --now homelab-screens-alert.timer" \
        "! O aviso no celular está desligado. Para ligar: systemctl enable --now homelab-screens-alert.timer"
    elif systemctl is-failed -q homelab-screens-alert.service; then
      GOOD_HERE=1
      say "! The last phone alert did not reach Uptime Kuma. See: journalctl -u homelab-screens-alert" \
        "! O último aviso no celular não chegou ao Uptime Kuma. Veja: journalctl -u homelab-screens-alert"
    else
      say "  The phone alert is on." "  O aviso no celular está ligado."
    fi
  fi
  # shellcheck disable=SC2029,SC2086 # one word for each option
  if WHY=$(printf '%s\n' "$NUMBERS" | ssh $OPTIONS "$ACCOUNT@$PANEL" 2>&1); then
    say "  The numbers arrive at the DeskDot machine." "  Os números chegam na máquina do DeskDot."
  else
    GOOD_HERE=1
    WHY=$(printf '%s\n' "$WHY" | tail -n 1 | sed -E -e "s/\b$PANEL\b/***/g" -e 's/[0-9]{1,3}(\.[0-9]{1,3}){3}/***/g' \
      -e 's/([0-9A-Fa-f]{0,4}:){2,}[0-9A-Fa-f]*/***/g')
    say "! The numbers do not arrive at the DeskDot machine: $WHY" "! Os números não chegam na máquina do DeskDot: $WHY"
  fi
  systemctl is-active -q homelab-screens.timer || {
    GOOD_HERE=1
    say "! It does not send on its own. To turn it on: systemctl enable --now homelab-screens.timer" \
      "! Ele não envia sozinho. Para ligar: systemctl enable --now homelab-screens.timer"
  }
  return "$GOOD_HERE"
}

# ---------------------------------------------------------------- taking it away
remove_server() {
  KEYS=$DATA/.ssh/authorized_keys FILE=$DATA/numbers/$1
  if ! valid_name "$1" || ! grep -qs " homelab-$1\$" "$KEYS"; then
    die "There is no server called $1 here." "Não há um servidor chamado $1 aqui."
  fi
  OWN=$(cut -d' ' -f2 "$CONF/key.pub" 2> /dev/null || :) # this machine can be one of its servers
  [ -z "$OWN" ] || ! grep -qF " $OWN homelab-$1" "$KEYS" || stop_sending
  sed -i "/ homelab-$1\$/d" "$KEYS"
  rm -f "$FILE.json" "$FILE.new"
  find_deskdot
  api forget "$FILE.json" || :
  if [ ! -s "$KEYS" ]; then # it was the last one
    remove_account
    rm -rf "$DATA/.ssh"
    rmdir "$DATA/numbers" "$DATA" 2> /dev/null || :
  fi
  say "$1 can no longer send its numbers." "$1 não pode mais enviar os números."
}

remove_account() { # its last login takes a few seconds to end
  TRY=0
  while id "$ACCOUNT" > /dev/null 2>&1 && [ "$TRY" -lt 15 ]; do
    loginctl terminate-user "$ACCOUNT" 2> /dev/null || :
    userdel "$ACCOUNT" 2> /dev/null || sleep 1
    TRY=$((TRY + 1))
  done
}

stop_sending() {
  systemctl disable -q --now homelab-screens.timer || :
  [ ! -f "$UNIT-alert.timer" ] || {
    systemctl disable -q --now homelab-screens-alert.timer || :
    say "Now delete the Push monitor in Uptime Kuma, or it will warn that this server stopped." \
      "Agora apague o monitor Push no Uptime Kuma, senão ele vai avisar que este servidor parou."
  }
  rm -f "$UNIT.service" "$UNIT.timer" "$UNIT-alert.service" "$UNIT-alert.timer"
  systemctl daemon-reload
  rm -rf "$LIB" "$CONF/server.conf" "$CONF/key" "$CONF/key.pub" "$CONF/known_hosts" "$CONF/disk-alert"
  rmdir "$CONF" 2> /dev/null || :
}

remove() {
  if [ -n "${1:-}" ]; then
    remove_server "$(lower "$1")" # the screens show it in capitals
    return 0
  fi
  [ -d "$CONF" ] || die "This script installed nothing here." "Este script não instalou nada aqui."
  agree "Remove what this script installed on this machine?" \
    "Remover o que este script instalou nesta máquina?" n ||
    die "Nothing was changed." "Nada foi mudado."
  if [ -f "$CONF/server.conf" ]; then
    NAME=$(saved NAME server)
    stop_sending
    [ -f "$CONF/panel.conf" ] || say "This server stopped sending. On the DeskDot machine, run this script with: remove $NAME" \
      "Este servidor parou de enviar. Na máquina do DeskDot, rode este script com: remove $NAME"
  fi
  if [ -f "$CONF/panel.conf" ]; then
    if [ "$(of_service LoadState)" = loaded ]; then
      find_deskdot
      # shellcheck disable=SC2013 # a name has no spaces
      for NAME in $(sed -n 's/.* homelab-//p' "$DATA/.ssh/authorized_keys" 2> /dev/null); do
        api forget "$DATA/numbers/$NAME.json" || : # its file goes away too
      done
      trap '' INT TERM HUP PIPE # DeskDot must not stay stopped
      systemctl stop "$SERVICE"
      rm -rf "$PLUGINS/homelab.py" "$PLUGINS/homelab_screens"
      systemctl start "$SERVICE"
    fi
    remove_account
    rm -rf "$DATA" "$CONF/panel.conf"
    say "Screens removed. DeskDot keeps their settings, in case you install them again." \
      "Telas removidas. O DeskDot guarda os ajustes delas, caso você instale de novo."
  fi
  rmdir "$CONF" 2> /dev/null || :
}

# ---------------------------------------------------------------- the start
main() {
  TMP='' SWAPPING='' HIDDEN='' HERE='' TTY=''
  umask 022
  choose_language
  [ "$(id -u)" = 0 ] || die "Run this as root, or with sudo." "Rode como root, ou com sudo."
  command -v systemctl > /dev/null || die "This needs a Linux with systemd." "Isto precisa de um Linux com systemd."
  if (: < /dev/tty) 2> /dev/null; then TTY=1; fi
  # from a copy of the project, use that copy instead of downloading
  case $0 in
    install.sh | */install.sh)
      HERE=$(cd "$(dirname "$0")" && pwd)
      [ -f "$HERE/plugins/homelab.py" ] || HERE=
      ;;
  esac
  TMP=$(mktemp -d)
  trap finish EXIT
  trap 'exit 1' INT TERM HUP PIPE
  case ${1:-} in
    "") install_screens ;;
    server) install_server ;;
    check) check ;;
    undo) undo ;;
    allow) allow_server "${2:-}" "${3:-}" ;;
    remove) remove "${2:-}" ;;
    *) die "Use: install.sh [server | check | undo | allow NAME KEY | remove [NAME]]" \
      "Use: install.sh [server | check | undo | allow NOME CHAVE | remove [NOME]]" ;;
  esac
}

main "$@" # the last line: a download cut in half does nothing
