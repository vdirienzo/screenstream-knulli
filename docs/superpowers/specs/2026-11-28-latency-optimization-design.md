# ScreenStream: optimizing latency and smoothness (option A)

**Date:** 2026-11-28
**Status:** approach chosen by the user (option A: "improve what's there"), with the calls below
being mine.

## Intent

Make the stream smooth and low-latency to VLC/mpv/ffplay without rewriting the project. The
daemon (`screencastd.py`) keeps using ffmpeg and the panel keeps working. Every change is
measured with the latency bench before it's adopted.

## Measured facts (2026-11-28, RG40XX-H, KNULLI)

- **Hardware:** Allwinner H700/H616, 4× Cortex-A53 at 1.512 GHz (`CPU part 0xd03`), 973 MB of
  RAM, Mali-G31, `schedutil` governor. *(The request said A55/1.8 GHz/G52: that's another SoC.)*
- **No usable hardware encoder:** ffmpeg 7.1.1 lists `h264_v4l2m2m` but there's no `/dev/video*`
  (only `v4l-subdev*`); `/dev/cedar_dev` requires Allwinner's proprietary libcedarc. → libx264
  in software: ~1.35 cores at 30 fps, 640×480.
- **Wi-Fi:** RTL8821CS (SDIO), 5 GHz, −60 dBm, PHY 434 Mbit/s. TCP console→PC: **10–16 Mbps with
  `power_save on`** (the default) and **27–28 Mbps with `off`**. UDP ≥ 22 Mbps with no loss (the
  limit was the Python sender). The stream uses 2.5–2.9 Mbps.
- **The 30 s delay:** in HTTP/TCP modes ffmpeg probes the framebuffer when it starts (that starts
  the capture clock), blocks until the player connects and then the capture **catches up** by
  recording faster than real time. With `setpts=N/fps` each frame of the catch-up is stamped
  1/fps after the previous one: the player inherits a delay equal to the connection wait.
  Reproduced: after waiting 8 s, 15.9 s of video in ~9.5 s. With
  `-fflags +nobuffer -use_wallclock_as_timestamps 1` and without `setpts` the same experiment
  produces frames in real time (258 in 8.6 s). It also explains the old bench's "TCP 3.81 s"
  (it connected 4 s after starting the emitter). The same mechanism applies after any encoder
  stall (a heavy game): with synthetic timestamps the delay builds up.
- Restarting the encoder (every change of setting) sets the timestamps back to zero while the
  player keeps playing: `-mpegts_flags +initial_discontinuity` marks it so the player resynchronizes.

## Changes

1. **Capture-clock timestamps** (`build_command`): `-fflags +nobuffer
   -use_wallclock_as_timestamps 1` on the input, `fps=N,format=yuv420p` as the filter (without
   `settb/setpts`), and `+initial_discontinuity` in MPEG-TS. The old pipeline stays available
   only for the bench (`tuning={"timestamps": "frames"}`), so it can be compared.
2. **Wi-Fi without power save while streaming:** the daemon notes the state of `power_save`,
   turns it off when the encoder starts and restores it when it stops. `config.json`:
   `wifi_powersave_off` (default `true`). If `iw` isn't there or fails, it carries on.
3. **Encoder priority:** `config.json` `encoder_nice` (the default comes from measuring under
   a CPU load that simulates an emulator). Applied when launching ffmpeg.
4. **Profiles:** the panel's three Quality presets (Smooth / Balanced / Light) are the profiles;
   they're measured (latency, bitrate, encoder CPU) and adjusted if the data calls for it.
5. **RTP + SDP mode** (`mode: "rtp"`): raw H.264 over RTP (`-f rtp`), ffmpeg writes
   `/userdata/screenstream/stream.sdp` (visible over SMB). In the panel: *Connection → RTP
   (advanced)*.
6. **Receivers:** `tools/watch.sh` (PC) launches VLC, mpv or ffplay with the low-latency flags
   for the mode in use (for RTP it generates the SDP). README with copy-and-paste commands.
7. **Bench v2** (`tools/bench.py`): builds the encoder command with the daemon's own
   `build_command` (it measures what ships), stops EmulationStation **once** for the whole
   session, repeats each variant N rounds (median and spread), measures the encoder's CPU and
   supports variant axes: timestamps, power save, nice, CPU load, mode, preset, receiver
   (ffmpeg as is, ffmpeg low latency ≈ ffplay, VLC through its `scene` filter, mpv through
   `--vo=image` if installed).

## Acceptance criteria

- HTTP/TCP: the latency no longer includes the wait before connecting (old bench: 3.81 s in TCP).
- UDP: no worse than the current pipeline (0.85 s with the old bench and the same receiver).
- Power save and priority: adopted only if the bench shows an improvement; otherwise they're
  documented and left off.
- The panel offers RTP, translated into all four languages; all the tests pass; the README has the
  measured table and the receiver commands.

## Out of scope

Audio (it would need `snd-aloop` on the console and changes the pipeline), a hardware encoder
(not available), and rewriting the daemon.
