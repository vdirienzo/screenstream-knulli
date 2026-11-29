# ScreenStream para KNULLI

Envía la pantalla de tu consola KNULLI a una TV, un monitor o un PC **por WiFi**, en tiempo real.

![El panel de ScreenStream en la consola](docs/console-ui.png)

En la consola solo hay un puerto HDMI, así que el cable es una opción — pero si la consola está
en una repisa y la TV en el sofá, esto te salva. La latencia baja de **~0,9 s** en UDP.

---

## La interfaz

`START → Ports → ScreenStream` abre un panel a pantalla completa en la propia consola. Se maneja
como cualquier menú de consola: **nada cambia hasta que confirmas con A**, y **B** siempre vuelve
atrás sin tocar nada.

**Inicio:** el estado (transmitiendo / detenido / error), a dónde se envía, el bitrate y los fps
reales, y **la URL exacta que hay que abrir en VLC**. Debajo: *Iniciar/Detener transmisión* (A la
enciende o la apaga, como siempre), *Configuración*, *Cómo verlo* y *Salir*.

**Configuración** (START desde el inicio o desde cualquier menú):

| Opción | Qué es |
|---|---|
| **Conexión** | *Enviar a un dispositivo (UDP)*, el de menor retraso; *Abrir desde la TV (HTTP)*, funciona con cualquier reproductor; o TCP |
| **Destino** | la TV o PC que recibe la imagen: los equipos que se anunciaron en la red, o la IP escrita a mano |
| **Calidad** | *Fluida* (30 fps), *Equilibrada* (24 fps, deja más CPU al juego) o *Liviana* (20 fps, para un Wi-Fi lento) |
| **Idioma** | automático (el de KNULLI) o English, Español (Latinoamérica), Português (Brasil), Français |
| **Avanzado** | puerto (cifra a cifra), fps, cuadros clave (GOP) y *Restablecer valores recomendados* |

| Botón | |
|---|---|
| **A** | elegir / confirmar |
| **B** | volver (en el inicio: salir a EmulationStation; **el stream sigue emitiendo**) |
| **START** | abrir / cerrar la configuración |
| **SELECT** | cómo verlo en la TV |
| **Y** | diagnóstico (frames, dup/drop, reinicios, uptime, último botón) |
| **↑ ↓** | moverse por la lista / cambiar la cifra en los editores |
| **← →** | elegir la cifra en los editores de IP y puerto |
| **L1 / R1** | ±10 en los editores |

### Idiomas

El panel está en **inglés** (por defecto), **español latinoamericano**, **portugués de Brasil** y
**francés**. Sigue el idioma de KNULLI (`system.language` en `/userdata/system/knulli.conf`) y se
puede forzar desde *Configuración → Idioma*. Las traducciones son catálogos **gettext**
(`console/locale/*.po`), editables con Poedit o Weblate; `tools/i18n-update.sh` regenera la
plantilla tras cambiar textos y `python3 tools/preview.py <dir>` dibuja las pantallas de cada idioma
en PNG sin necesidad de la consola.

---

## Qué es lo que hay debajo

- **`screencastd.py`** — el daemon. Es dueño del encoder (lo arranca, lo vigila, lo relanza con
  backoff si muere) y expone un **socket Unix de control** con protocolo JSON. Sobrevive a que la
  interfaz se cierre: puedes salir a EmulationStation, jugar, y la TV sigue mostrando la consola.
- **`ui.py`** — la app pygame. Es un cliente del socket: pide el estado, manda los cambios y
  dibuja. Redibuja solo cuando algo cambia (escribir 1,2 MB por frame en `fb0` son 37 MB/s y el
  encoder ya ocupa un núcleo).
- **`layout.py` / `inputmap.py`** — lógica pura, sin pygame, para poder testearla en un PC normal.

**El daemon no está en el camino de los datos.** ffmpeg escribe directo al transporte: si el
daemon reenviara el MPEG-TS, el pipe de 64 KB añadiría ~170 ms de búfer y habría que reensamblar
paquetes TS (riesgo de corrupción). Las métricas salen del `-progress` del propio ffmpeg.

