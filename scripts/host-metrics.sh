#!/bin/sh
# Prints CPU, RAM, disk and temperature of this machine as one JSON line.
# usage: host-metrics.sh [disk path, default /] ['backup files', such as '/var/lib/vz/dump/*.zst']
# With backup files, it adds when the newest one was written; null = there is none.
# With disk-health.sh in the same folder, it adds the health of the disks, read again every 30 minutes.
# That part needs root; without it, the other numbers are still printed.
cpu() { awk '/^cpu /{print $2+$3+$4+$5+$6+$7+$8+$9, $5+$6}' /proc/stat; }
a=$(cpu); sleep 2; b=$(cpu)
CPU=$(echo "$a $b" | awk '{t=$3-$1; print (t>0 ? int(100*(t-($4-$2))/t+.5) : 0)}')
RAM=$(awk '/^MemTotal/{t=$2} /^MemAvailable/{a=$2} END{print int(100*(t-a)/t+.5)}' /proc/meminfo)
DISK=$(df -P "${1:-/}" 2>/dev/null | awk 'NR==2{print int($5)}')
TEMP=
for h in /sys/class/hwmon/hwmon*; do
  case "$(cat "$h/name" 2>/dev/null)" in
    coretemp|k10temp|zenpower|cpu_thermal)
      # the first is of the whole processor; an Intel from before 2011 only has the ones of the cores, from the second on
      TEMP=$(cat "$h/temp1_input" "$h/temp2_input" 2>/dev/null | awk 'NR==1{print int($1/1000+.5)}'); break ;;
  esac
done
DISKS=
H=$(dirname "$0")/disk-health.sh C=/run/homelab-disks.json
if [ -x "$H" ] && [ -w "${C%/*}" ]; then
  if [ -z "$(find "$C" -mmin -30 2>/dev/null)" ]; then
    # a disk that hangs must not hold back the other numbers
    if timeout 12 "$H" > "$C.$$"; then mv "$C.$$" "$C"; else rm -f "$C.$$"; : > "$C"; fi
  fi
  DISKS=$(cat "$C" 2>/dev/null)
  DISKS=${DISKS:+",\"disks\":$DISKS"}
fi
BACKUP=
if [ -n "$2" ]; then
  # shellcheck disable=SC2012,SC2086 # $2 can be a pattern; stat gives only the date
  BACKUP=$(stat -c %Y $2 2>/dev/null | sort -n | tail -n 1)
  BACKUP=",\"backup\":${BACKUP:-null}"
fi
printf '{"cpu":%s,"ram":%s,"disk":%s,"temp":%s%s%s}\n' "$CPU" "$RAM" "${DISK:-null}" "${TEMP:-null}" "$BACKUP" "$DISKS"
