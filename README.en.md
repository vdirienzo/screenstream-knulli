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

### 2. On the TV or the PC

On a PC the quickest way is `tools/watch.sh`, which opens the player with its low-latency flags
(the first one it finds: mpv, ffplay, VLC):

```bash
tools/watch.sh --mode udp --port 8008                      # mpv, ~0.14 s
tools/watch.sh --player ffplay --mode udp --port 8008      # ~0.19 s
tools/watch.sh --mode rtp --host 192.168.100.212           # RTP + SDP, ~0.12 s (fastest)
tools/watch.sh --player vlc --mode http --print            # only prints the command
```

By hand (latencies measured with the bench, from the console screen to the frame on the PC, on the
static test screen; * measured with ffmpeg and the same flags, without ffplay's window):

| Player | Command | Latency |
|---|---|---|
| **mpv** (RTP) | `mpv --profile=low-latency --untimed '--demuxer-lavf-o-add=protocol_whitelist=[file,udp,rtp]' stream.sdp` | **0.12 s** |
| **mpv** (UDP) | `mpv --profile=low-latency --untimed udp://@:8008` | 0.14 s |
| **ffplay** (UDP) | `ffplay -fflags nobuffer -flags low_delay -framedrop -sync ext udp://@:8008` | ~0.19 s * |
| **VLC** | `vlc --network-caching=100 udp://@:8008` (or `http://192.168.100.212:8008/stream.ts`) | not measured (see below) |
| **Kodi** | Sources → Network → Add URL → `http://192.168.100.212:8008/stream.ts` | — |
| **Android TV / Fire TV** | VLC or MX Player → open the URL | — |

With RTP the player needs `stream.sdp`: the console leaves it at
`smb://<console-IP>/share/screenstream/stream.sdp`, and `watch.sh` generates an equivalent one.

VLC's flags **matter**: without them the player adds a second of buffering and feels slow.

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

## Performance: what was measured and what was chosen

Everything in this section comes from the latency bench (`tools/bench.py`, 2026-11-29 session,
RG40XX-H on KNULLI, 5 GHz Wi-Fi, 3 rounds per variant, console/PC clock offset measured over UDP to
±1.5 ms): a pure colour marker in the framebuffer and its arrival at the receiver, independent of
the container's timestamps. Raw data: `docs/bench-2026-11-29.json`.

**Bench limitation:** the test screen is black and red with no motion, so the stream runs at
~0.1 Mbps. Latencies and CPU are the **best case**: a game with motion raises the bitrate
(2.5-3 Mbps measured on EmulationStation) and the encoder's CPU.

### The real hardware

- **Allwinner H700 (H616 family): 4× Cortex-A53 at 1.512 GHz**, 973 MB RAM, Mali-G31 GPU,
  `schedutil` governor. *(It is not an A55/G52: that is a different SoC.)*
- **No usable hardware video encoder**: ffmpeg 7.1.1 lists `h264_v4l2m2m`, but there is no
  `/dev/video*` (only `v4l-subdev*`); the Cedar engine (`/dev/cedar_dev`) needs Allwinner's
  proprietary libcedarc. Encoding is **software libx264**: ~1.3 cores at 30 fps.
- **RTL8821CS Wi-Fi** (SDIO), 5 GHz, 434 Mbit/s PHY. TCP console → PC: 10-16 Mbps with power
  saving on (KNULLI's default), 27-28 Mbps without it.

### Architecture

ffmpeg does all the heavy lifting (`fbdev` capture, x264 `ultrafast` + `zerolatency`, no
B-frames, short GOP, and the transport); Python only supervises it and talks to the panel. A pure
Python encoder cannot reach 30 fps on an A53 and GStreamer is not part of KNULLI: ffmpeg is the only
thing available that runs in real time. The daemon is not in the data path: ffmpeg writes straight
to the transport (UDP, HTTP, TCP or RTP).

### Latency by receiver and transport

| Variant | Latency (median, min-max) |
|---|---|
| **RTP + mpv** | **0.116 s** (0.116-0.118) |
| UDP (MPEG-TS) + mpv | 0.143 s (0.139-0.153) |
| RTP + ffmpeg with ffplay's flags | 0.157 s (0.147-0.171) |
| UDP + ffmpeg with ffplay's flags | 0.194 s (0.183-0.198) |
| UDP + plain ffmpeg (the old bench's receiver) | 0.716 s (0.704-0.790) |

- **The receiver is most of the latency**: the same stream takes 0.72 s with plain ffmpeg and
  0.14 s with mpv. The "0.85 s" the old bench measured was mostly its receiver.
- **RTP saves ~30-40 ms** over MPEG-TS (no PCR, no demuxer buffer).
- mpv was measured with `--untimed` (each frame as soon as it is decoded), and "ffmpeg with
  ffplay's flags" is ffmpeg with `-fflags nobuffer -flags low_delay` dumping raw video: ffplay's
  pipeline without its window.
- **VLC could not be measured automatically**: its snapshot filter with a dummy video output drops
  frames by itself. It always keeps a buffer (`--network-caching`): for the lowest latency use mpv
  or ffplay.

### The HTTP/TCP delay, measured

With a receiver that follows the timestamps (like a player) and connects 4 s after the stream
starts:

| Pipeline | Latency | Encoder fps |
|---|---|---|
| old (`setpts=N/fps`) | **3.741 s** (3.703-3.750) | 39-42 (catching up) |
| new (capture clock) | **0.611 s** (0.596-0.622) | 29.8 |

The old pipeline inherited the wait: that is what drove VLC to more than 30 s of delay. With the
new one, HTTP latency matches UDP with the same receiver (0.596 s).

### Profiles (Settings → Quality)

| Profile | fps / GOP | Latency | Encoder CPU |
|---|---|---|---|
| **Smooth** (maximum smoothness) | 30 / 6 | 0.194 s | 130 % |
| **Balanced** | 24 / 6 | 0.233 s | 121 % |
| **Light** (slow Wi-Fi or demanding game) | 20 / 10 | 0.286 s | 106 % |

### System tuning

- **Wi-Fi power saving** (`wifi_powersave_off` in `config.json`, default `false`). Over UDP it
  does not change the latency (0.183 s on, 0.179 s off); over HTTP it saves ~22 ms (0.199 vs
  0.177 s), and it doubles TCP throughput. When enabled, the daemon turns it off while streaming and
  restores it on stop (not if killed with `kill -9`).
- **Encoder priority** (`encoder_nice`, default `0`). With 3 cores busy (like a heavy emulator) the
  latency rises from 0.19 to 0.35 s, and raising the priority **did not improve it** (0.345 /
  0.438 / 0.451 s with nice 0 / -5 / -10). By default the game keeps its CPU.
- **Timestamps come from the capture clock** (`-use_wallclock_as_timestamps`): see the HTTP/TCP
  table. When the encoder restarts after a settings change, `+initial_discontinuity` tells the
  player to resynchronise.
- **The PC's firewall** must let the stream's UDP port in (with RTP also the next one, for RTCP),
  e.g. `sudo ufw allow 8000:8010/udp`.

To repeat the measurement (it stops EmulationStation for ~20 minutes and restores it):

```bash
python3 tools/bench.py --dry-run                     # the variants and their ffmpeg command
SCREENSTREAM_PASS=linux python3 tools/bench.py       # the full session
```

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
console/sswifi.py            Wi-Fi power saving (iw)
console/menu.py              panel menus (pure state machine)
console/i18n.py              languages (gettext) and console/locale/*.po
install.sh / uninstall.sh    installation over SSH
tools/watch.sh               opens mpv / ffplay / VLC with low latency
tools/bench.py               latency bench v2 (measures the daemon's own command)
tools/announce.sh            the client announces itself to the console
tools/latency-bench.sh       old latency bench (historical)
tools/red-detector.py        red frame detector (raw video)
tools/po2mo.py               compiles the translations (no GNU gettext needed)
tools/i18n-update.sh         regenerates the translation template
tools/preview.py             renders the panel screens to PNG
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
- **With `setpts=N/fps` the player inherited every wait**: in HTTP/TCP ffmpeg probes the
  framebuffer at start-up, waits for the client and the capture then catches up at double speed
  (measured: 15.9 s of video in 9.5 s). With capture-clock timestamps it is real time.
- **An ffmpeg receiver that dumps raw video does not follow the timestamps**: it decodes as fast as
  data arrives, so it cannot see a timestamp delay. That needs a receiver that paces itself
  (`ffmpeg -readrate 1`, VLC). Note: `mpv --vo=image` does not pace either, even without
  `--untimed` (3 s of video in 0.21 s).
- **In an SDP, `c=` is where the media arrives** (the receiver). With the console's IP, ffmpeg and
  mpv fail with `bind failed: Cannot assign requested address`.
- **With `-probesize 32` a receiver joining a running stream does not know the frame size** (it has
  not seen an SPS): ffplay copes, ffmpeg writing raw video outputs garbage.
- **Flatpak VLC has its own `/tmp`**: what it writes there does not show up on the PC.
- **Reading the console's clock over ssh skews it by ~0.17 s**: the console reads its time at the
  end of a handshake that takes hundreds of ms, not at the midpoint. Over UDP, one ~3 ms round trip.
- KNULLI networks may be **WPA2+WPA3**: if it will not connect, drop to WPA1+WPA2 or enable the
  experimental `WIRELESS_HYBRID_FIX` service in *System Settings → Services*.

---

## Credits

- **KNULLI** — [knulli.org](https://knulli.org) · [knulli-cfw/knulli-linux](https://github.com/knulli-cfw/knulli-linux)
- **Anbernic-H700-ScreenStream** by [DigiAlchemydsp](https://github.com/DigiAlchemydsp/Anbernic-H700-ScreenStream) (MIT) —
  inspired the original `fb0 → H.264 → TCP` pipeline design.
- **Batocera** — the base of KNULLI.

MIT licensed. See [LICENSE](LICENSE).
