# ScreenStream for KNULLI

[![CI](https://github.com/vdirienzo/screenstream-knulli/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vdirienzo/screenstream-knulli/actions/workflows/ci.yml)

**English** · [Español](README.es.md)

Send your KNULLI handheld's screen to a TV, a monitor or a PC **over Wi-Fi**, in real time.

![The Home screen on the console: streaming over RTP, with the address to open on the TV or PC](docs/console-ui.png)

![The Settings screen: Connection, Destination, Quality, Audio, Language and Advanced](docs/console-settings.png)

![How to watch: the guide for mpv on a PC, with the exact command for the current connection](docs/console-help.png)

*Top: Home while streaming over RTP. Middle: Settings. Bottom: one of the How to watch guides.*

The handheld's only video output is HDMI, so a cable is always an option — but if the console sits
on a shelf and the TV is across the room, this does the job without one. With a game running, a
frame takes **~0.06 s** from the console's capture to the decoded picture on a PC; what you see on
screen is **~0.15 s with mpv** and 0.20-0.27 s with a tuned VLC (see
[Performance](#performance-what-was-measured-and-what-was-chosen)). The game's sound can go too
(*Settings → Audio*, experimental), and the panel speaks seven languages.

---

## The interface

`START → Ports → ScreenStream` opens a full-screen panel on the handheld itself. It works like any
console menu: **nothing changes until you confirm with A**, and **B** always backs out without
changing anything.

**Home:** the state (Streaming / Stopped / Error), where it is sending to (or which device is
connected), the actual bitrate and fps, and **the exact address to open on the TV or PC** (with
RTP, the path to `stream.sdp` in the console's shared folder). Below it: *Start/Stop streaming*
(A toggles it), *Settings*, *Language*, *How to watch* and *Exit*.

**How to watch** (SELECT, from anywhere): one guide per app, with the exact command or link for
the current connection and sound: *mpv on a PC* (the lowest delay), *VLC on a PC* (where its
caching and clock settings are), *A TV or phone* (VLC for Android TV, Android or iPhone, or Kodi)
and *If nothing arrives* (network, firewall ports, destination, announcing the PC).

**Settings** (START from Home; START again goes back to Home):

| Option | What it is |
|---|---|
| **Connection** | *Send to a device (UDP)*, the lowest delay; *Open from the TV (HTTP)*, works with any player; *TCP (advanced)*; or *RTP + SDP (advanced)*, the lowest delay with mpv or ffplay (see [the modes](#what-it-does)) |
| **Destination** | UDP and RTP only: the TV or PC that receives the picture; a device that announced itself on the network, or an IP typed in with the D-pad |
| **Quality** | *Smooth* (30 fps), *Balanced* (24 fps, leaves more CPU for the game) or *Light* (20 fps, for slow Wi-Fi or a demanding game) |
| **Audio** | *Off* (default, picture only: the lowest delay) or *On* (**experimental**: the game's sound too, in Opus; players delay the picture to keep it in sync, see [With sound](#with-sound)). Not available with TCP, which carries raw H.264 only |
| **Advanced** | port (digit by digit), frames per second, keyframes (GOP) and *Restore recommended settings* (port 8008, 30 fps, the whole picture refreshed every 15 frames) |

| Button | |
|---|---|
| **A** | select / confirm |
| **B** | back without changing anything (on Home: exit to EmulationStation; **the stream keeps running**) |
| **START** | open Settings (from Home) / go back to Home (from a menu) |
| **SELECT** (or **FN**) | how to watch it: a guide per app |
| **Y** | diagnostics (frames, dup/drop, encoder restarts, uptime, gamepads, last button) |
| **↑ ↓** | move through the list; in the editors, change the digit (port) or the number (IP) |
| **← →** | in the editors, pick the digit (port) or the number (IP) |
| **L1 / R1** (or **L2 / R2**) | −10 / +10 in the editors |

### Languages

The panel is in **English** (default), **Latin American Spanish**, **Brazilian Portuguese**,
**French**, **Italian**, **German** and **Russian**. It follows KNULLI's language (`system.language` in `/userdata/system/knulli.conf`) and
can be forced in *Home → Language* (the row shows the language in use). Translations are **gettext** catalogs
(`console/locale/*.po`), editable with Poedit or Weblate; `tools/i18n-update.sh` regenerates the
template after changing texts, and `python3 tools/preview.py <dir>` renders the main screens in
every language to PNG, without the console. The tests render every screen, in every state and
language, with the console's own font (DejaVu, which has Cyrillic) and fail if a text does not
fit in 640×480 or overlaps another: German and Russian run up to 40% longer than English.

---

## Under the hood

- **`screencastd.py`** — the daemon. It owns the encoder (starts it, watches it, restarts it with
  backoff if it dies) and exposes a **Unix control socket** with a JSON protocol. It outlives the
  interface: you can go back to EmulationStation, play a game, and the TV keeps showing the console.
- **`ui.py`** — the pygame app. It is a socket client: it asks for the state, sends the changes
  and draws. It only repaints when something changes (writing 1.2 MB per frame to `fb0` is 37 MB/s
  and the encoder already takes a core).
- **`menu.py` / `layout.py` / `inputmap.py` / `uiactions.py`** — pure logic, no pygame, so it can
  be tested on an ordinary PC.

**The daemon is not in the data path.** ffmpeg writes straight to the transport: if the daemon
forwarded the MPEG-TS, the 64 KB pipe would add ~170 ms of buffering and the TS packets would
have to be reassembled (risk of corruption). The metrics come from ffmpeg's own `-progress`.

---

## What it does

- Captures the console framebuffer (`/dev/fb0`) and encodes it to **H.264** with x264.
- Sends it over the network in one of four ways (*Settings → Connection*; the default port is
  8008):

| Connection | What travels | Who starts it | Destination | What to open on the TV or PC |
|---|---|---|---|---|
| *Send to a device (UDP)* | MPEG-TS over UDP (unicast) | the console sends | required | `udp://@:8008` |
| *Open from the TV (HTTP)* | MPEG-TS over HTTP | the TV or PC connects | not needed | `http://<console-IP>:8008/stream.ts` |
| *TCP (advanced)* | raw H.264 over TCP | the TV or PC connects | not needed | `tcp://<console-IP>:8008` |
| *RTP + SDP (advanced)* | raw H.264 over RTP | the console sends | required | `stream.sdp`, from `smb://<console-IP>/share/screenstream/stream.sdp`, or `tools/watch.sh --mode rtp` on a PC |

- **START → Ports → ScreenStream** opens the control panel: you start and stop the stream from
  there, change the connection, destination, quality and sound, and, under *Advanced*, the
  port, fps and GOP.
- The console shows the **exact address** to open (also in
  `smb://<console-IP>/share/screenstream/url.txt`).
- With UDP and RTP, a PC on the network can announce itself (UDP port 8007) and the console starts
  sending the stream to it.

- **Sound** (*Settings → Audio*, off by default): the console records the monitor of PipeWire's
  default output — whatever its speaker or HDMI is playing — and sends it in **Opus** (96 kbps,
  20 ms frames, `lowdelay`), the codec with the least delay. It goes in the same MPEG-TS with UDP and
  HTTP, and in a second RTP session two ports up with RTP (the same `stream.sdp` describes both).
  TCP carries raw H.264 only. With sound on, the player syncs the picture to it: see
  [the cost](#with-sound).

There is no remote control and no interaction with what you see on the TV.

---

## Requirements

- A console running **KNULLI** with an **Allwinner H700** SoC (RG35XX H, RG35XX SP, RG35XX Plus,
  RG40XX H, RG40XX V). Nothing in it is H700-specific: it needs `ffmpeg` with libx264, `python3`
  with pygame, and `/dev/fb0`. The installer checks that pygame and ffmpeg are on the console.
- The TV (or PC) on the **same Wi-Fi network** as the console.
- To install: a PC with `bash`, `ssh`, `scp`, `setsid` and `python3`, and SSH access to the
  console.

---

## Install

```bash
git clone https://github.com/vdirienzo/screenstream-knulli.git
cd screenstream-knulli
SCREENSTREAM_PASS=linux ./install.sh
```

It connects to `root@192.168.100.212` by default. For another console:

```bash
SCREENSTREAM_HOST=192.168.1.50 SCREENSTREAM_PASS=linux ./install.sh
```

| Variable | Default | Purpose |
|---|---|---|
| `SCREENSTREAM_HOST` | `192.168.100.212` | console IP |
| `SCREENSTREAM_USER` | `root` | SSH user |
| `SCREENSTREAM_PASS` | (empty) | SSH password; required in practice: the scripts only log in with a password (`PubkeyAuthentication=no`), not with a key |
| `SCREENSTREAM_MODE` | `udp` | initial connection: `udp`, `http`, `tcp` or `rtp` |
| `SCREENSTREAM_PORT` | `8008` | stream port |
| `SCREENSTREAM_TARGET` | (empty) | initial UDP/RTP destination; if empty, the first device that announces itself |
| `SCREENSTREAM_NO_START` | `0` | `1`: do not start the daemon at the end |

`SCREENSTREAM_MODE`, `SCREENSTREAM_PORT` and `SCREENSTREAM_TARGET` only apply to the first install:
if the console already has a `config.json`, it is kept as it is. After that, change them from the
panel.

Uninstall with `./uninstall.sh` (same `SCREENSTREAM_HOST`, `SCREENSTREAM_USER` and
`SCREENSTREAM_PASS`). It removes everything it installed, `config.json` included; the Ports entry
stays in `/userdata/roms/ports/gamelist.xml` until you remove it by hand.

---

## Usage

### 1. On the console

**START → Ports → ScreenStream** opens the control panel. There:

- **A** on *Start streaming* starts the stream (and on *Stop streaming*, stops it).
- **B** goes back to EmulationStation. **The stream keeps running** (the daemon lives on its own).
- The panel shows the real state, the bitrate, the fps and **the address the TV has to open**;
  **SELECT** opens *How to watch*: a guide per app with the exact command for the chosen connection.

See [The interface](#the-interface) for the details.

### 2. On the TV or the PC

On a PC the quickest way is `tools/watch.sh`, which opens the player with its low-latency flags
(the first one it finds: mpv, ffplay, VLC). It takes `--mode udp|http|tcp|rtp`, `--host`, `--port`,
`--player`, `--print` and `--audio` (when the console sends sound: mpv with
`--video-sync=desync`, and the RTP SDP with the Opus session):

```bash
tools/watch.sh --mode udp --port 8008                      # mpv, ~0.16 s on screen
tools/watch.sh --player ffplay --mode udp --port 8008      # ~0.18 s
tools/watch.sh --mode rtp --host 192.168.100.212           # RTP + SDP, ~0.15 s on screen (fastest)
tools/watch.sh --player vlc --mode http --print            # only prints the command
tools/watch.sh --mode rtp --host 192.168.100.212 --audio   # with the game's sound
```

By hand. Latency **as seen on the PC's screen** (`tools/glass.py`: the console paints its clock,
each player is asked for a screenshot of the frame it is showing), UDP / HTTP / RTP:

| Player | Command | On screen |
|---|---|---|
| **mpv** | `mpv --profile=low-latency --untimed udp://@:8008` (RTP: add `'--demuxer-lavf-o-add=protocol_whitelist=[file,udp,rtp]'` and open `stream.sdp`) | **0.16 / 0.18 / 0.15 s** |
| **VLC** | `vlc --network-caching=60 --clock-jitter=0 --avcodec-threads=1 --no-drop-late-frames --no-avcodec-hurry-up udp://@:8008` (HTTP: `--network-caching=100 --clock-jitter=0 --avcodec-threads=1 http://192.168.100.212:8008/stream.ts`) | 0.20-0.24 / 0.24 / 0.27 s (with a game running) |
| **ffplay** | `ffplay -fflags nobuffer -flags low_delay -framedrop -sync ext udp://@:8008` | ~0.18 s (its pipeline, without the window) |
| VLC as it comes (no flags) | — | 1.25 / 1.16 / 1.33 s |
| mpv as it comes (no flags) | — | 0.94 / 1.03 / 1.24 s |
| **Kodi** | Sources → Network → Add URL → `http://192.168.100.212:8008/stream.ts` | — |
| **Android TV / Fire TV** | VLC or MX Player → open the URL | — |

With RTP the player needs `stream.sdp` (the codec and the port): the console leaves it at
`smb://<console-IP>/share/screenstream/stream.sdp`, and `watch.sh --mode rtp` generates an
equivalent one on the PC, so there is no need to copy it.

VLC's flags **matter**: without them the player adds a second of buffering and feels slow. These
were measured with a game running (`tools/glass.py --juego`); `tools/watch.sh --player vlc` uses
them:

```bash
--network-caching=60       # network buffer (VLC default: 1000 ms). HTTP/TCP: 100 (60 gave spikes)
--clock-jitter=0           # otherwise VLC enlarges its buffer every time the clock arrives late,
                           # and never shrinks it again
--avcodec-threads=1        # otherwise it decodes with 6 frame threads, which hold frames back
--no-drop-late-frames --no-avcodec-hurry-up    # UDP/RTP: no stutter from dropped frames
```

In VLC's window the same settings are in *Tools → Preferences → Show settings: All*: *Input /
Codecs → Network caching* and *Clock jitter*, *Input / Codecs → Video codecs → FFmpeg → Threads*
and *Hurry up*, and *Video → Drop late frames*. Even tuned, VLC sometimes stalls for a few seconds
(about 1 run in 5 in the measurements, with every combination of flags): for the lowest and steadiest
latency use mpv.

### 3. UDP and RTP need a specific IP

With UDP and RTP the console can only send **to one IP**: ffmpeg cannot do *broadcast* (it never
enables `SO_BROADCAST`) and *multicast* rarely survives the router's IGMP snooping.

Hence the auto-discovery: from any PC on the same network, announce yourself and the console
switches the destination to you and (re)starts the stream.

```bash
./tools/announce.sh                  # or:  echo x | nc -u -w1 192.168.100.212 8007
```

A TV cannot announce itself: look up its IP in the router and enter it in *Settings → Destination
→ Enter IP manually…*.

**Alternative**: use the **HTTP** connection (*Settings → Connection → Open from the TV (HTTP)*),
which works from any IP without announcing and, with the same receiver, has almost the same
latency as UDP (see [System tuning](#system-tuning)).

---

## Performance: what was measured and what was chosen

Everything in this section comes from the latency bench (`tools/bench.py`, 2026-11-29 session,
RG40XX-H on KNULLI, 5 GHz Wi-Fi, 3 rounds per variant, console/PC clock offset measured over UDP to
±1.5 ms): a pure color marker in the framebuffer and its arrival at the receiver, independent of
the container's timestamps. Raw data: `docs/bench-2026-11-29.json`.

**Bench limitation:** the test screen is black and red with no motion, so the stream runs at
~0.1 Mbps. Latencies and CPU are the **best case**: a game with motion raises the bitrate
(2.5-3 Mbps measured on EmulationStation) and the encoder's CPU.

### The real hardware

- **Allwinner H700 (H616 family): 4× Cortex-A53 at 1.512 GHz**, 973 MB RAM, Mali-G31 GPU,
  `schedutil` governor. *(It is not an A55/G52: that is a different SoC.)* The governor takes the
  cores down to **480-1008 MHz under load** and back to 1.704 MHz idle: the CPU figures below are
  measured with the console busy (a game running), which is about twice what the same work costs
  on an idle console. The ratios between options do not change.
- **No usable hardware video encoder**: ffmpeg 7.1.1 lists `h264_v4l2m2m`, but there is no
  `/dev/video*` (only `v4l-subdev*`); the Cedar engine (`/dev/cedar_dev`) needs Allwinner's
  proprietary libcedarc. Encoding is **software libx264**: ~1.3 cores at 30 fps.
- **The colour conversion is the biggest single cost** (BGRA→YUV420p, ~0,3-0,6 cores depending on
  the clock). It cannot be avoided inside ffmpeg: swscale has no unscaled BGRA→YUV420p converter,
  the `fbdev` demuxer only offers `-framerate`, and the H700's own scaler (G2D) is not exposed in
  this kernel. Measured: every `-sws_flags`, every `scale` to the same size and `-pix_fmt` move it
  by less than 0,04 cores (noise).
- **RTL8821CS Wi-Fi** (SDIO), 5 GHz, 434 Mbit/s PHY. TCP console → PC: 10-16 Mbps with power
  saving on (KNULLI's default), 27-28 Mbps without it.

### Architecture

ffmpeg does all the heavy lifting (`fbdev` capture, x264 `ultrafast` + `zerolatency`, no B-frames,
periodic intra refresh instead of keyframes, and the transport); Python only supervises it and
talks to the panel. A pure Python encoder cannot reach 30 fps on an A53 and GStreamer is not part
of KNULLI: ffmpeg is the only thing available that runs in real time. The daemon is not in the data
path: ffmpeg writes straight to the transport (UDP, HTTP, TCP or RTP).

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

### On the PC's screen (glass-to-glass)

Measured with `tools/glass.py` (2026-11-29): the console paints its own clock as a barcode with a
moving band (so the stream has motion), the real app streams it, and on the PC each player is opened
with its window and asked for a screenshot of the frame it is **showing**. Latency = PC time of the
screenshot - console time in that frame, corrected by the clock offset (measured over UDP).

| Receiver | UDP | HTTP | RTP |
|---|---|---|---|
| ffmpeg, decoding only (console + network + decoding) | 0.179 s | 0.191 s | 0.170 s |
| **mpv `--profile=low-latency --untimed`** | **0.160 s** | **0.182 s** | **0.151 s** |
| VLC `--network-caching=100` | 0.356 s | 0.304 s | 0.455 s |
| VLC as it comes | 1.249 s | 1.162 s | 1.328 s |
| mpv as it comes | 0.942 s | 1.025 s | 1.239 s |

- The console delivers a decoded frame in **0.17-0.19 s** in every mode; the rest is the player.
- **VLC froze the picture over UDP with a short buffer** while the MPEG-TS clock (PCR) left at the
  same instant as each frame (`-muxdelay 0`: the decoder had no margin). Measured with a 100 ms
  buffer: 0 and 0.1 s froze (latency growing 1 s per second), 0.2 s is stable at 0.36 s. UDP now
  uses `-muxdelay 0.2`; HTTP keeps 0, because over TCP VLC is stable with it (0.30 s) and 0.2 only
  adds delay. mpv and ffplay do not change.

### With a real game (Aliens in MAME)

`tools/glass.py --juego` launches a game and measures with it instead of a painted clock: the
console keeps a 64x48 thumbnail of every frame with its time (`tools/glass_ref.py`), and the frame
each player shows is matched against them. It also samples the CPU. Encoder variants are measured
alternating rounds, so the game's content does not bias the comparison. The latency here starts
when the console captures the frame, not when the game draws it (up to one frame earlier), so it is
not directly comparable with the painted clock's table above; the comparisons below are.

| Receiver (2026-11-29, game running) | UDP | HTTP | RTP |
|---|---|---|---|
| ffmpeg, decoding only (console + network + decoding) | 0.066 s | 0.062 s | 0.056 s |
| VLC with the flags above | 0.20-0.24 s | 0.238 s | 0.274 s |

| Encoder change (UDP, VLC) | Result |
|---|---|
| **Without the `fps` filter** (it held one frame back; `-r` keeps the rate) | 0.241 → 0.204 s |
| **Intra refresh + VBV** (`-intra-refresh 1 -maxrate 6M -bufsize 300k`) instead of a keyframe every 6 frames | the same latency (0.22-0.24 vs 0.24-0.27 s), every frame about the same size and no lost frames in any round |
| Intra refresh every 6 frames instead of 15 | worse: p90 0.41-0.53 s and lost frames (discarded) |
| `-muxdelay 0.05 -pcr_period 20` | VLC drops to 12 fps (discarded) |
| `-threads 3` | does not save CPU (discarded) |

- From the capture to the decoded frame on the PC is now **~0.06 s**: everything above that is the
  player's buffer.
- With the game the console runs at 260-295 % of 400: the emulator ~85 %, the encoder 110-140 %.
- These are the same choices the state of the art makes for game streaming (Sunshine/Moonlight
  with x264: `zerolatency`, no B-frames, a VBV of one frame), and mpv's manual recommends
  `--profile=low-latency --untimed` for a live source with no audio at a constant rate, which is
  this stream.

### With sound

Measured with Aliens running (2026-11-29), *Settings → Audio → On*:

| Receiver | Without sound | With sound |
|---|---|---|
| ffmpeg, decoding only, UDP | 0.066 s | 0.37-0.49 s |
| ffmpeg, RTP (the sound in its own session) | 0.056 s | 0.04 s ignoring the sound, 0.19 s syncing to it |
| VLC, UDP or RTP, any caching | 0.20-0.27 s | could not show the picture (it lost almost every frame) |

- **Fixed along the way.** ffmpeg puts each input at zero on its own, and PipeWire starts a moment
  after the screen, so ffmpeg 7 held the picture back to keep them together (0.85 s, 1.7 fps).
  `-isync 0` aligns them, since both use the system clock: 0 duplicated frames instead of ~100 in
  8 s. And in silence VBR Opus makes tiny packets that the TS muxer gathered for up to 100 ms, so
  the sound uses CBR, one packet per PES.
- **Where the delay with sound comes from (measured 2026-11-29, same stream and same second).**
  It is the **player**, not the console: the video packets arrive on the PC with
  `arrival − timestamp = 0 ± 9 ms`, and the sound and the picture inside the MPEG-TS are 10-20 ms
  apart. What costs the delay is the player holding the picture until the audio catches up:

  | mpv, UDP with sound | Latency of the picture |
  |---|---|
  | `--no-audio --untimed` | 0,200 s |
  | by default (`--video-sync=audio`) | **1,364 s** |
  | `--video-sync=desync` | **0,210 s** |
  | `--untimed` alone | 1,597 s (it fixes nothing) |

  `--video-sync=desync` is what Moonlight and Sunshine do: the sound keeps its clock, the picture
  does not wait for it. The panel's guide and `watch.sh --audio` use it.
- **Two modes are not reliable with sound** (measured): in **HTTP** the sound and the picture do
  not stay in sync (the player sees the sound 7,5 s away from the picture) and in **RTP** the
  sound is in another session with its own clock (the picture arrived 8,8 s late once in seven
  runs). **Use UDP with sound**, and the option stays **experimental and off by default**.

### The HTTP/TCP delay, measured

With a receiver that follows the timestamps (like a player) and connects 4 s after the stream
starts:

| Pipeline | Latency | Encoder fps |
|---|---|---|
| old (`setpts=N/fps`) | **3.741 s** (3.703-3.750) | ~39 (catching up) |
| new (capture clock) | **0.611 s** (0.596-0.622) | 29.8 |

The old pipeline inherited the wait: that is what drove VLC to more than 30 s of delay. With the
new one, HTTP latency matches UDP with the same receiver (0.596 s).

### Profiles (Settings → Quality)

| Profile | fps / GOP | Latency | Encoder CPU |
|---|---|---|---|
| **Smooth** (maximum smoothness) | 30 / 15 | 0.194 s | 130 % |
| **Balanced** | 24 / 12 | 0.233 s | 121 % |
| **Light** (slow Wi-Fi or demanding game) | 20 / 10 | 0.286 s | 106 % |

GOP is the period of the intra refresh: the whole picture is renewed every half second in all
three. Latency and CPU are from the bench (static screen, ffmpeg receiver), measured with a
keyframe every 6 frames; with a game, see the next section.

### System tuning

- **Wi-Fi power saving** (`wifi_powersave_off` in `config.json`, default `false`). Over UDP it
  does not change the latency (0.183 s on, 0.179 s off); over HTTP it saves ~22 ms (0.199 vs
  0.177 s), and it doubles TCP throughput. When enabled, the daemon turns power saving off while
  streaming and restores it on stop (not if it is killed with `kill -9`).
- **Encoder priority** (`encoder_nice`, default `0`). With 3 cores busy (like a heavy emulator) the
  latency rises from 0.19 to 0.35 s, and raising the priority **did not improve it** (0.345 /
  0.438 / 0.451 s with nice 0 / -5 / -10). By default the game keeps its CPU.
- **Timestamps come from the capture clock** (`-use_wallclock_as_timestamps`): see the HTTP/TCP
  table. When the encoder restarts after a settings change, `+initial_discontinuity` tells the
  player to resynchronize.
- **Reconnecting in HTTP/TCP**: ffmpeg exits whenever a player disconnects and the daemon
  restarts it. Its backoff used to grow 1, 4, 30, 30... s and never reset (reopening VLC could mean
  waiting 30 s); it now grows 1, 2, 4, 8, 30 s and starts over after a run longer than 10 s.
- **The PC's firewall** must let the stream's UDP port in (with RTP also the next one, for RTCP,
  and with sound the next two), e.g. `sudo ufw allow 8000:8011/udp`.

To repeat the measurement (it stops EmulationStation for ~20 minutes and restores it):

```bash
python3 tools/bench.py --dry-run                     # the variants and their ffmpeg command
SCREENSTREAM_PASS=linux python3 tools/bench.py       # the full session
```

---

## Troubleshooting

**Nothing shows up on the TV.**
- The TV must be on the **same network** as the console. On guest networks the router isolates
  devices in one direction and the console cannot push anything.
- If the client is a PC with `ufw` active (`ufw status verbose` → `deny (incoming)`), open the
  port: `sudo ufw allow 8008/udp` (with RTP, 8009 too, for RTCP).
- With UDP and RTP the destination must be the client's IP: use `./tools/announce.sh` or
  *Settings → Destination*.

**About 1-2 s of delay, whatever you change on the console.**
- It is the **player's buffer**, not the console. Measured on screen: the console's part (capture,
  encoding, network and decoding) is 0.17-0.19 s; VLC as it comes adds ~1 s (`network-caching`
  1000 ms) and so does mpv as it comes (its network cache).
- Use `tools/watch.sh`, or the flags in the table above: mpv drops to 0.15-0.18 s and VLC to
  0.20-0.27 s.
- In VLC's window: see [VLC's flags](#2-on-the-tv-or-the-pc) for where each one is in the
  preferences; at least *Tools → Preferences → Show settings: All → Input / Codecs → Network
  caching (ms)* = 60 (100 for HTTP).
- TCP is raw H.264 with no timestamps, so players cannot pace it: prefer UDP, RTP or HTTP.
- Wi-Fi throughput is rarely the limit: TCP from the console to the PC gets 10-16 Mbps with power
  saving on and 27-28 Mbps without it, while the stream measured 2.5-3 Mbps on EmulationStation
  (more in a game with a lot of motion). If the Wi-Fi is tight, try the *Light* quality.

**No sound on the PC or TV.**
- Turn it on in *Settings → Audio* (it is off by default). TCP has no sound: use UDP, HTTP or RTP.
- With RTP, open the console's `stream.sdp` (it describes the sound too) or use
  `tools/watch.sh --mode rtp --audio`; the PC's firewall must let in ports 8008-8011.
- **Use UDP with sound.** In HTTP the sound and the picture do not stay in sync (measured: the
  player sees the sound 7,5 s away from the picture) and in RTP the sound is in another session
  with its own clock (measured: the picture arrived 8,8 s late once in seven runs).
- In mpv, the picture must not wait for the audio clock: `--video-sync=desync` (measured: 0,21 s
  with sound, against 1,36 s with mpv's default). That is what the panel's guide and
  `watch.sh --audio` use.

**The console's screen looks different (or black) on the TV.**
- Expected: the framebuffer is captured as-is, while the emulator keeps running on the console.

**Only one device can watch at a time.**
- By design: with HTTP and TCP, `-listen 1` accepts a single connection (restart the stream to
  switch); with UDP and RTP the console sends to a single destination IP.

**The console suspends and the stream dies.**
- ScreenStream does not touch KNULLI's battery saver. If the console goes to sleep while
  streaming, turn suspend off (`knulli-settings-set system.batterysaver.extendedmode none` over
  SSH) and restore it when you are done.

**The panel says the ScreenStream service is not responding.**
- Pressing A on *Start streaming* makes the panel try to start it by itself. The daemon's log is
  `/tmp/screenstreamd.log` on the console.

**The entry does not show up in the Ports menu.**
- Restart EmulationStation (it re-reads `gamelist.xml`).

---

## How it works

```
console/screencastd.py       daemon: ffmpeg, control socket, metrics, discovery
console/ui.py                pygame app: reads the pad, talks to the socket, draws
console/layout.py            pure layout (state -> draw operations)
console/inputmap.py          pad input map (pygame event -> button)
console/uiactions.py         what each button does (button -> navigation action)
console/menu.py              panel menus (pure state machine)
console/ipedit.py            destination IP editor
console/ScreenStream.sh      ES launcher: makes sure the daemon is up, opens the UI
console/sscfg.py             config.json: load, validate, atomic save
console/ssmetrics.py         encoder metrics (ffmpeg's -progress file)
console/ssclients.py         connected client (/proc/net/tcp parsing)
console/ssproto.py           JSON protocol of the control socket
console/sswifi.py            Wi-Fi power saving (iw)
console/i18n.py              languages (gettext) and console/locale/*.po
install.sh / uninstall.sh    installation over SSH
tools/watch.sh               opens mpv / ffplay / VLC with low latency
tools/glass.py               latency on the PC's screen; --juego measures with a real game
tools/glass_painter.py       paints the console's clock as a barcode (for glass.py)
tools/glass_ref.py           per-frame thumbnails and CPU on the console (for glass.py --juego)
tools/bench.py               latency bench v2 (measures the daemon's own command)
tools/announce.sh            the client announces itself to the console
tools/gamelist_entry.py      writes the Ports entry into gamelist.xml
tools/latency-bench.sh       old latency bench (historical)
tools/measure-latency.sh     first one-shot latency measurement (historical)
tools/red-detector.py        red frame detector (raw video)
tools/po2mo.py               compiles the translations (no GNU gettext needed)
tools/i18n-update.sh         regenerates the translation template
tools/preview.py             renders the panel screens to PNG
tests/                       tests (pytest, on an ordinary PC)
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
- Every text is measured with the real font and fitted to its space (French and Portuguese texts
  are up to 40% longer than English ones): eyeballing it pushed the text off the screen.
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
