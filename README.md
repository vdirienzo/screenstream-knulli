# ScreenStream para KNULLI

Envía la pantalla de tu consola KNULLI a una TV, un monitor o un PC **por WiFi**, en tiempo real.

![VLC recebendo o stream da consola](docs/vlc-snapshot.png)

En la consola solo hay un puerto HDMI, así que el cable es una opción — pero si la consola está
en una repisa y la TV en el sofá, esto te salva. La latencia baja de **0,5 s** en UDP.

---

## Qué hace

- Captura el framebuffer de la consola (`/dev/fb0`) y lo codifica a **H.264** con x264.
- Lo envía por la red de tres formas: **UDP** (unicast), **HTTP** o **TCP**.
- Aparece en EmulationStation como **START → Ports → ScreenStream**: lo lanzas para encenderlo
  y lo vuelves a lanzar para apagarlo.
- La consola te muestra la **URL exacta** que tienes que abrir (también en
  `smb://<IP>/share/screenstream/url.txt`).

Es **solo imagen**: el audio sigue sonando en la consola. No hay mando a distancia ni
interacción con lo que ves en la TV.

---

## Requisitos

- Consola con **KNULLI** y SoC **Allwinner H700** (RG35XX H, RG35XX SP, RG35XX Plus, RG40XX H,
  RG40XX V). El script es genérico: solo necesita `ffmpeg` y `/dev/fb0`.
- La TV (o el PC) en la **misma red WiFi** que la consola.
- `ffmpeg` con libx264 (viene en KNULLI).

---

## Instalación

```bash
git clone https://github.com/<tu-usuario>/screenstream-knulli.git
cd screenstream-knulli
./install.sh
```

Por defecto conecta con `root@192.168.100.212`. Para otra consola:

```bash
SCREENSTREAM_HOST=192.168.1.50 SCREENSTREAM_PASS=linux ./install.sh
```

| Variable | Por defecto | Para qué |
|---|---|---|
| `SCREENSTREAM_HOST` | `192.168.100.212` | IP de la consola |
| `SCREENSTREAM_USER` | `root` | usuario SSH |
| `SCREENSTREAM_PASS` | (vacío) | contraseña; si no, se usa clave SSH |
| `SCREENSTREAM_MODE` | `udp` | `udp`, `http` o `tcp` |
| `SCREENSTREAM_PORT` | `8008` | puerto del stream |

Para desinstalar: `./uninstall.sh`.

---

## Uso

### 1. En la consola

**START → Ports → ScreenStream**. La pantalla muestra:

```
===== SCREENSTREAM =====

  STREAM ACTIVO (udp)

  En la TV:
  vlc --network-caching=100 --clock-synchro=0 --avcodec-threads=1 \
      --drop-late-frames --skip-frames udp://@:8008
```

Vuelve a lanzarlo para apagarlo.

### 2. En la TV

| Reproductor | Qué abrir |
|---|---|
| **VLC** | `udp://@:8008` (UDP) o `http://192.168.100.212:8008/stream.ts` (HTTP) |
| **Kodi** | Fuentes → Red → Añadir URL → `http://192.168.100.212:8008/stream.ts` |
| **Android TV / Fire TV** | VLC o MX Player → abrir URL |

Los flags de VLC **importan**: sin ellos, el reproductor mete un segundo de búfer y parece lento.

```bash
--network-caching=100      # búfer de red (VLC por defecto: 1000 ms)
--clock-synchro=0          # la sincronización de reloj da tirones en streams en vivo
--avcodec-threads=1        # el frame threading retiene 2 x n_threads frames de retraso
--drop-late-frames --skip-frames
```

### 3. El modo UDP necesita una IP concreta

La consola solo puede enviar UDP **a una IP**: ffmpeg no puede hacer *broadcast* (no activa
`SO_BROADCAST`) y el *multicast* no suele pasar el IGMP snooping del router.

Por eso hay auto-descubrimiento: desde cualquier PC de la misma red, anúnciate y la consola te
manda el stream sola.

```bash
./tools/announce.sh                  # o:  echo x | nc -u -w1 192.168.100.212 8007
```

Averigua la IP de tu TV en el router y anúnciate desde un PC de la misma red.

