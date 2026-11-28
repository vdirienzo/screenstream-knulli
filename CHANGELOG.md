# Changelog

## 0.2.0 — 2026-11-28

Primera versión pública.

### Añadido

- `console/stream.sh`: daemon de streaming con tres modos de salida
  - **udp**: MPEG-TS por unicast a una IP concreta (menor latencia, ~0,57 s medidos)
  - **http**: MPEG-TS por HTTP con `-listen 1` (el cliente inicia; funciona entre redes)
  - **tcp**: H.264 crudo por TCP
- `console/discover.py`: auto-descubrimiento del cliente por UDP/8007. El cliente se anuncia y la
  consola conmuta el destino y reinicia el encoder.
- `console/ports-ScreenStream.sh`: entrada del menú *Ports* de EmulationStation que alterna
  encender/apagar, restaura la política de suspensión y escribe la URL en
  `/userdata/screenstream/url.txt`.
- `install.sh` / `uninstall.sh`: instalación por SSH con comprobaciones previas.
- `tools/announce.sh`: el cliente se anuncia a la consola.
- `tools/measure-latency.sh`: medición de latencia con marcador de color, a prueba de artefactos.
- Descripción e icono de la entrada en el `gamelist.xml` de Ports.

### Notas de implementación

- `-tune zerolatency` y `-bf 0` para que el encoder no acumule frames; `-g 12` para recuperar
  rápido de un paquete perdido.
- `-flush_packets 1 -muxdelay 0 -muxpreload 0` para quitar el buffer del mux MPEG-TS.
- El destino UDP se relee en cada iteración del bucle: un cambio de destino no necesita
  reiniciar el daemon.
- Los scripts matan procesos por PID leyendo `/proc/*/cmdline` en lugar de usar `pkill -f`, que
  se mata a sí mismo cuando el patrón aparece en su propia línea de comandos.

### Limitaciones conocidas

- Solo imagen, sin audio.
- Un solo cliente a la vez (`-listen 1`).
- El modo UDP requiere conocer la IP del cliente (o usar el auto-descubrimiento).
- ffmpeg no puede emitir por *broadcast* y el *multicast* no suele pasar el IGMP snooping del
  router, así que el destino es siempre unicast.

### Latencia medida

| Modo | Latencia |
|---|---|
| UDP | 0,57 s |
| HTTP | ~1,1 s |
| TCP | 3,81 s |
