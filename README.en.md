# ScreenStream for KNULLI

Send your KNULLI handheld's screen to a TV, a monitor or a PC **over WiFi**, in real time.

![VLC receiving the console stream](docs/vlc-snapshot.png)

The handheld only has an HDMI port, so a cable is always an option — but if the console lives on
a shelf and the TV is on the sofa, this saves you. Latency is **0.5 s** over UDP.

---

## What it does

- Captures the console framebuffer (`/dev/fb0`) and encodes it to **H.264** with x264.
- Sends it over the network three ways: **UDP** (unicast), **HTTP** or **TCP**.
- Shows up in EmulationStation as **START → Ports → ScreenStream**: launch it to start the
  stream, launch it again to stop it.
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
git clone https://github.com/<your-user>/screenstream-knulli.git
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

**START → Ports → ScreenStream**. The screen shows:

```
===== SCREENSTREAM =====

  STREAM ACTIVO (udp)

  En la TV:
  vlc --network-caching=100 --clock-synchro=0 --avcodec-threads=1 \
      --drop-late-frames --skip-frames udp://@:8008
```

Launch it again to stop it.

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
| **UDP** | **0.57 s** | unicast, 5 GHz WiFi |
| HTTP | ~1.1 s | with the VLC flags |
| TCP | 3.81 s | the socket buffer holds seconds of video when the screen is static |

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
console/stream.sh              daemon: fb0 -> x264 -> MPEG-TS -> udp | http | tcp
console/discover.py            client auto-discovery (udp/8007)
console/ports-ScreenStream.sh  EmulationStation Ports menu entry
install.sh / uninstall.sh      SSH installation
tools/announce.sh              client announces itself to the console
tools/measure-latency.sh       colour-marker latency measurement
```

Details that cost time:

- **`/dev/tty0` is not visible on the LCD** of these devices (no `fbcon` in dmesg), so the
  launcher's feedback goes to a file, not to the screen.
- **`pkill -f "ffmpeg..."` kills itself** when the pattern appears in its own command line. The
  scripts kill by PID after reading `/proc/*/cmdline`.
- ffmpeg's MPEG-TS demuxer defaults to `analyzeduration=5s`: measuring with ffmpeg as the
  receiver shows 5 s of phantom latency.
- The MPEG-TS PCR is 33 bits wide: epoch timestamps overflow and produce nonsense measurements.
- KNULLI networks may be **WPA2+WPA3**: if it will not connect, drop to WPA1+WPA2 or enable the
  experimental `WIRELESS_HYBRID_FIX` service in *System Settings → Services*.

---

## Credits

- **KNULLI** — [knulli.org](https://knulli.org) · [knulli-cfw/knulli-linux](https://github.com/knulli-cfw/knulli-linux)
- **Anbernic-H700-ScreenStream** by [DigiAlchemydsp](https://github.com/DigiAlchemydsp/Anbernic-H700-ScreenStream) (MIT) —
  inspired the original `fb0 → H.264 → TCP` pipeline design.
- **Batocera** — the base of KNULLI.

MIT licensed. See [LICENSE](LICENSE).
