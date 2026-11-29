# Latency and Smoothness Optimization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the console→PC stream low-latency and smooth (no added delay in HTTP/TCP, less jitter),
with every change measured with a bench that uses the same command the daemon ships.

**Architecture:** The daemon keeps launching ffmpeg (no hardware encoder available). `build_command`
changes how it timestamps and adds an RTP+SDP mode; the daemon manages Wi-Fi power save and the
encoder's priority; the bench moves to Python and builds its variants with `build_command`.

**Tech Stack:** Python 3.12 (console, stdlib only), ffmpeg 7.1.1 + libx264 (console), bash, pytest.

**Spec:** `docs/superpowers/specs/2026-11-28-latency-optimization-design.md`

## Global Constraints

- Console: Python 3.12 standard library only; no new dependencies to install.
- The panel keeps working: the socket protocol only gains things (it doesn't change or remove anything).
- Panel texts: English msgids, translated into es-419, pt-BR and fr (gettext catalogs in
  `console/locale`, `tools/i18n-update.sh`); the layout tests in all four languages must pass.
- The tests run without pygame, without ffmpeg and without a console (`python3 -m pytest -q`).
- Comments in Spanish, like the rest of the code.
- A default value (power save, nice, presets) is adopted only if the bench measures it (Task 6).

## Review Focus

- The console with no `iw`, or with the interface named `rename_wlan0` (see `install.sh:146`): starting the
  stream must not fail; power save is simply not touched.
- The daemon stops (SIGTERM) or the stream stops: power save goes back to how it was (not left off).
- `config.json` with `encoder_nice` outside -20..19 or not an integer: it falls back to the default with a notice.
- RTP mode without a destination: same `no_target` error as UDP.
- HTTP: a player that disconnects and reconnects (ffmpeg `-listen 1` exits) doesn't build up delay.

---

### Task 1: capture-clock timestamps in `build_command`

**Files:**
- Modify: `console/screencastd.py` (`build_command`, ~line 72)
- Test: `tests/test_ssproto.py`

**Interfaces:**
- Produces: `build_command(cfg, progress_path=PROGRESS_PATH, tuning=None) -> list[str]`.
  `tuning` is a dict only for the bench; key `"timestamps"`: `"capture"` (default) | `"frames"`
  (old pipeline: `settb=AVTB,setpts=N/fps/TB,fps=N,format=yuv420p`, without the input flags).

- [ ] **Step 1: failing tests** in `tests/test_ssproto.py`:
  - `test_las_marcas_de_tiempo_son_las_de_captura`: `-fflags` followed by `+nobuffer` and
    `-use_wallclock_as_timestamps` followed by `1` appear **before** `-i`; the value after `-vf`
    is exactly `fps=30,format=yuv420p` (with `_cfg()` at 30 fps) and doesn't contain `setpts`.
  - `test_mpegts_marca_la_discontinuidad_inicial`: in udp and http, `-mpegts_flags` followed by
    `+initial_discontinuity`; in tcp (`-f h264`) it doesn't appear.
  - `test_el_banco_puede_pedir_el_pipeline_antiguo`: with `tuning={"timestamps": "frames"}` the
    `-vf` is `settb=AVTB,setpts=N/30/TB,fps=30,format=yuv420p` and there's no `-use_wallclock_as_timestamps`.
- [ ] **Step 2:** `python3 -m pytest -q tests/test_ssproto.py` → the three fail.
- [ ] **Step 3:** implement it; a comment on the reason (the catch-up after the probe / after an
  encoder stall, measured: 15.9 s of video in 9.5 s).
- [ ] **Step 4:** the whole suite passes.
- [ ] **Step 5:** commit `fix(stream): marcas de tiempo del reloj de captura ...`.

### Task 2: RTP + SDP mode

**Files:**
- Modify: `console/sscfg.py` (`MODES`), `console/screencastd.py` (`build_command`, `vlc_url`,
  `start` no_target), `console/menu.py` (`MODES`, `vlc_url`, help), `console/locale/*.po`
  (+ `.pot` via `tools/i18n-update.sh`)
- Test: `tests/test_ssproto.py`, `tests/test_daemon.py`, `tests/test_menu.py`, `tests/test_sscfg.py`

**Interfaces:**
- Consumes: `build_command` from Task 1.
- Produces: `sscfg.MODES == ("udp", "http", "tcp", "rtp")`; `screencastd.SDP_PATH =
  "/userdata/screenstream/stream.sdp"`; `build_command(..., sdp_path=SDP_PATH)` for rtp produces
  `-f rtp -sdp_file <sdp_path> rtp://<target>:<port>?pkt_size=1200`; `vlc_url()` for rtp returns
  `"smb://<console_ip>/share/screenstream/stream.sdp"` (the daemon and `menu.vlc_url` agree).

- [ ] **Step 1: failing tests:** `test_build_command_rtp` (the args above, without `-mpegts_flags`);
  `test_rtp_sin_destino_da_no_target` (daemon, like UDP); `test_sscfg_acepta_rtp`;
  `test_la_conexion_ofrece_rtp` (menu: 4th option "RTP + SDP (advanced)", `("set", {"mode": "rtp"})`);
  `test_la_url_rtp_es_el_sdp` (menu.vlc_url); the Destination row is enabled in rtp (it needs a
  destination, like udp).
- [ ] **Step 2:** they fail.
- [ ] **Step 3:** implement it. In the menu, "needs a destination" = `mode in ("udp", "rtp")` (today it's only
  udp: `_abrir`, `_vista_filas`, `_valor`, help). Option description: "The lowest delay with
  mpv or ffplay. Open stream.sdp (it's in the console's shared folder)." New texts → run
  `tools/i18n-update.sh` and translate them in the three `.po`.
- [ ] **Step 4:** the whole suite passes (catalogs and layout in all four languages included).
- [ ] **Step 5:** commit `feat(stream): modo RTP con SDP`.

### Task 3: Wi-Fi without power save while streaming

**Files:**
- Create: `console/sswifi.py`
- Modify: `console/screencastd.py` (`start`, `stop`, `shutdown`), `console/sscfg.py`, `install.sh`
  and `uninstall.sh` (copy/remove `sswifi.py`; the import check)
- Test: `tests/test_sswifi.py`, `tests/test_daemon.py`, `tests/test_sscfg.py`

**Interfaces:**
- Produces: `sswifi.wireless_iface(sys_class_net="/sys/class/net") -> str | None` (the first
  interface with a `wireless/` subdirectory or `phy80211`); `sswifi.get_power_save(iface, run=subprocess.run)
  -> bool | None` (parses `Power save: on|off` from `iw dev <iface> get power_save`; None if it fails);
  `sswifi.set_power_save(iface, on: bool, run=subprocess.run) -> bool`.
  `sscfg.DEFAULT_CONFIG["wifi_powersave_off"] = True` (boolean).
  The daemon: `self._ps_previo` holds the previous state; `start()` turns it off if the setting is enabled and it was
  on; `stop()`/`shutdown()` restore it only if the daemon turned it off.

- [ ] **Step 1: failing tests:** sswifi with a fake `run` (`on`, `off`, iw missing → None,
  non-zero exit code → None); `wireless_iface` with a tmp_path that has `wlan0/wireless` and
  `rename_wlan0/phy80211`; daemon: start turns it off and stop restores it; if it was already off it
  doesn't touch it; without an interface the start still works; shutdown restores it; with
  `wifi_powersave_off=False` it doesn't touch it.
- [ ] **Step 2:** they fail.
- [ ] **Step 3:** implement it (the `run` call with `timeout=3`, catching OSError/SubprocessError).
- [ ] **Step 4:** the suite passes.
- [ ] **Step 5:** commit `feat(daemon): sin ahorro de energia del Wi-Fi mientras se emite`.

### Task 4: encoder priority

**Files:**
- Modify: `console/sscfg.py`, `console/screencastd.py` (`start`, the Popen)
- Test: `tests/test_sscfg.py`, `tests/test_daemon.py`

**Interfaces:**
- Produces: `sscfg.DEFAULT_CONFIG["encoder_nice"] = 0` (provisional; Task 6 decides it),
  `sscfg.NICE_RANGE = (-20, 19)`; Popen with `preexec_fn` that calls `os.nice(n)` when `n != 0`
  (and `start_new_session=True` as now).

- [ ] **Step 1: failing tests:** validate rejects `-21`, `20`, `"5"`, `True` and accepts `-5`;
  the daemon passes a `preexec_fn` to Popen when `encoder_nice=-5` (the fixture's fake_popen
  captures kwargs) and none when it's 0.
- [ ] **Step 2:** they fail. **Step 3:** implement it. **Step 4:** suite. **Step 5:** commit.

### Task 5: bench v2 and receivers

**Files:**
- Create: `tools/bench.py`, `tools/watch.sh`
- Test: `tests/test_bench.py`, `tests/test_watch.py`

**Interfaces:**
- Consumes: `screencastd.build_command(cfg, progress_path, tuning, sdp_path)`.
- Produces (pure, testable in `tools/bench.py`):
  - `parse_variant(text) -> dict`: `"nombre:clave=valor,clave=valor"`; known keys and values:
    `ts=capture|frames`, `ps=on|off`, `nice=<int>`, `load=<int 0..4>`, `mode=udp|http|tcp|rtp`,
    `preset=<x264>`, `fps=<int>`, `gop=<int>`, `rx=ffmpeg|lowlat|vlc`; an unknown key → `ValueError`.
  - `encoder_argv(variant, target_ip, port) -> list[str]` (calls `build_command` with
    `DEFAULT_CONFIG` + the variant).
  - `receiver_argv(rx, url_or_sdp) -> list[str]`: `ffmpeg` = as in the old bench;
    `lowlat` = ffmpeg with `-fflags nobuffer -flags low_delay -probesize 32 -analyzeduration 0`
    (what ffplay uses); `vlc` = `flatpak run --command=vlc org.videolan.VLC -I dummy --no-one-instance
    --no-audio --avcodec-hw=none --vout=dummy --video-filter=scene --scene-format=png --scene-ratio=1
    --scene-width=16 --scene-height=12 --scene-path=<dir> --network-caching=100` (latency =
    mtime of the first red PNG).
  - `summarize(samples) -> dict` with `median`, `min`, `max`, `n` (latencies in s).
  - The session (not unit-tested; dry-run yes): **asks for confirmation** (`--yes` to skip it),
    stops the production stream through the socket, kills ES **once**, per round paints the fb
    black → waits 3 s → red with T0 → detects; measures the encoder's CPU (`/proc/<pid>/stat`);
    `load=N` launches N busy loops on the console; at the end it restores power save, ES and
    the stream if it was on. `--rounds` (default 3), `--json`.
  - `tools/watch.sh --player vlc|mpv|ffplay --mode udp|http|tcp|rtp [--host IP] [--port P]
    [--print]`: launches (or with `--print` prints) the receiver with low-latency flags; for rtp it
    writes a local SDP (`m=video <port> RTP/AVP 96`, `a=rtpmap:96 H264/90000`,
    `a=fmtp:96 packetization-mode=1`).
- [ ] **Step 1: failing tests** for the pure functions and for `watch.sh --print` (one line
  per player/mode with the expected flags: VLC `--network-caching=100`, mpv `--profile=low-latency`,
  ffplay `-fflags nobuffer -flags low_delay`).
- [ ] **Step 2:** they fail. **Step 3:** implement. **Step 4:** suite + `python3 tools/bench.py
  --dry-run` lists the variants. **Step 5:** commit.

### Task 6: measuring on the console and choosing the defaults

**Requires the user's OK:** it stops EmulationStation for the whole session (~10 min).

- [ ] **Step 1:** install the branch (`./install.sh`) and run the bench, 3 rounds:
  1. timestamps: `ts=frames` vs `ts=capture` in udp, http and tcp (rx=ffmpeg, like the old bench);
  2. receivers: `rx=ffmpeg|lowlat|vlc` in udp; and `rtp` with lowlat;
  3. power save `ps=on|off` (udp, lowlat);
  4. priority under load: `load=3` with `nice=0|-5|-10` (fps, drops, latency);
  5. presets: smooth/balanced/light (latency, bitrate, CPU).
- [ ] **Step 2:** adopt defaults only where it measures better (encoder_nice, wifi_powersave_off, presets);
  update `DEFAULT_CONFIG`, `menu.QUALITY` and their tests if anything changes.
- [ ] **Step 3:** README (es/en): measured table, receiver commands (watch.sh and by hand),
  profiles, system tips; CHANGELOG. Commit.

### Task 7: verification on the console and review

- [ ] **Step 1:** `./install.sh`; with the real panel: switch to RTP and back, a quality change while
  streaming, VLC with the README command; check that `power_save` goes back to how it was when stopping.
- [ ] **Step 2:** a fresh reviewer for the whole branch; fix what's valid; suite; push.
