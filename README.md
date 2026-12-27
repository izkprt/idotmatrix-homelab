# Homelab screens for iDotMatrix

[Português](README.pt-BR.md)

Your homelab status on a 32x32 iDotMatrix Bluetooth panel. A plugin for [DeskDot](https://github.com/shivpatel2468/idotmatrix).

![Clock, status, internet, two hosts, one host, weather, downloads, watching, slow internet, hot server, one service down, two services down](docs/screens.png)

| Screen | Shows |
| --- | --- |
| Homelab Clock | date, time, temperature outside and one dot per service |
| Homelab Status | services up / total from Uptime Kuma, one dot per service |
| Homelab Internet | latency of one Kuma monitor and its recent history |
| Homelab Host | CPU, RAM, disk and temperature of a server |
| Homelab Two Hosts | the same numbers of two servers side by side |
| Homelab Weather | DeskDot's weather, with the condition in your language |
| Homelab Anomaly | high or unusual load, heat or latency, only while it lasts |
| Homelab Downloads | what qBittorrent is downloading, speed and progress |
| Homelab Watching | who is watching Jellyfin, and what |

When a service goes down, the status screen takes over the panel until it is back (the playlist must be running).
If the data stops arriving, the screens say so within two minutes instead of showing old numbers.

Downloads, Watching and Anomaly are skipped in the playlist when there is nothing to show. Texts in English or Portuguese.
Only Downloads and Watching need an API key.

## You need

- a 32x32 iDotMatrix panel (its Bluetooth name starts with `IDM-`)
- a Linux machine with Bluetooth near it, running DeskDot (tested with 3.10.3 on Debian 13)
- Uptime Kuma with a public status page

Close the phone app: DeskDot has to hold the panel's connection.

## Install

1. Install DeskDot by following [its own instructions](https://github.com/shivpatel2468/idotmatrix#readme).
2. Download [`homelab.py`](https://raw.githubusercontent.com/izkprt/idotmatrix-homelab/main/plugins/homelab.py) and copy it into DeskDot's `plugins/` folder and restart it.
3. In the DeskDot studio, open **Homelab Status**, **Homelab Internet** and **Homelab Clock** and set the Uptime Kuma address
   (`http://kuma.local:3001`) and the status page slug (the part after `/status/`).
4. Add the screens to the playlist and press play.

A new monitor shows up on its own once you add it to that status page in Uptime Kuma. There is room for 48 dots; above
that, the count and the alerts still work.

To update, replace `plugins/homelab.py` with the new version and restart DeskDot. Your settings are kept.

### Downloads and Watching (optional)

Set the address and the API key of each one in the studio:

- **Homelab Downloads**: needs qBittorrent 5.2 or newer, which has API keys in the Web UI options.
- **Homelab Watching**: create the key in Jellyfin under Dashboard > API Keys.

DeskDot stores the keys in plain text in its `data/state.json` and masks them in the studio. Both keys give full
control of their service, so keep the DeskDot machine private.

### Host screen (optional)

It reads a JSON file such as `{"cpu":12,"ram":40,"disk":55,"temp":48}`. Anything can write it.
To send it from another Linux server over SSH:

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

For more servers, use one key and one JSON file each. **Homelab Two Hosts** shows two of them side by side. You can also
add **Homelab Host** to the playlist once per server with its own file and **Server name**.

### Anomaly (optional)

Uses the same two JSON files as **Homelab Two Hosts** and one Uptime Kuma monitor. It shows up in the playlist when:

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

The DeskDot studio has no login. Keep it on `127.0.0.1` or a network you trust.

## Contributing

You do not need a panel: DeskDot has a simulator. See [CONTRIBUTING.md](CONTRIBUTING.md), or
[open an issue](https://github.com/izkprt/idotmatrix-homelab/issues/new/choose).

## Credits

The panel engine is [DeskDot](https://github.com/shivpatel2468/idotmatrix) (MIT). This is an independent project, not
affiliated with iDotMatrix, DeskDot or Uptime Kuma.

## Licence

[MIT](LICENSE)