---

## Qué hace

- Captura el framebuffer de la consola (`/dev/fb0`) y lo codifica a **H.264** con x264.
- Lo envía por la red de tres formas: **UDP** (unicast), **HTTP** o **TCP**.
- **START → Ports → ScreenStream** abre el panel de control: se enciende y se apaga desde ahí, y
  se cambian modo, destino, puerto, FPS y GOP.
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
git clone https://github.com/vdirienzo/screenstream-knulli.git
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

**START → Ports → ScreenStream** abre el panel de control. Ahí:

- **A** enciende o apaga el stream.
- **B** vuelve a EmulationStation. **El stream sigue emitiendo** (el daemon vive aparte).
- El panel te dice el estado real, el bitrate, los fps y **la URL que hay que abrir en la TV**.

Los detalles de la interfaz están en [La interfaz](#la-interfaz).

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
| **UDP** | **0,85 s** | unicast, WiFi 5 GHz (dos rondas: 0,865 y 0,841) |
| HTTP | ~1,1 s | con los flags de VLC |
| TCP | 3,81 s | el búfer del socket guarda segundos de vídeo si la pantalla está quieta |

El banco también midió que **quitar el filtro `realtime`** del encoder ahorra ~130 ms de forma
reproducible (0,865 s sin él frente a 0,969 s con él) y sube el fps real de 29,9 a 30,3. Y que el
**GOP apenas afecta a la latencia** (0,982 / 0,969 / 0,971 s para 4 / 6 / 12): afecta a la
*recuperación* tras perder un paquete (200 ms en vez de 400) y al bitrate (3568 / 2421 / 1820 kbps).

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
```
console/screencastd.py       daemon: ffmpeg, socket de control, metricas, descubrimiento
console/ui.py                app pygame: lee el mando, habla con el socket, dibuja
console/layout.py            layout puro (estado -> operaciones de dibujo)
console/inputmap.py          mapa de entradas del mando (evento pygame -> accion)
console/ScreenStream.sh      launcher de ES: asegura el daemon y abre la UI
console/sscfg.py             config.json: carga, validacion, guardado atomico
console/ssmetrics.py         metricas del encoder (fichero -progress de ffmpeg)
console/ssclients.py         cliente conectado (parseo de /proc/net/tcp)
console/ssproto.py           protocolo JSON del socket de control
install.sh / uninstall.sh    instalacion por SSH
tools/announce.sh            el cliente se anuncia a la consola
tools/latency-bench.sh       banco de pruebas de latencia
tools/red-detector.py        detector del frame rojo (video crudo)
tests/                       tests (pytest, en un PC normal)
```
```

Detalles que costaron tiempo:

- **`/dev/tty0` no se ve en el LCD** de estos dispositivos (no hay `fbcon` en el dmesg), así que
  el feedback del launcher va a un fichero, no a la pantalla.
- **`pkill -f "ffmpeg..."` se mata a sí mismo** si el patrón aparece en su propia línea de
  comandos. En los scripts se mata por PID leyendo `/proc/*/cmdline`.
- **Sin `-x264opts repeat-headers`**, un cliente que entra con el stream ya iniciado se queda sin
  los parameter sets (SPS/PPS) y **no decodifica nunca** (`non-existing PPS 0 referenced`). Una TV
  que conectase tarde se quedaba en negro.
- **El filtro `select` de ffmpeg no sirve** para detectar frames: su parser se come un nivel de
  escape y las comas de la expresión la parten en trozos. Por eso el detector lee video crudo.
- **El rojo del framebuffer no es `(255,0,0)`** sino `(253,0,0)`: la conversión entrega 253 y una
  comparación exacta nunca detectaría el marcador.
- **Los 5 s que se ven al abrir un stream con ffmpeg no son latencia**, son su sondeo
  (`analyzeduration`). Con `-analyzeduration 100000` el primer frame llega en 0,6 s.
- El ancho de un texto se mide con la fuente real (0,723 em por carácter): estimarlo a ojo
  sacaba el texto de la pantalla.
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