**Alternativa**: usa el modo **HTTP** (`echo http > /userdata/screenstream/modo`), que funciona
desde cualquier IP sin discover, a cambio de ~0,5 s más de latencia.

---

## Latencia medida

Medido con un marcador de color en el framebuffer (a prueba de artefactos: no depende de los
timestamps del contenedor ni del búfer del demuxer):

| Modo | Latencia | Notas |
|---|---|---|
| **UDP** | **0,57 s** | unicast, WiFi 5 GHz |
| HTTP | ~1,1 s | con los flags de VLC |
| TCP | 3,81 s | el búfer del socket guarda segundos de vídeo si la pantalla está quieta |

Para reproducir la medición:

```bash
./tools/measure-latency.sh udp 192.168.100.212 8008
```

Red de referencia: 2,4 GHz de CPU, salida por UDP a 2,1 Mbit/s.

---

## Problemas frecuentes

**No llega nada a la TV.**
- La TV debe estar en la **misma red** que la consola. En redes de invitados el router aísla
  en un solo sentido y la consola no puede empujar nada.
- Si el cliente es un PC con `ufw` activo (`ufw status verbose` → `deny (incoming)`), hay que
  abrir el puerto: `sudo ufw allow 8008/udp`.
- En UDP, la IP de destino debe ser la del cliente: usa `./tools/announce.sh`.

**Va lento.**
- Comprueba los flags de VLC (sobre todo `--network-caching`).
- Si usas TCP, cambia a UDP: el búfer del socket es el problema.
- El throughput real del WiFi no es el límite: con el vídeo corriendo se miden **82 Mbit/s**
  entre consola y PC, y el stream usa 2-7 Mbit/s.

**La pantalla de la consola se queda en negro al mirarla desde la TV.**
- Es normal que el framebuffer se vea distinto; el emulador sigue en la consola.

**Solo se puede ver en un dispositivo a la vez.**
- Es el diseño: `-listen 1` acepta una sola conexión. Reinicia el stream para cambiarla.

**La consola se suspende y se corta el stream.**
- El launcher pone `batterysaver.extendedmode=none` mientras emite y lo restaura al parar.

**No aparece la entrada en el menú de Ports.**
- Reinicia EmulationStation (se relee el `gamelist.xml`).

---

## Cómo está hecho

```
console/stream.sh            daemon: fb0 -> x264 -> MPEG-TS -> udp | http | tcp
console/discover.py          auto-descubrimiento del cliente (udp/8007)
console/ports-ScreenStream.sh  entrada del menú Ports de EmulationStation
install.sh / uninstall.sh    instalación por SSH
tools/announce.sh            el cliente se anuncia a la consola
tools/measure-latency.sh     medición de latencia con marcador
```

Detalles que costaron tiempo:

- **`/dev/tty0` no se ve en el LCD** de estos dispositivos (no hay `fbcon` en el dmesg), así que
  el feedback del launcher va a un fichero, no a la pantalla.
- **`pkill -f "ffmpeg..."` se mata a sí mismo** si el patrón aparece en su propia línea de
  comandos. En los scripts se mata por PID leyendo `/proc/*/cmdline`.
- El demuxer MPEG-TS de ffmpeg tiene `analyzeduration=5s` por defecto: al medir con ffmpeg como
  receptor aparecen 5 s falsos de latencia.
- El PCR del MPEG-TS son 33 bits: los timestamps epoch desbordan y dan measurements absurdos.
- La red de las consolas KNULLI puede ser **WPA2+WPA3**: si no conecta, baja a WPA1+WPA2 o activa
  el servicio experimental `WIRELESS_HYBRID_FIX` en *System Settings → Services*.

---

## Créditos

- **KNULLI** — [knulli.org](https://knulli.org) · [knulli-cfw/knulli-linux](https://github.com/knulli-cfw/knulli-linux)
- **Anbernic-H700-ScreenStream** de [DigiAlchemydsp](https://github.com/DigiAlchemydsp/Anbernic-H700-ScreenStream) (MIT) —
  inspiró el diseño original del pipeline `fb0 → H.264 → TCP`.
- **Batocera** — base de KNULLI.

Licencia MIT. Ver [LICENSE](LICENSE).
