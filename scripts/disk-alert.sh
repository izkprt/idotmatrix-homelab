#!/bin/sh
# Tells an Uptime Kuma "Push" monitor how the disks are, so that Kuma warns your phone when one gets worse.
# Needs curl, and disk-health.sh in the same folder.
# usage: disk-alert.sh          red on Homelab Disks, or not answering = down
#        disk-alert.sh test     sends a made-up failure
#        disk-alert.sh now      the same as the first, but it does not try again
#        disk-alert.sh look     only prints it, and sends nothing
# The push address works like a password, so it stays in a file only root reads: the one of the installer, or
# /etc/homelab-disk-alert

# One line: "up" or "down", and what to say. Same rule and same % as the panel (rules.py).
look() {
  timeout 60 "$(dirname "$0")/disk-health.sh" | awk '
    function has(key) {return match($0, "\"" key "\":[^,]*") ? substr($0, RSTART + length(key) + 3, RLENGTH - length(key) - 3) : ""}
    function lose(key, weight, limit,  part) {part = has(key) % 65536 * weight; health *= 1 - (part > limit ? limit : part) / 100}
    function say(text) {what = what (what == "" ? "" : ", ") text}
    BEGIN {RS = "}"}
    !/"type"/ {next}
    {
      type = has("type"); gsub(/"/, "", type); life = has("life"); what = ""; health = 100; seen++
      if (/"gone":true/) {bad = bad "; " type " is missing"; next}
      if (has("ok") == "null") {bad = bad "; " type " does not answer"; next}
      if (life != "null") health = life
      else {lose("bad", 1, 70); lose("spin", 3, 60); lose("events", .6, 30); lose("pending", .6, 48); lose("offline", 1, 70)}
      health = int(health + 1e-6)
      if (has("ok") == "false") say("failed SMART")
      if (life != "null") {if (health <= 10) say("worn out")}
      else {
        if (has("new") > 0) say(has("new") " new bad sectors")
        if (has("pending") > 0) say(has("pending") " pending sectors")
        if (health < 50) say("low health")
      }
      if (what != "") bad = bad "; " type " " health "%: " what; else good = good "; " type " " health "%"
    }
    END {if (!seen) print "down could not read the disks"; else print (bad != "" ? "down" substr(bad, 2) : "up" substr(good, 2))}'
}

[ "$1" != look ] || { look; exit; }

for CONF in /etc/homelab-screens/disk-alert /etc/homelab-disk-alert; do [ ! -s "$CONF" ] || break; done
URL=$(sed 's/?.*//; q' "$CONF" 2>/dev/null)
[ -n "$URL" ] || { echo "Put the push address of the monitor in $CONF" >&2; exit 1; }

RETRY=
case $1 in
  test) SAY="down test, ignore it" ;;
  now) SAY=$(look) ;;
  *)
    SAY=$(look)
    # look twice before scaring anyone
    [ "${SAY%% *}" = up ] || { sleep 60; SAY=$(look); }
    # Kuma can take minutes to come back after a restart
    RETRY="--retry 24 --retry-delay 15 --retry-max-time 360 --retry-all-errors"
    ;;
esac
# the address goes through stdin, to stay out of the process list
# shellcheck disable=SC2086 # one word for each option
printf 'url = "%s"\n' "$URL" | curl -K - -fsS -G -m 15 $RETRY -o /dev/null \
  --data-urlencode "status=${SAY%% *}" --data-urlencode "msg=${SAY#* }" || exit 1
echo "$SAY"
