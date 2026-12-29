# Launchpad Mini MK2 Sampler

App de escritorio standalone para configurar el Novation Launchpad Mini MK2 como sampler de audio.

![Novation Launchpad Mini MK2](https://http2.mlstatic.com/D_NQ_NP_2X_674503-MLU72636681781_112023-F.webp)

## Funcionalidades

- Grid 8x8 con mapeo MIDI correcto al hardware (layout Session, notas 11-88)
- Paleta de 128 colores oficial Novation con selector curado de 37 colores distinguibles
- 8 bancos configurables con cambio desde botones de escena del LP
- Modo asignación para configurar audio y color por pad
- Indicador de nota MIDI y posición (fila/columna) en barra de estado
- Modos de reproducción: oneshot, loop, toggle
- Inicialización/reset automático del Launchpad al conectar/desconectar
- Exportación como .app (macOS) y .exe (Windows) via PyInstaller
- Actualización desde la app: **Ayuda → Comprobar actualizaciones…** busca el último release en GitHub, descarga el zip del sistema operativo, verifica su SHA-256, reemplaza la app instalada y la vuelve a abrir

## Instalación

```bash
pip install -e ".[dev]"
```

## Uso

```bash
python main.py
```

## Tests

```bash
pytest            # en Linux sin pantalla: QT_QPA_PLATFORM=offscreen pytest
```

## Build

El workflow de GitHub Actions genera builds para macOS y Windows automáticamente al pushear un tag `v*`:

```bash
git tag v1.1.0
git push origin v1.1.0
```

## Changelog

### v1.3.0

- Nuevo: **Ayuda → Comprobar actualizaciones…** — consulta el último release, descarga el zip de la plataforma (verificando SHA-256), reemplaza la instalación y reinicia la app. Si se ejecuta desde el código fuente o la carpeta no tiene permiso de escritura, ofrece la descarga manual
- Fix: "Acerca de" mostraba la versión 1.1.0; ahora la versión sale de una única fuente (`config/version.py`)

### v1.2.0

- Fix: los eventos MIDI y el fin de audio llegaban desde hilos secundarios y tocaban la UI directamente (posibles cuelgues/crashes, sobre todo en Modo Asignación) — ahora pasan por señales Qt
- Fix: polifonía real — disparar un pad ya no corta el audio de los demás (un stream por voz en lugar de `sd.play` global)
- Fix: condición de carrera al re-disparar un pad que dejaba su estado inconsistente y apagaba el parpadeo del LED
- Fix: el modo Bucle no se podía detener — ahora presionar el pad de nuevo lo frena
- Fix: se ignoraba la salida de audio elegida en Ajustes
- Fix: se ignoraban los puertos MIDI elegidos en Ajustes; cambiarlos ahora reconecta
- Fix: "Acerca de" mostraba el primer puerto MIDI del sistema en lugar del conectado
- Fix: mensajes MIDI de menos de 3 bytes (clock, program change) lanzaban excepción
- Fix: Abrir/Nuevo proyecto no actualizaba las pestañas de bancos, los ajustes ni el volumen
- Fix: proyectos con `active_bank_index` inválido rompían la app; lectura/escritura en UTF-8 (rutas con ñ/acentos entre Windows y macOS) y guardado atómico
- Nuevo: aviso de cambios sin guardar (al cerrar, abrir o crear proyecto) y `*` en el título
- Nuevo: caché de audio decodificado (menor latencia al disparar)
- Nuevo: en Modo Asignación se puede guardar un pad solo con color
- Nuevo: workflow de tests en CI; el build de release corre los tests antes de compilar

### v1.1.0

- Fix: mapeo MIDI corregido — inicialización SysEx layout Session al conectar
- Fix: filtro de notas válidas (descartaba/aceptaba notas incorrectas)
- Fix: paleta de colores reemplazada por la oficial de 128 colores Novation
- Nuevo: selector UI curado con 37 colores distinguibles
- Nuevo: indicador de nota MIDI y posición en barra de estado
- Nuevo: reset de LEDs al desconectar la app
- Nuevo: flush de buffer MIDI al conectar

### v1.0.0

- Release inicial con grid, bancos, audio engine y build CI

## Desarrollado por

Martin Fernandez Funes
