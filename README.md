# Homelab screens for iDotMatrix

[Português](README.pt-BR.md)

Your homelab status on a 32x32 iDotMatrix Bluetooth panel. A plugin for [DeskDot](https://github.com/shivpatel2468/idotmatrix).

![Photos of the panel showing services, clock, two hosts, disks, backups, AdGuard, new media and weather](docs/panel.jpg)

![Clock, status, internet with speed test, two hosts, one host, disks, backups, weather, downloads, watching, new media, AdGuard, slow internet, hot server, disks with new defects, late backups, a service down for 58 minutes, a certificate about to end](docs/screens.png)

| Screen | Shows | Data from |
| --- | --- | --- |
| Homelab Clock | date, time, temperature outside and one dot per service | Uptime Kuma, Open-Meteo |
| Homelab Status | services up / total from Uptime Kuma, one dot per service; how long one has been down | Uptime Kuma |
| Homelab Internet | latency of one Kuma monitor and its recent history; optionally the last download and upload | Uptime Kuma, Speedtest Tracker |
| Homelab Host | CPU, RAM, disk and temperature of a server | your server |
| Homelab Two Hosts | the same numbers of all your servers, two side by side | your servers |
| Homelab Disks | health of every disk in %, by server; takes over the panel when one is failing | your servers |
| Homelab Backups | how long ago each server made its last backup; red when it is late | your servers |
| Homelab Weather | DeskDot's weather, with the condition in your language | Open-Meteo |
| Homelab Anomaly | high or unusual load, heat or latency, only while it lasts | your servers, Uptime Kuma |
| Homelab Downloads | what qBittorrent is downloading, speed and progress | qBittorrent |
| Homelab Watching | who is watching Jellyfin, and what | Jellyfin |
| Homelab New Media | films and episodes that just arrived in Jellyfin | Jellyfin |
| Homelab AdGuard | how much AdGuard Home blocked in the last 24 hours | AdGuard Home |

Want to see something else? You can [make your own screen](#your-own-screen), with or without code.

When a service goes down, the status screen takes over the panel for 10 minutes and then stays red in its turn (the
playlist must be running). **Hold the panel for** changes that time in Status, Disks, Backups and Anomaly; 0 holds until
it is solved. Alerts at the same time take turns, and a new one, or a disk that gets worse, takes over again.

If the data stops arriving, the screens say so instead of showing old numbers: within three minutes, or half an hour in New
Media. To know why, use [`check`](#if-something-is-wrong), or open that screen in the DeskDot studio: the reason is under
the preview.

Downloads, Watching, New Media and Anomaly are skipped in the playlist when there is nothing to show.
Only Downloads, Watching, New Media and the speed test need an API key, and AdGuard a password.

Your phone can also be warned [when a disk gets worse](#phone-alert-optional).

## Where the data comes from

| Source | What the screens read | How often |
| --- | --- | --- |
| Uptime Kuma | its public status page: state, latency and certificate of each service | 20 s |
| Your servers | a small JSON file that each one sends over SSH every 30 s: CPU, RAM, disk, temperature, SMART health of the disks and date of the last backup | 5 s |
| qBittorrent | the downloads in progress | 5 s |
| Jellyfin | who is watching; the newest films and episodes | 15 s; 10 min |
| AdGuard Home | total and blocked requests of the last 24 hours | 1 min |
| Speedtest Tracker | its last result; the screen does not start a test | 5 min |
| Open-Meteo | the weather, which DeskDot asks for | 10 min |
| GitHub | the number of the newest version of these screens | 24 h |

The screens only read, and only while one that needs that source is in use. Nothing is changed in your services. Only the
weather and the new version come from outside your network. For the weather, set your city in DeskDot, or it finds the place
by your IP address with ip-api.com. The new version can be [turned off](#install).

## You need

- a 32x32 iDotMatrix panel (its Bluetooth name starts with `IDM-`)
- a Linux machine with Bluetooth near it, running DeskDot (tested with 3.10.3 on Debian 13)
- Uptime Kuma with a public status page

Close the phone app: DeskDot has to hold the panel's connection.

## Install

1. Install DeskDot on a Linux machine with Bluetooth, near the panel, by following [its guide for an always-on
   service](https://github.com/shivpatel2468/idotmatrix/blob/main/docs/DEPLOY.md).
2. On that machine, run:

   ```bash
   curl -fsSL https://github.com/izkprt/idotmatrix-homelab/releases/latest/download/install.sh | sudo sh
   ```

3. In the DeskDot studio, add the screens you want to the playlist and press play.

It asks for the language and for your Uptime Kuma status page, installs the screens and restarts DeskDot. If they do not
work there, it puts back what you had. As root on a machine without `sudo`, use only `| sh`.

**To update**, run the same line again. Your settings are kept. **To remove** the screens, end it with
`| sudo sh -s remove`.

**New versions**: when all is well, Homelab Status shows `NEW` and the number of the version. It never updates by
itself. To stop asking GitHub, turn off **Tell when these screens have a new version** in its settings.

**To read it before running it**: `curl -fsSLO https://github.com/izkprt/idotmatrix-homelab/releases/latest/download/install.sh`, then
`less install.sh` and `sudo sh install.sh`.

**To go back** to the screens before the last update, end it with `| sudo sh -s undo`. Once more, and the new ones return.

The studio may refuse to open from another computer: see [Security](#security).

A new monitor shows up on its own once you add it to that status page in Uptime Kuma. There is room for 48 dots; above
that, the count and the alerts still work.

<details>
<summary>Without the installer, or with DeskDot on Windows or macOS</summary>

1. Download [`homelab.zip`](https://github.com/izkprt/idotmatrix-homelab/releases/latest/download/homelab.zip), unzip it into
   DeskDot's `plugins/` folder and restart DeskDot. The folder must have `homelab.py` and `homelab_screens` side by side.
2. In the DeskDot studio, open **Homelab Status**, **Homelab Internet** and **Homelab Clock** and set the Uptime Kuma address
   (`http://kuma.local:3001`) and the status page slug (the part after `/status/`). In **Homelab Internet**, also set the
   name of the monitor to follow. The language you choose in **Homelab Status**, English or Portuguese, is used by all
   the screens; each one can also have its own.

To update, unzip the new version over the old one and restart DeskDot. Your settings are kept.

</details>

### If something is wrong

On the DeskDot machine, or on a server that sends its numbers, run:

```bash
curl -fsSL https://github.com/izkprt/idotmatrix-homelab/releases/latest/download/install.sh | sudo sh -s check
```

It tests DeskDot, Uptime Kuma, each server and each service that you set up, and marks what is wrong with `!`. It changes
nothing, and shows no address, key or password, so you can paste what it says in a
[bug report](https://github.com/izkprt/idotmatrix-homelab/issues/new/choose).

### Certificates (optional)

Homelab Status can warn 7 days before an HTTPS certificate ends, so you notice a renewal that failed. In Uptime Kuma,
edit the status page and turn on **Show Certificate Expiry**. The number of days is in the settings of Homelab Status.

### Download and upload speed (optional)

In **Homelab Internet**, set the address of your [Speedtest Tracker](https://github.com/alexjustesen/speedtest-tracker)
(`http://speedtest.local`) and a token, made by an administrator there under **API Tokens** with only **Read results**.
It shows the last result in Mbit/s (`1.2` means 1.2 Gbit/s). A result older than 26 hours is hidden.

Versions before 1.17 also work without the token.

### Downloads, Watching, New Media and AdGuard (optional)

Set the address and the key of each one in the studio:

- **Homelab Downloads**: needs qBittorrent 5.2 or newer, which has API keys in the Web UI options.
- **Homelab Watching** and **Homelab New Media**: create the key in Jellyfin under Dashboard > API Keys. The same one
  works in both.
- **Homelab AdGuard**: your AdGuard Home user and password, because it has no API keys. Its statistics must be kept for
  24 hours or more.

DeskDot stores the keys in plain text in its `data/state.json` and masks them in the studio. Except for the speed test
token, each one gives full control of its service, so keep the DeskDot machine private.

### Your servers (optional)

**Homelab Host**, **Two Hosts**, **Disks**, **Backups** and **Anomaly** show the numbers of your Linux servers. On each
server, as root, run:

```bash
curl -fsSL https://github.com/izkprt/idotmatrix-homelab/releases/latest/download/install.sh | sudo sh -s server
```

It asks for the address of the DeskDot machine, a short name and where your backups are. Then it shows a line to paste on
the DeskDot machine, which lets this server in. No password is asked. From then on it sends its numbers every 30 seconds
over SSH.

Add as many servers as you want: they show up on their own. When they do not fit together, the screens show one page every
5 seconds, with failing disks and late backups first, and go on from there in their next turn.

**Homelab Host** shows only the first one. For the others, add it to the playlist once per server, each with its own file,
`/var/lib/homelab-screens/numbers/NAME.json`, and **Server name**.

To change the disk or the backups, edit `/etc/homelab-screens/server.conf`. To update, run the same line again. To stop,
run it with `remove` instead of `server`, and `remove NAME` on the DeskDot machine. Only what it remembers of each disk
stays, in `/var/lib/homelab-disks`, and `smartmontools`, if you let it install that.

The temperature works on Intel, AMD and Raspberry Pi. On another machine it shows `--`:
[tell us its sensor](https://github.com/izkprt/idotmatrix-homelab/issues/3).

<details>
<summary>Without the installer</summary>

The screens read a JSON file such as `{"cpu":12,"ram":40,"disk":55,"temp":48}`. Anything can write it. To send it from
another Linux server over SSH, download [the whole
project](https://github.com/izkprt/idotmatrix-homelab/archive/refs/heads/main.zip), because `homelab.zip` does not have
the `scripts` and `systemd` folders:

1. On the DeskDot machine, create `/var/lib/homelab`, writable by the SSH user.
2. On the server, copy `scripts/host-metrics.sh` to `/usr/local/bin/`, make it executable and create a key:
   `ssh-keygen -t ed25519 -N '' -f /root/.ssh/homelab-metrics`
3. On the DeskDot machine, add the public key to `~/.ssh/authorized_keys` like this, so it can only send the numbers:

   ```text
   restrict,command="cat > /var/lib/homelab/.host.tmp && mv /var/lib/homelab/.host.tmp /var/lib/homelab/host.json" ssh-ed25519 AAAA... homelab-metrics
   ```

4. On the server, connect once to accept the host key:
   `host-metrics.sh | ssh -i /root/.ssh/homelab-metrics user@panel-host`
5. Edit the disk path and the SSH destination in `systemd/homelab-metrics.service`, copy both unit files to
   `/etc/systemd/system/` and run `systemctl enable --now homelab-metrics.timer`.
6. In the studio, set the JSON file of **Homelab Host** to `/var/lib/homelab/host.json`.

For more servers, use one key and one JSON file each. The other screens have two fields for them, and **More servers** for
the rest: one on each line, as in `NAS=/var/lib/homelab/nas.json`.

</details>

### Disk health (optional)

The installer offers `smartmontools`, which reads the disks, on a server that is not a virtual machine. Without the
installer, install it, copy `scripts/disk-health.sh` next to `host-metrics.sh`, make it executable and point **Homelab
Disks** to the same JSON files as **Homelab Two Hosts**.

- **SSD**: the life left, as the disk reports it.
- **Hard drive**: they do not report it, so it is worked out from the defects with
  [Hard Disk Sentinel's published table](https://www.hdsentinel.com/help/en/52_cond.html).
- **Amber**: a hard drive below 80%, an SSD at 20% or less or with new defects, or a disk that does not answer.
- **Red**, and takes over the panel: SMART failed, a disk is missing, a hard drive below 50% or with new or pending bad
  sectors, or an SSD at 10% or less.

Took out a disk, or accept its new bad sectors? Delete its file in `/var/lib/homelab-disks` on the server. USB disks are
ignored. This is an estimate: keep backups.

### Phone alert (optional)

Uptime Kuma can warn your phone when a disk turns red, or stops answering, even with the panel off.

In Uptime Kuma, add a **Push** monitor with a heartbeat interval of 7200 seconds and the notification you use. Then run the
line of [Your servers](#your-servers-optional) on the server, again if you already did: when it has disks of its own, it asks
for the address of that monitor. What you type does not show up, and the address stays in a file that only root reads. The
disks are checked every hour.

To see the alert on your phone, run `/usr/local/lib/homelab-screens/disk-alert.sh test`, and without `test` to clear it. To
stop it, delete `/etc/homelab-screens/disk-alert` and run `systemctl disable --now homelab-screens-alert.timer`.

<details>
<summary>Without the installer</summary>

1. In Uptime Kuma, add that **Push** monitor.
2. On the server, copy `disk-alert.sh` and `disk-health.sh` from `scripts` to `/usr/local/bin/` and make them executable.
   They need `curl` and `smartmontools`.
3. Save the push address of that monitor in a file that only root reads:
   `install -m 600 /dev/null /etc/homelab-disk-alert && nano /etc/homelab-disk-alert`
4. Run `disk-alert.sh`, which prints `up` and the health of each disk, and `disk-alert.sh test`, which sends a made-up
   failure to your phone. Run it once more to clear it.
5. Copy both `systemd/homelab-disk-alert` files to `/etc/systemd/system/` and run
   `systemctl enable --now homelab-disk-alert.timer`.

</details>

### Backups (optional)

The installer asks where the backups are, such as `/var/lib/vz/dump/*.zst` in Proxmox, and sends the date of the newest of
those files. If the backup goes elsewhere, end your backup job with `touch /var/lib/last-backup` and use that path.
Without the installer, put it after the disk path in `homelab-metrics.service`, as in
`host-metrics.sh / "/var/lib/vz/dump/*.zst"`, run `systemctl daemon-reload` and point **Homelab Backups** to the same JSON
files.

In **Homelab Backups**, choose after how many days a backup is late. A late backup only takes over the panel if you turn
that on there.

### Anomaly (optional)

Uses the same servers as **Homelab Two Hosts** and one Uptime Kuma monitor. It shows up in the playlist when:

- CPU, RAM or temperature stays over its limit for 3 minutes, or disk is over its limit
- CPU, RAM or temperature stays well above its own last hour for 3 minutes, even below the limit
- the last 3 latency checks are at least 3 times, and 50 ms, slower than normal

Critical temperature or disk turns red and takes over the panel. The small grey mark under the bar is the normal value.
The history is kept in memory, so "above its last hour" needs 20 minutes of data after a restart.

## Running DeskDot in a Proxmox VM

- Pass only the Bluetooth USB device of the card to the VM.
- Use the Debian `generic` cloud image. `genericcloud` has no Bluetooth modules.
- If the adapter keeps disconnecting, the host is fighting for it. Put `blacklist btusb` in a file in
  `/etc/modprobe.d/` on the host, run `modprobe -r btusb` and restart the VM. The host then has no USB Bluetooth.

## Security

The DeskDot studio has no login. With `lan_studio = true` in `deskdot.toml`, anyone on your network can open it, and the
script of DeskDot's guide turns that on: use it only on a network you trust. With `false`, it only opens on the DeskDot
machine itself.

The key of each server can only write its own small file on the DeskDot machine, as the user `homelab-screens`, which has
no password and exists only for that. The installer never reads the file where DeskDot keeps your keys.

## Your own screen

You can make a screen with what matters to you, and use it together with these:

- **Without code**: in the DeskDot studio, open **Text Studio** and place texts, the time and the weather by clicking on the
  preview.
- **From a script**: add the **Custom** screen to the playlist and send it a text, on the DeskDot machine:
  `curl -H 'Content-Type: application/json' -d '{"text":"HELLO"}' http://127.0.0.1:8765/api/custom/hello`
- **With any of the sources above, or a file of yours**: a small Python file. There is a
  [ready example](CONTRIBUTING.md#your-own-screen) to copy and change.

## Contributing

You do not need a panel: DeskDot has a simulator. See [CONTRIBUTING.md](CONTRIBUTING.md), or
[open an issue](https://github.com/izkprt/idotmatrix-homelab/issues/new/choose).

## Credits

The panel engine is [DeskDot](https://github.com/shivpatel2468/idotmatrix) (MIT). This is an independent project, not
affiliated with iDotMatrix, DeskDot or Uptime Kuma.

Thanks to [@august124august](https://github.com/august124august) for the Raspberry Pi temperature
([#9](https://github.com/izkprt/idotmatrix-homelab/pull/9)).

## Licence

[MIT](LICENSE)
