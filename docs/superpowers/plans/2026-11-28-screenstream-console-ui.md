# ScreenStream v0.3.0 — UI de consola y minimización de latencia

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Una app en la propia consola (pygame, 640×480, mando) que muestre el estado real del stream, permita configurarlo y lo encienda con un botón, más un banco de pruebas que deje la configuración de latencia óptima por defecto.

**Architecture:** Un daemon Python (`screencastd.py`) es dueño del proceso de ffmpeg y expone un socket Unix con protocolo JSON. ffmpeg escribe **directo** al transporte (el daemon NO está en el camino de los datos, para no añadir búfer ni corromper el MPEG-TS) y el daemon lee las métricas reales del propio ffmpeg vía `-progress`. La UI pygame es un cliente del socket y un consumidor del estado; el daemon sobrevive a la UI.

**Tech Stack:** Python 3.12 (consola) / 3.14 (PC de desarrollo), pygame 2.5.2, ffmpeg 7.1.1, pytest 9.1.1, bash.

**Spec:** `docs/superpowers/specs/2026-11-28-screenstream-ui-design.md`
**Gap analysis:** `docs/superpowers/specs/2026-11-28-gap-analysis.md`

## Global Constraints

- Rutas fijas en la consola: config `/userdata/screenstream/config.json`, daemon `/userdata/screenstream/screencastd.py`, UI `/userdata/screenstream/ui.py`, launcher `/userdata/roms/ports/ScreenStream.sh`, socket `/var/run/screenstream.sock`, descubrimiento UDP `8007`.
- Python de la consola: **3.12.8**, pygame **2.5.2**, ffmpeg **7.1.1**. El PC de desarrollo tiene Python **3.14.10** y pytest **9.1.1** pero **no** tiene pygame: todo lo que se testea en el PC **no puede importar pygame**.
- Constantes de pygame (medidas en la consola): `JOYHATMOTION=1538`, `JOYBUTTONDOWN=1539`, `JOYBUTTONUP=1540`, `JOYDEVICEADDED=1541`. Valores del hat: arriba `1`, derecha `2`, abajo `4`, izquierda `8`.
- Mapa de botones (de `es_input.cfg`, bloque `Anbernic RG40XX-H Controller`): A=`3`, B=`4`, X=`6`, Y=`5`, START=`10`, SELECT=`9`, Función=`11`, L1=`7`, R1=`8`, L2=`13`, R2=`14`, L3=`12`, R3=`15`, cruceta=`hat 0`.
- La UI **solo** dibuja; el daemon **solo** controla. Ninguno de los dos toca `fb0` salvo la UI.
- El daemon **nunca** reenvía los bytes del stream.
- `pkill -f` está **prohibido** en cualquier script del repo: se mata por PID leyendo `/proc/*/cmdline` (el patrón coincidiría con el propio script y se mataría a sí mismo).
- Español en los textos visibles de la UI; inglés en los comentarios del código.
- Cada commit de este plan va a la rama `feature/console-ui` (PR #1).
- Acceso a la consola de pruebas: `root@192.168.100.212`, contraseña `linux`. En este entorno hay
  `sshpass` no instalado → usar `SSH_ASKPASS` (ver `roms-lib.sh` del repo `anbernic`, que ya lo
  resuelve) o `sshpass -p linux ssh ...`. La consola debe estar **alcanzable por SSH**; si el
  router aísla la red de invitados, conectar la consola y el PC a `CLAROWIFI1` (192.168.100.0/24).

## Review Focus

Los cinco fallos que el spec implica pero que ningún test del plan cubre explícitamente, por orden de probabilidad de morder:

1. **A y B invertidos** → el usuario pulsa lo que cree que es "A" y en vez de confirmar, sale de la app. Mitigación: flag `swap_ab` + test unitario que fija la tabla.
2. **Dos encoders a la vez** → el puerto queda ocupado y la CPU se va a 2 núcleos. Mitigación: el daemon comprueba el puerto antes de arrancar y guarda un pidfile.
3. **El stream muere al cerrar la UI** → la TV se queda en negro (viola el requisito D2). Mitigación: el daemon va en su propia sesión (`setsid`).
4. **`config.json` corrupto** → la consola se queda sin stream y sin explicación. Mitigación: el daemon cae a los defaults y lo reporta en `last_error`.
5. **El cliente se desconecta** → el stream se queda colgado en vez de re-escuchar. Mitigación: el bucle de ffmpeg se relanza; hay que comprobar que el listener vuelve.

---

## Estructura de ficheros

| Fichero | Responsabilidad | ¿Importa pygame? |
|---|---|---|
| `console/sscfg.py` | cargar/validar/guardar `config.json` | no |
| `console/ssmetrics.py` | parsear el fichero `-progress` de ffmpeg | no |
| `console/ssclients.py` | buscar el peer de un puerto en `/proc/net/tcp` | no |
| `console/ssproto.py` | codificar/decodificar el protocolo JSON del socket | no |
| `console/screencastd.py` | daemon: supervisor de ffmpeg, servidor del socket, descubrimiento | no |
| `console/layout.py` | estado → lista de operaciones de dibujo (puro) | no |
| `console/inputmap.py` | evento de pygame → nombre de acción (puro) | no |
| `console/ui.py` | app pygame: entrada, bucle, render | sí |
| `console/ScreenStream.sh` | launcher de ES: asegura el daemon y hace `exec` de la UI | no |
| `tools/latency-bench.sh` | banco de pruebas de latencia | no |
| `tests/test_*.py` | tests (pytest, en el PC) | no |

---

### Task 1: Banco de pruebas de latencia

**Files:**
- Create: `tools/latency-bench.sh`
- Create: `tests/test_latency_bench.py`
- Modify: `console/stream.sh` (los defaults salen de aquí)

**Interfaces:**
- Consumes: nada (es la primera task).
- Produces: `tools/latency-bench.sh --host <IP> [--port <p>] [--variants <lista>] [--json <salida>]` → imprime una tabla `variante | latencia_s | bitrate_kbps | fps` y escribe JSON opcional. La variante ganadora se aplica a `console/stream.sh` y a `config.json`.

- [ ] **Step 1: Escribir el test que falla**

```python
# tests/test_latency_bench.py
def test_bench_emite_una_fila_por_variante(tmp_path):
    out = run_bench("--variants", "gop4,gop6", "--dry-run")
    lines = [l for l in out.splitlines() if l.strip() and not l.startswith("#")]
    assert lines[0].split() == ["variante", "latencia_s", "bitrate_kbps", "fps"]
    assert len(lines) == 3          # cabecera + 2 variantes
```

`--dry-run` debe listar las variantes sin tocar la consola: es lo que permite testearlo en el PC.

- [ ] **Step 2: Ejecutar el test y ver que falla**

Run: `pytest tests/test_latency_bench.py -v`
Expected: FAIL — "no such file or directory: tools/latency-bench.sh"

- [ ] **Step 3: Implementar `tools/latency-bench.sh`**

Interfaz exacta:
- `--host IP` (por defecto `192.168.100.212`), `--port P` (8008), `--mode udp|http|tcp` (udp),
  `--variants a,b,c` (por defecto `gop4,gop6,gop12,realtimeoff_gop6,superfast_gop6,fps24`),
  `--dry-run` (solo lista), `--json RUTA` (volca los resultados).
- Variante = `gop<N>` | `realtimeoff_gop<N>` | `superfast_gop<N>` | `fps<N>_gop6`.

Método de medición (idéntico al validado a mano, sin artefactos):

1. Por SSH, en la consola: parar ES (`pkill -f emulationstation` está prohibido → matar por PID
   leyendo `/proc/*/cmdline`), esperar 2 s, anotar `T0=$(date +%s.%3N)`, escribir un frame ROJO
   puro en `/dev/fb0` (`bytes([0,0,255,255]) * (640*960)`), y relanzar ES.
2. En el cliente: `ffmpeg -i <url> -vf "format=rgb24,select='gt(r\,220)*lt(g\,70)*lt(b\,70)'" -fps_mode passthrough -f image2 <work>/red-%03d.png` **arrancado antes** del marcador.
3. `latencia = mtime(primer PNG rojo) − T0 − desfase`, con `desfase = RTT_ping/2`.
4. Reiniciar el stream de producción al terminar (en modo `udp`, destino `target` de la config).

Cada variante se mide con su propio comando de ffmpeg, cambiando **solo** esos parámetros sobre la
línea base:

```
-f fbdev -framerate {fps} -i /dev/fb0
-vf "settb=AVTB,setpts=N/{fps}/TB,realtime,fps={fps},format=yuv420p"
-c:v libx264 -preset {preset} -tune zerolatency -bf 0 -g {gop} -r {fps}
-profile:v baseline -pix_fmt yuv420p
-flush_packets 1 -muxdelay 0 -muxpreload 0
```

(`realtimeoff_gopN` = la misma línea pero sin el filtro `realtime`; `fpsN` = distinto `-framerate`,
`-r` y `fps` del filtro.)

- [ ] **Step 4: Ejecutar el test y ver que pasa**

Run: `pytest tests/test_latency_bench.py -v`
Expected: PASS

- [ ] **Step 5: Ejecutar el banco real y quedarse con la ganadora**

Run: `cd tools && ./latency-bench.sh --host 192.168.100.212`
Expected: una tabla con las 6 variantes. La variante con **menor latencia** (desempate: menor
bitrate) pasa a ser el default de `console/stream.sh` (`gop`, `preset`, `fps`) y a
`config.json` en la consola.

Anota los números en `CHANGELOG.md`.

- [ ] **Step 6: Commit**

```bash
git add tools/latency-bench.sh tests/test_latency_bench.py console/stream.sh CHANGELOG.md
git commit -m "feat(tools): banco de pruebas de latencia y defaults gateways"
```

---

### Task 2: Configuración en `config.json`

**Files:**
- Create: `console/sscfg.py`
- Create: `tests/test_sscfg.py`

**Interfaces:**
- Consumes: nada.
- Produces:
  - `DEFAULT_CONFIG: dict` — `{"version":1,"mode":"udp","target":"","port":8008,"fps":30,"gop":6,"preset":"ultrafast","swap_ab":False}`
  - `load_config(path: str) -> tuple[dict, list[str]]` → (config saneada, lista de avisos). Nunca lanza.
  - `save_config(path: str, cfg: dict) -> None` → escritura atómica (`tmp` + `os.replace`).
  - `validate(cfg: dict) -> tuple[dict, list[str]]` → (config saneada, lista de errores).

- [ ] **Step 1: Escribir el test que falla**

Primero crear `pytest.ini` en la raíz del repo (para que `console/` esté en el path de imports):

```ini
[pytest]
pythonpath = console
testpaths = tests
```

```python
# tests/test_sscfg.py
def test_config_corrupta_cae_a_los_defaults(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("{ esto no es json")
    cfg, avisos = sscfg.load_config(str(p))
    assert cfg == sscfg.DEFAULT_CONFIG
    assert avisos and "json" in avisos[0].lower()

def test_valida_rangos():
    cfg, errs = sscfg.validate({"mode": "nope", "port": 99999, "fps": 0, "gop": 500})
    assert cfg["mode"] == "udp"
    assert cfg["port"] == 8008 and cfg["fps"] == 30 and cfg["gop"] == 6
    assert len(errs) == 4

def test_guardado_atomico(tmp_path):
    p = tmp_path / "config.json"
    sscfg.save_config(str(p), dict(sscfg.DEFAULT_CONFIG, gop=12))
    assert sscfg.load_config(str(p))[0]["gop"] == 12
    assert not (tmp_path / "config.json.tmp").exists()
```

- [ ] **Step 2: Ejecutar el test y ver que falla**

Run: `pytest tests/test_sscfg.py -v`
Expected: FAIL — "ModuleNotFoundError: No module named 'sscfg'"

- [ ] **Step 3: Implementar `console/sscfg.py`**

- Rangos válidos: `mode` ∈ {udp,http,tcp}; `port` 1-65535; `fps` 5-60; `gop` 1-60;
  `preset` ∈ la escalera de x264 (ultrafast, superfast, veryfast, faster, fast, medium, slow);
  `target` = IPv4 o multicast 224.0.0.0/4 o vacío; `swap_ab` booleano.
- Cada valor inválido se sustituye por el default y se añade un aviso.
- `load_config` sobre un fichero inexistente → defaults sin avisos.
- `save_config` escribe con `json.dump(..., indent=2)` en `path + ".tmp"` y hace `os.replace`.

- [ ] **Step 4: Ejecutar el test y ver que pasa**

Run: `pytest tests/test_sscfg.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add console/sscfg.py tests/test_sscfg.py
git commit -m "feat(config): carga, validacion y guardado atomico de config.json"
```

---

### Task 3: Métricas de ffmpeg y detección de clientes

**Files:**
- Create: `console/ssmetrics.py`
- Create: `console/ssclients.py`
- Create: `tests/test_ssmetrics.py`
- Create: `tests/test_ssclients.py`

**Interfaces:**
- Consumes: nada.
- Produces:
  - `ssmetrics.parse_progress_text(text: str) -> dict` → `{"frame":int,"fps":float,"bitrate_kbps":float,"dup_frames":int,"drop_frames":int,"out_time_us":int}`; claves ausentes → 0.
  - `ssmetrics.read_progress(path: str) -> dict` → parsea el fichero; si no existe, `{}`.
  - `ssclients.peer_for_port(port: int, proc_net_tcp: str) -> str|None` → IPv4 del peer de la
    conexión `ESTABLISHED` con ese puerto local, o `None`.

- [ ] **Step 1: Escribir los tests que fallan**

```python
# tests/test_ssmetrics.py
def test_parse_progress():
    d = ssmetrics.parse_progress_text(
        "frame=90\nfps=30.00\nbitrate=3058.5kbits/s\ndup_frames=0\ndrop_frames=2\nout_time_us=3000000\n")
    assert d["frame"] == 90 and d["fps"] == 30.0
    assert d["bitrate_kbps"] == 3058.5 and d["drop_frames"] == 2

def test_parse_progress_ignora_claves_desconocidas():
    assert ssmetrics.parse_progress_text("frame=1\nstream_0_0_q=-1.0\n")["frame"] == 1

# tests/test_ssclients.py
def test_peer_de_una_conexion_establecida():
    # /proc/net/tcp: local 0100007F:1F40  remote 0100007F:C350  estado 01 (ESTABLISHED)
    tcp = ("  0: 0100007F:1F40 0100007F:C350 01 00000000:00000000 00:00000000 00000000  0 0 0 0 0 0\n")
    assert ssclients.peer_for_port(8008, tcp) == "127.0.0.1"

def test_sin_conexion_devuelve_none():
    assert ssclients.peer_for_port(8008, "") is None
```

- [ ] **Step 2: Ejecutar los tests y ver que fallan**

Run: `pytest tests/test_ssmetrics.py tests/test_ssclients.py -v`
Expected: FAIL — "ModuleNotFoundError: No module named 'ssmetrics'"

- [ ] **Step 3: Implementar `console/ssmetrics.py`**

`parse_progress_text` parsea líneas `clave=valor`; `bitrate` acepta `3058.5kbits/s` (kbps) y
`N/A` (0); `fps` acepta `30.00` y `N/A` (0).

- [ ] **Step 4: Implementar `console/ssclients.py`**

`peer_for_port` parsea `/proc/net/tcp`: para cada línea, `local_addr:local_port` en hexadecimal,
estado `01` = ESTABLISHED. Convierte la dirección remota little-endian a IPv4 con `socket.inet_ntoa`.
El estado en el fichero real es `01` en la columna 4; la IP local también se decodifica para
comparar (el puerto local se compara en hexadecimal).

- [ ] **Step 5: Ejecutar los tests y ver que pasan**

Run: `pytest tests/test_ssmetrics.py tests/test_ssclients.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add console/ssmetrics.py console/ssclients.py tests/test_ssmetrics.py tests/test_ssclients.py
git commit -m "feat(metrics): lectura de -progress y deteccion de cliente en /proc/net/tcp"
```

---

### Task 4: El daemon

**Files:**
- Create: `console/ssproto.py`
- Create: `console/screencastd.py`
- Create: `tests/test_ssproto.py`

**Interfaces:**
- Consumes: `sscfg.load_config/save_config/validate`, `ssmetrics.read_progress`,
  `ssclients.peer_for_port`.
- Produces:
  - `ssproto.parse_request(line: str) -> dict` → lanza `ssproto.ProtocolError` si la línea no es
    JSON válido o le falta `cmd`.
  - `ssproto.format_response(obj: dict) -> str` → JSON con `\n` final.
  - `screencastd.build_command(cfg: dict, progress_path: str) -> list[str]` → la línea de ffmpeg
    completa (sin shell).
  - `screencastd.Daemon` con: `start()`, `stop()`, `status() -> dict`, `set(key, value) -> dict`,
    `clients() -> list[dict]`, `serve_forever()`, `handle_connection(conn)`.

**Comando de ffmpeg (fijado por el spec, idéntico al del Task 1):**

```
ffmpeg -hide_banner -loglevel warning
  -f fbdev -framerate {fps} -i /dev/fb0
  -vf "settb=AVTB,setpts=N/{fps}/TB,realtime,fps={fps},format=yuv420p"
  -c:v libx264 -preset {preset} -tune zerolatency -bf 0 -g {gop} -r {fps}
  -profile:v baseline -pix_fmt yuv420p
  -flush_packets 1 -muxdelay 0 -muxpreload 0
  -progress {progress_path}
  {salida}
```

Salidas por modo:
- udp: `-f mpegts "udp://{target}:{port}?pkt_size=1316&flush_packets=1"`
- http: `-listen 1 -f mpegts "http://0.0.0.0:{port}/stream.ts"`
- tcp: `-listen 1 -f h264 "tcp://0.0.0.0:{port}?listen=1"`

- [ ] **Step 1: Escribir el test que falla**

```python
# tests/test_ssproto.py
def test_parse_request_valido():
    assert ssproto.parse_request('{"cmd":"status"}\n') == {"cmd": "status"}

def test_parse_request_invalido():
    with pytest.raises(ssproto.ProtocolError):
        ssproto.parse_request("no json")
    with pytest.raises(ssproto.ProtocolError):
        ssproto.parse_request('{"no":"cmd"}\n')

def test_format_response_termina_en_salto():
    assert ssproto.format_response({"ok": True}) == '{"ok": true}\n'

def test_build_command_udp():
    cmd = screencastd.build_command(
        {"mode":"udp","target":"10.0.0.5","port":8008,"fps":30,"gop":6,"preset":"ultrafast"},
        "/tmp/p.txt")
    assert cmd[:2] == ["ffmpeg", "-hide_banner"]
    assert "udp://10.0.0.5:8008?pkt_size=1316&flush_packets=1" in cmd
    assert "-g" in cmd and cmd[cmd.index("-g")+1] == "6"
    assert "/tmp/p.txt" in cmd
```

- [ ] **Step 2: Ejecutar el test y ver que falla**

Run: `pytest tests/test_ssproto.py -v`
Expected: FAIL — "ModuleNotFoundError: No module named 'ssproto'"

- [ ] **Step 3: Implementar `console/ssproto.py`**

`parse_request` acepta una línea con espacios alrededor; `format_response` usa
`json.dumps(obj, separators=(",", ":"))` + `"\n"`. `ProtocolError` hereda de `ValueError`.

- [ ] **Step 4: Implementar `console/screencastd.py`**

Estructura:

- `Daemon.__init__(config_path, sock_path, progress_path, discover_port=8007)`.
- **Supervisor de ffmpeg**: `start()` comprueba que el puerto esté libre (con `ss -lnt`); si no,
  deja `state="error"` y `last_error="puerto ocupado"` y **no** relanza en bucle cerrada.
  Lanza ffmpeg con `subprocess.Popen(cmd, start_new_session=True)`. Un hilo vigila el proceso: si
  muere, lo relanza con backoff 1→2→4→8→30 s y suma `encoder_restarts`.
- **Métricas**: un hilo lee el fichero `-progress` cada 500 ms y guarda el último dict.
- **Cliente**: `client` = `ssclients.peer_for_port(port, open("/proc/net/tcp").read())` para
  http/tcp; para udp, la última IP anunciada.
- **Target vacío:** en modo `udp`, si `target` está vacío el daemon **no** arranca el encoder:
  publica `last_error="sin destino UDP"` y espera al primer anuncio por `udp/8007` (R3 del
  pre-flight).
- **Descubrimiento**: un socket UDP en `8007`; cada datagrama cambia `target` a la IP origen,
  reinicia el encoder y guarda la IP en un deque de las 10 últimas.
- **Socket de control**: `socket.socket(AF_UNIX, SOCK_STREAM)` en `/var/run/screenstream.sock`,
  chmod 0600. Acepta clientes; cada línea se lee con `parse_request` y se responde con
  `format_response`. Comandos: `status`, `start`, `stop`, `set`, `clients`, `subscribe`.
  - `set` valida la clave con `sscfg.validate`; si el valor es inválido responde
    `{"ok":false,"error":"..."}`; si es válido, guarda y reinicia el encoder.
  - `subscribe` deja la conexión en modo push: el daemon le manda `{"event":"status","data":{…}}`
    en cada cambio y como mucho cada 500 ms.
- **`status()`** devuelve exactamente las claves del §7 del spec: `state`, `mode`, `target`,
  `port`, `fps`, `gop`, `preset`, `bitrate_kbps`, `fps_measured`, `frame`, `dup_frames`,
  `drop_frames`, `client`, `uptime_s`, `encoder_restarts`, `last_error`.
- `SIGTERM`/`SIGINT` → para ffmpeg, borra el socket y sale.

- [ ] **Step 5: Ejecutar los tests y ver que pasan**

Run: `pytest tests/test_ssproto.py -v`
Expected: PASS

- [ ] **Step 6: Probar el daemon en la consola**

```bash
scp console/sscfg.py console/ssmetrics.py console/ssclients.py console/ssproto.py console/screencastd.py \
    root@192.168.100.212:/userdata/screenstream/
ssh root@192.168.100.212 'python3 /userdata/screenstream/screencastd.py &'
ssh root@192.168.100.212 'printf "{\"cmd\":\"status\"}\n" | nc -U /var/run/screenstream.sock'
```

Expected: un JSON con `state`, `bitrate_kbps` > 0 tras unos segundos, y `client` con la IP del PC.

- [ ] **Step 7: Comprobar que no hay dos encoders**

Run: `ssh root@192.168.100.212 'ls /proc/*/cmdline | while read f; do tr "\0" " " < $f; echo; done | grep -c "fbdev -framerate"'`
Expected: `1`

- [ ] **Step 8: Comprobar que el stream sobrevive a la desconexión del cliente**

Con un cliente VLC conectado al stream, cerrar el cliente y, 3 s después, comprobar que el encoder
sigue vivo y que el puerto vuelve a escuchar:

```bash
ssh root@192.168.100.212 'sleep 3; ss -lnt | grep -c 8008; ls /proc/*/cmdline | while read f; do tr "\0" " " < $f; echo; done | grep -c "fbdev -framerate"'
```

Expected: `1` y `1` (el bucle de ffmpeg se relanza solo tras la desconexión).

- [ ] **Step 9: Commit**

```bash
git add console/ssproto.py console/screencastd.py tests/test_ssproto.py
git commit -m "feat(daemon): screencastd con socket de control, metricas y descubrimiento"
```

---

### Task 5: Layout e inputs de la UI (lógica pura)

**Files:**
- Create: `console/layout.py`
- Create: `console/inputmap.py`
- Create: `tests/test_layout.py`
- Create: `tests/test_inputmap.py`

**Interfaces:**
- Consumes: nada.
- Produces:
  - `inputmap.JOY_BUTTON_DOWN = 1539`, `JOY_HAT_MOTION = 1538` (constantes de pygame, medidas).
  - `inputmap.BUTTONS: dict[int, str]` → `{3:"a",4:"b",5:"y",6:"x",9:"select",10:"start",
    11:"fn",7:"l1",8:"r1",13:"l2",14:"r2",12:"l3",15:"r3"}`.
  - `inputmap.HAT: dict[int, str]` → `{1:"up",2:"right",4:"down",8:"left"}`.
  - `inputmap.map_event(event_type: int, button: int, value: int, hat: int, swap_ab: bool) -> str|None`
    → `"a"`, `"b"`, `"up"`, `"down"`, … o `None`.
  - `layout.build_view(status: dict, selected: str, show_help: bool) -> list[dict]` → cada dict es
    `{"kind":"text"|"rect"|"line","text":str,"x":int,"y":int,"size":int,"color":tuple,"fill":bool}`.

- [ ] **Step 1: Escribir los tests que fallan**

```python
# tests/test_inputmap.py
def test_boton_a_por_defecto():
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 3, 1, 0, False) == "a"

def test_swap_ab_invierte_confirmar_y_salir():
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 4, 1, 0, True) == "a"
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 3, 1, 0, True) == "b"

def test_cruceta_es_hat():
    assert inputmap.map_event(inputmap.JOY_HAT_MOTION, 0, 1, 0, False) == "up"
    assert inputmap.map_event(inputmap.JOY_HAT_MOTION, 0, 4, 0, False) == "down"

def test_soltar_el_boton_no_es_una_accion():
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 3, 0, 0, False) is None

# tests/test_layout.py
def test_la_url_de_vlc_se_muestra():
    status = {"state":"on","mode":"udp","target":"192.168.100.215","port":8008,
              "bitrate_kbps":3058,"fps_measured":30.0,"client":"192.168.100.215"}
    textos = [o["text"] for o in layout.build_view(status, "mode", False)]
    assert any("udp://" in t for t in textos)
    assert any("192.168.100.215" in t for t in textos)
    assert any("3058" in t for t in textos)

def test_estado_off_se_distingue_de_on():
    off = [o for o in layout.build_view({"state":"off"}, "mode", False) if o.get("text")]
    assert any("OFF" in o["text"] for o in off)
```

- [ ] **Step 2: Ejecutar los tests y ver que fallan**

Run: `pytest tests/test_layout.py tests/test_inputmap.py -v`
Expected: FAIL — "ModuleNotFoundError: No module named 'inputmap'"

- [ ] **Step 3: Implementar `console/inputmap.py`**

`map_event` devuelve la acción solo en la fase de pulsación (`JOYBUTTONDOWN` con `value==1`, o
`JOYHATMOTION` con `value != 0`). `swap_ab` intercambia `"a"`↔`"b"`.

- [ ] **Step 4: Implementar `console/layout.py`**

`build_view` devuelve la lista de operaciones del §6.2 del spec:

- Fondo `#12161C`, texto `#F2F4F7`, acentos `#9AA4B2`, ON `#4ADE80`, OFF `#6B7280`, error `#F87171`.
- Título "SCREENSTREAM" arriba a la izquierda; indicador `● STREAMING ON` / `● STREAMING OFF` /
  `● ERROR` arriba a la derecha, coloreado según `state`.
- Panel izquierdo (x=24, y=90, 260×190): rectángulo con borde y dentro el estado y el texto
  "STREAMING ▶ ON" / "OFF".
- Panel derecho (x=310): pares etiqueta/valor — MODO, DESTINO, PUERTO, BITRATE, FPS, CLIENTE —
  y una línea destacada con la URL de VLC, calculada según el modo:
  - udp → `udp://@:{port}`
  - http → `http://{ip_consola}:{port}/stream.ts`
  - tcp → `tcp://{ip_consola}:{port}`
- Abajo: la fila de campos navegables, con el seleccionado resaltado.
- Si `show_help` es `True`, en vez del panel de estado se dibuja la ayuda (el comando `nc` y la
  URL de VLC en grande).

`build_view` **no** importa pygame: solo devuelve datos.

- [ ] **Step 5: Ejecutar los tests y ver que pasan**

Run: `pytest tests/test_layout.py tests/test_inputmap.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add console/layout.py console/inputmap.py tests/test_layout.py tests/test_inputmap.py
git commit -m "feat(ui): layout puro y mapa de entradas del mando RG40XX-H"
```

---

### Task 6: La app pygame

**Files:**
- Create: `console/ui.py`
- Rename: `console/ports-ScreenStream.sh` → `console/ScreenStream.sh` (nuevo launcher)

**Interfaces:**
- Consumes: `sscfg`, `ssproto`, `layout.build_view`, `inputmap.map_event`, y el socket
  `/var/run/screenstream.sock`.
- Produces: una app que se puede lanzar con `python3 /userdata/screenstream/ui.py` y que habla el
  protocolo del Task 4.

- [ ] **Step 1: Escribir un test de humo que falla**

Añadir a `tests/test_layout.py`:

```python
def test_layout_no_importa_pygame():
    # layout e inputmap se testean en el PC, que no tiene pygame
    import sys
    importlib.import_module("layout")
    assert "pygame" not in sys.modules
```

- [ ] **Step 2: Ejecutar el test y ver que falla**

Run: `pytest tests/test_layout.py -v`
Expected: FAIL — "AssertionError: assert 'pygame' not in sys.modules" si algo lo importa, o PASS si
la lógica pura está bien aislada. Si PASS, el test queda como **guardia** contra una importación
accidental de pygame (no es un test RED-GREEN: documenta una invariante ya cumplida).

- [ ] **Step 3: Implementar `console/ui.py`**

- `pygame.init()`, `SDL_NOMOUSE=1` (env, antes de importar pygame), `pygame.display.set_mode((640,480))`.
  El driver por defecto (`mali`) ya funciona; **no** forzar `SDL_VIDEODRIVER`.
- Fuente: `pygame.font.Font("/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf", size)`.
- Conexión al socket: `socket.socket(AF_UNIX, SOCK_STREAM)` a `/var/run/screenstream.sock`.
  Si no existe, el launcher lo arranca; si aun así falla, la UI muestra "daemon no disponible" y
  ofrece reintentar con A.
- Bucle: lee eventos (mapear con `inputmap`), pide `status` al daemon al abrir y cada 500 ms (o
  por `subscribe`), y **redibuja solo cuando el estado o la selección cambian** (gap analysis G10:
  repintar a 30 fps son 37 MB/s de memcpy a `fb0`).
- Acciones:
  - `a` → `{"cmd":"start"}` o `{"cmd":"stop"}` según el estado; muestra un mensaje breve
    "STREAMING ON"/"STREAMING OFF" durante 2 s.
  - `b` → `pygame.quit()` y `sys.exit(0)` (ES recupera el control).
  - `start` → alterna la pantalla de ayuda.
  - `select` → alterna el panel de diagnóstico (métricas extendidas).
  - `up`/`down` → mueve el campo seleccionado o cambia su valor, según el campo.
  - `left`/`right` → cambia el valor del campo seleccionado.
  - `l1`/`r1` → decrementa/incrementa el valor numérico del campo.
  - `x` → abre el editor del destino (lista de IPs conocidas + editor de 4 octetos con ↑↓).
- Campos editables: MODO (udp/http/tcp), DESTINO (IP), PUERTO, FPS, GOP. Cada cambio envía
  `{"cmd":"set","key":…,"value":…}` y la UI espera la respuesta.
- El estado de "mensaje breve" (2 s) se dibuja sobre el panel.

- [ ] **Step 4: Escribir `console/ScreenStream.sh`**

```bash
#!/bin/bash
# Lanzador de ES: asegura el daemon y arranca la UI.
[ -S /var/run/screenstream.sock ] || {
    setsid nohup python3 /userdata/screenstream/screencastd.py >/tmp/screenstream.log 2>&1 &
    sleep 2
}
exec python3 /userdata/screenstream/ui.py
```

- [ ] **Step 5: Probar la UI en la consola (a ciegas, sin el usuario delante)**

```bash
ssh root@192.168.100.212 'python3 /userdata/screenstream/ui.py &'
sleep 6
ssh root@192.168.100.212 'ffmpeg -y -hide_banner -loglevel error -f fbdev -framerate 30 -i /dev/fb0 -frames:v 1 -update 1 /tmp/ui.png'
```

Traer `/tmp/ui.png` y comprobar **a ojo** que se ve el panel de ScreenStream (no la pantalla negra
de antes). Si sale un error de pygame en el log, corregir.

- [ ] **Step 6: Commit**

```bash
git add console/ui.py console/ScreenStream.sh tests/test_layout.py
git commit -m "feat(ui): app pygame de control del streaming en la consola"
```

---

### Task 7: Instalador, gamelist y documentación

**Files:**
- Modify: `install.sh`
- Modify: `uninstall.sh`
- Modify: `README.md`, `README.en.md`, `CHANGELOG.md`
- Modify (en la consola): `/userdata/roms/ports/gamelist.xml`

**Interfaces:**
- Consumes: los ficheros de `console/` de las tasks anteriores.
- Produces: `install.sh` que instala v0.3.0 (incluida la migración de `modo`/`target`/`puerto` a
  `config.json`) y una entrada de gamelist con icono.

- [ ] **Step 1: Actualizar `install.sh`**

- Copiar `console/*.py` y `console/*.sh` a `/userdata/screenstream/` y el launcher a
  `/userdata/roms/ports/ScreenStream.sh`.
- **Migrar** la configuración: si existen `modo`/`target`/`puerto` (v0.2.0) y no existe
  `config.json`, escribir el `config.json` con esos valores y borrar los ficheros sueltos.
- Si existe `config.json`, **no** tocarlo (conserva los ajustes del usuario).
- Validar sintaxis de todos los `.py` con `python3 -m py_compile` en la consola.

- [ ] **Step 2: Probar la instalación en la consola**

Run: `SCREENSTREAM_PASS=linux ./install.sh`
Expected: "instalado" y la consola con `config.json` presente.

- [ ] **Step 3: Actualizar la entrada del gamelist**

Añadir/actualizar en `/userdata/roms/ports/gamelist.xml` la entrada `<game id="900001">` con
`<path>./ScreenStream.sh</path>`, `<name>ScreenStream</name>` y un `<desc>` que describa el flujo
nuevo (la app se abre, muestra el estado, A enciende, B sale y el stream sigue). Reutilizar el
icono `images/ScreenStream-image.png` que ya existe.

- [ ] **Step 4: Actualizar `uninstall.sh`**

Borrar también `screencastd.py`, `ui.py`, `ss*.py`, `layout.py`, `inputmap.py`, `__init__.py` y
`config.json`; y parar el daemon (matar por PID, no con `pkill -f`).

- [ ] **Step 5: Documentar**

En `README.md` y `README.en.md`: sección nueva "La interfaz de la consola" con capturas, el flujo
de botones (A/B/START/SELECT) y el tabla de los índices; actualizar la sección de latencia con los
números del Task 1; en `CHANGELOG.md`, la entrada de la v0.3.0.

- [ ] **Step 6: Commit**

```bash
git add install.sh uninstall.sh README.md README.en.md CHANGELOG.md
git commit -m "feat: instalador v0.3.0 con migracion de config y documentacion de la UI"
```

---

### Task 8: Verificación end-to-end (requiere al usuario delante de la consola)

**Files:**
- Modify: `docs/superpowers/specs/2026-11-28-gap-analysis.md` (resultados)

**Interfaces:**
- Consumes: todo lo anterior.
- Produces: la verificación de los criterios de aceptación del §13 del spec.

- [ ] **Step 1: Pedirle al usuario que se ponga delante de la consola**

Necesita pulsar botones: comprobar que **A** enciende/apaga, que **B** sale a ES, y que la
**cruceta** navega. Si A y B están invertidos → poner `swap_ab: true` en `config.json`.

- [ ] **Step 2: Comprobar los criterios de aceptación**

| # | Cómo se comprueba |
|---|---|
| 1 | La pantalla muestra el panel, no negro (captura de `fb0`) |
| 2 | A → `● STREAMING ON` + la URL de VLC visible |
| 3 | Cambiar FPS/GOP → el daemon los aplica (el `status` cambia) |
| 4 | B → vuelve ES y **el encoder sigue vivo** (comprobar con `ps`) |
| 5 | El bitrate de la UI coincide con el de `-progress` |
| 6 | El banco del Task 1 tiene su tabla y el default es la ganadora |
| 7 | `install.sh` en una consola limpia funciona |

- [ ] **Step 3: Comprobar que el stream sigue tras reiniciar ES**

```bash
ssh root@192.168.100.212 '/etc/init.d/S31emulationstation restart'
sleep 8
ssh root@192.168.100.212 'ls /proc/*/cmdline | while read f; do tr "\0" " " < $f; echo; done | grep -c "fbdev -framerate"'
```
Expected: `1`

- [ ] **Step 4: Anotar los resultados en el gap analysis y commitear**

```bash
git add docs/superpowers/specs/2026-11-28-gap-analysis.md
git commit -m "docs: resultados de la verificacion end-to-end de la v0.3.0"
```

---

## Handoff

- El PR #1 (`feature/console-ui`) va acumulando los commits de todas las tasks.
- La Task 8 necesita al usuario delante de la consola: **no empezar hasta que lo diga**.
- Las tasks 1-7 no lo necesitan (todo se puede verificar por SSH y con capturas de `fb0`).
