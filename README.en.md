# ScreenStream for KNULLI

Send your KNULLI handheld's screen to a TV, a monitor or a PC **over WiFi**, in real time.

![The ScreenStream panel on the console](docs/console-ui.png)

The handheld only has an HDMI port, so a cable is always an option — but if the console lives on
a shelf and the TV is on the sofa, this saves you. Latency is **~0.9 s** over UDP.

---

## The interface

`START → Ports → ScreenStream` opens a full-screen panel on the handheld itself. It works like any
console menu: **nothing changes until you confirm with A**, and **B** always goes back without
touching anything.

**Home:** the state (streaming / stopped / error), where it is sending to, the actual bitrate and
fps, and **the exact URL to open in VLC**. Below it: *Start/Stop streaming* (A toggles it, as
before), *Settings*, *How to watch* and *Exit*.

**Settings** (START from Home or from any menu):

| Option | What it is |
|---|---|
| **Connection** | *Send to a device (UDP)*, the lowest delay; *Open from the TV (HTTP)*, works with any player; or TCP |
| **Destination** | the TV or PC that receives the picture: the devices that announced themselves, or an IP typed in |
| **Quality** | *Smooth* (30 fps), *Balanced* (24 fps, leaves more CPU for the game) or *Light* (20 fps, for slow Wi-Fi) |
| **Language** | automatic (KNULLI's) or English, Español (Latinoamérica), Português (Brasil), Français |
| **Advanced** | port (digit by digit), fps, keyframes (GOP) and *Restore recommended settings* |

| Button | |
|---|---|
| **A** | select / confirm |
| **B** | back (on Home: exit to EmulationStation; **the stream keeps running**) |
| **START** | open / close Settings |
| **SELECT** | how to watch it on the TV |
| **Y** | diagnostics (frames, dup/drop, restarts, uptime, last button) |
| **↑ ↓** | move through the list / change the digit in the editors |
| **← →** | pick the digit in the IP and port editors |
| **L1 / R1** | ±10 in the editors |

### Languages

The panel is in **English** (default), **Latin American Spanish**, **Brazilian Portuguese** and
**French**. It follows KNULLI's language (`system.language` in `/userdata/system/knulli.conf`) and
can be forced in *Settings → Language*. Translations are **gettext** catalogs
(`console/locale/*.po`), editable with Poedit or Weblate; `tools/i18n-update.sh` regenerates the
template after changing texts and `python3 tools/preview.py <dir>` renders every screen of every
language to PNG without the console.

---

## What is under the hood

- **`screencastd.py`** — the daemon. It owns the encoder (starts it, watches it, restarts it with
  backoff if it dies) and exposes a **Unix control socket** with a JSON protocol. It outlives the
  interface: you can go back to EmulationStation, play a game, and the TV keeps showing the console.
- **`ui.py`** — the pygame app. It is a socket client: it asks for the state, sends the changes
  and draws. It only repaints when something changes (writing 1.2 MB per frame to `fb0` is 37 MB/s
  and the encoder already has a core).
- **`layout.py` / `inputmap.py`** — pure logic, no pygame, so it can be tested on an ordinary PC.

**The daemon is not in the data path.** ffmpeg writes straight to the transport: if the daemon
forwarded the MPEG-TS, the 64 KB pipe would add ~170 ms of buffering and the TS packets would
have to be reassembled (corruption risk). The metrics come from ffmpeg's own `-progress`.

---

## What it does

- Captures the console framebuffer (`/dev/fb0`) and encodes it to **H.264** with x264.
- Sends it over the network three ways: **UDP** (unicast), **HTTP** or **TCP**.
- **START → Ports → ScreenStream** opens the control panel: you start and stop it from there, and
  change mode, destination, port, FPS and GOP.
- The console prints the **exact URL** to open (also in `smb://<IP>/share/screenstream/url.txt`).

It is **video only**: audio keeps playing on the handheld. There is no remote control and no
interaction with what you see on the TV.

---

## Requirements

- A console running **KNULLI** with an **Allwinner H700** SoC (RG35XX H, RG35XX SP, RG35XX Plus,
  RG40XX H, RG40XX V). The script is generic: it only needs `ffmpeg` and `/dev/fb0`.
- The TV (or PC) on the **same WiFi network** as the console.
- `ffmpeg` with libx264 (bundled with KNULLI).

---

## Install

```bash
git clone https://github.com/vdirienzo/screenstream-knulli.git
cd screenstream-knulli
./install.sh
```

Defaults to `root@192.168.100.212`. For another console:

```bash
SCREENSTREAM_HOST=192.168.1.50 SCREENSTREAM_PASS=linux ./install.sh
```

| Variable | Default | Purpose |
|---|---|---|
| `SCREENSTREAM_HOST` | `192.168.100.212` | console IP |
| `SCREENSTREAM_USER` | `root` | SSH user |
| `SCREENSTREAM_PASS` | (empty) | password; if empty, SSH key auth is used |
| `SCREENSTREAM_MODE` | `udp` | `udp`, `http` or `tcp` |
| `SCREENSTREAM_PORT` | `8008` | stream port |

Uninstall with `./uninstall.sh`.

---

## Usage

### 1. On the console

**START → Ports → ScreenStream** opens the control panel. There:

- **A** starts or stops the stream.
- **B** goes back to EmulationStation. **The stream keeps running** (the daemon lives on its own).
- The panel tells you the real state, the bitrate, the fps and **the URL the TV has to open**.

See [The interface](#the-interface) for the details.

### 2. On the TV

| Player | What to open |
|---|---|
| **VLC** | `udp://@:8008` (UDP) or `http://192.168.100.212:8008/stream.ts` (HTTP) |
| **Kodi** | Sources → Network → Add URL → `http://192.168.100.212:8008/stream.ts` |
| **Android TV / Fire TV** | VLC or MX Player → open URL |

The **VLC flags matter**: without them the player buffers a full second and feels sluggish.

```bash
--network-caching=100      # network buffer (VLC default: 1000 ms)
--clock-synchro=0          # clock sync causes stutter on live streams
--avcodec-threads=1        # frame threading holds back 2 x n_threads frames
--drop-late-frames --skip-frames
```

### 3. UDP mode needs a specific IP

The console can only send UDP **to one IP**: ffmpeg cannot do *broadcast* (it never enables
`SO_BROADCAST`) and *multicast* usually does not survive the router's IGMP snooping.

Hence the auto-discovery: from any PC on the same network, announce yourself and the console
switches the destination to you.

```bash
./tools/announce.sh                  # or:  echo x | nc -u -w1 192.168.100.212 8007
```

Look up your TV's IP in the router and announce from a PC on the same network.

**Alternative**: use **HTTP** mode (`echo http > /userdata/screenstream/mode`), which works from
any IP without discovery, at the cost of ~0.5 s more latency.

---

## Measured latency

Measured with a colour marker in the framebuffer (artifact-free: it does not depend on container
timestamps or on the demuxer buffer):

| Mode | Latency | Notes |
|---|---|---|
| **UDP** | **0.85 s** | unicast, 5 GHz WiFi (two rounds: 0.865 and 0.841) |
| HTTP | ~1.1 s | with the VLC flags |
| TCP | 3.81 s | the socket buffer holds seconds of video when the screen is static |

The benchmark also showed that **dropping the encoder's `realtime` filter** saves ~130 ms
reproducibly (0.865 s without it vs 0.969 s with it) and lifts the real fps from 29.9 to 30.3.
And that the **GOP barely affects latency** (0.982 / 0.969 / 0.971 s for 4 / 6 / 12): it affects
*recovery* after a lost packet (200 ms instead of 400) and the bitrate (3568 / 2421 / 1820 kbps).

Reproduce it with:

```bash
./tools/measure-latency.sh udp 192.168.100.212 8008
```

Reference machine: 2.4 GHz CPU, UDP output at 2.1 Mbit/s.

---

## Troubleshooting

**Nothing shows up on the TV.**
- The TV must be on the **same network** as the console. On guest networks the router isolates
  one way only and the console cannot push anything.
- If the client is a PC with `ufw` active (`ufw status verbose` → `deny (incoming)`), open the
  port: `sudo ufw allow 8008/udp`.
- In UDP the destination must be the client's IP: use `./tools/announce.sh`.

**It feels slow.**
- Check the VLC flags (especially `--network-caching`).
- If you are on TCP, switch to UDP: the socket buffer is the problem.
- WiFi throughput is not the limit: with video streaming, **82 Mbit/s** measured between console
  and PC, while the stream uses 2-7 Mbit/s.

**The console's screen looks different (or black) on the TV.**
- Expected: the framebuffer is captured as-is, while the emulator keeps running on the console.

**Only one device can watch at a time.**
- By design: `-listen 1` accepts a single connection. Restart the stream to switch.

**The console suspends and the stream dies.**
- The launcher sets `batterysaver.extendedmode=none` while streaming and restores it on stop.

**The entry does not show up in the Ports menu.**
- Restart EmulationStation (it re-reads `gamelist.xml`).

---

## How it works

```
```
console/screencastd.py       daemon: ffmpeg, control socket, metrics, discovery
console/ui.py                pygame app: reads the pad, talks to the socket, draws
console/layout.py            pure layout (state -> draw operations)
console/inputmap.py          pad input map (pygame event -> action)
console/ScreenStream.sh      ES launcher: makes sure the daemon is up, opens the UI
console/sscfg.py             config.json: load, validate, atomic save
console/ssmetrics.py         encoder metrics (ffmpeg's -progress file)
console/ssclients.py         connected client (/proc/net/tcp parsing)
console/ssproto.py           JSON protocol of the control socket
install.sh / uninstall.sh    installation over SSH
tools/announce.sh            the client announces itself to the console
tools/latency-bench.sh       latency benchmark
tools/red-detector.py        red frame detector (raw video)
tests/                       tests (pytest, on an ordinary PC)
```
```

Details that cost time:

- **`/dev/tty0` is not visible on the LCD** of these devices (no `fbcon` in dmesg), so the
  launcher's feedback goes to a file, not to the screen.
- **`pkill -f "ffmpeg..."` kills itself** when the pattern appears in its own command line. The
  scripts kill by PID after reading `/proc/*/cmdline`.
- **Without `-x264opts repeat-headers`**, a client that joins an already running stream gets no
  parameter sets (SPS/PPS) and **never decodes** (`non-existing PPS 0 referenced`). A TV that
  connected late would just see a black screen.
- **ffmpeg's `select` filter is unusable** to detect frames: its parser eats one level of escaping
  and the commas in the expression split it apart. That is why the detector reads raw video.
- **The framebuffer red is not `(255,0,0)`** but `(253,0,0)`: the conversion gives 253 and an exact
  comparison would never detect the marker.
- ffmpeg's MPEG-TS demuxer defaults to `analyzeduration=5s`: measuring with ffmpeg as the
  receiver shows 5 s of phantom latency. With `-analyzeduration 100000` the first frame arrives in
  0.6 s.
- The MPEG-TS PCR is 33 bits wide: epoch timestamps overflow and produce nonsense measurements.
- Text width is measured with the real font (0.723 em per character): eyeballing it pushed the
  text off the screen.
- KNULLI networks may be **WPA2+WPA3**: if it will not connect, drop to WPA1+WPA2 or enable the
  experimental `WIRELESS_HYBRID_FIX` service in *System Settings → Services*.

---

## Credits

- **KNULLI** — [knulli.org](https://knulli.org) · [knulli-cfw/knulli-linux](https://github.com/knulli-cfw/knulli-linux)
- **Anbernic-H700-ScreenStream** by [DigiAlchemydsp](https://github.com/DigiAlchemydsp/Anbernic-H700-ScreenStream) (MIT) —
  inspired the original `fb0 → H.264 → TCP` pipeline design.
- **Batocera** — the base of KNULLI.

MIT licensed. See [LICENSE](LICENSE).
