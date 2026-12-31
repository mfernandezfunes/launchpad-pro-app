# Launchpad Mini Sampler

App de escritorio standalone para usar un Novation Launchpad (Mini, S, original o MK2 RGB) como sampler de audio.

![Novation Launchpad Mini MK2](https://http2.mlstatic.com/D_NQ_NP_2X_674503-MLU72636681781_112023-F.webp)

## Funcionalidades

- Detecta el modelo de Launchpad por el nombre del puerto MIDI y usa su protocolo (ver [Modelos compatibles](#modelos-compatibles))
- Grid 8x8 con el mapeo MIDI de cada modelo
- Selector de colores según el modelo: 37 colores de la paleta RGB, o los 12 que puede encender el Launchpad Mini (rojo, verde, ámbar, amarillo y naranja)
- Hasta 8 bancos, que se eligen con los botones redondos 1-8 de arriba; se pueden renombrar (doble clic en la pestaña) y eliminar (clic derecho)
- Animación de bienvenida al conectar el Launchpad: tres anillos de colores que salen del centro (se corta tocando un pad)
- Modo asignación para configurar audio y color por pad
- Indicador de nota MIDI y posición (fila/columna) en barra de estado
- Modos de reproducción: oneshot, loop, toggle
- Inicialización/reset automático del Launchpad al conectar/desconectar
- Exportación como .app (macOS) y .exe (Windows) via PyInstaller
- Actualización desde la app: **Ayuda → Comprobar actualizaciones…** busca el último release en GitHub, descarga el zip del sistema operativo, verifica su SHA-256, reemplaza la app instalada y la vuelve a abrir

## Modelos compatibles

| Modelo | Protocolo | Colores |
|---|---|---|
| Launchpad Mini (MK1 / MK2), Launchpad S, Launchpad original | notas 0-119 (16 × fila + columna) | 12: rojo y verde en 4 niveles |
| Launchpad MK2 (RGB) | notas 11-88, SysEx | 128 (selector de 37) |

Los botones redondos 1-8 de arriba eligen el banco. Los botones A-H de la derecha no se usan por ahora.

Un mismo proyecto funciona en cualquier modelo: cada pad se guarda por su posición y el color se adapta al LED más parecido del modelo conectado.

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

Para publicar una versión, actualizá `__version__` en `config/version.py` en el PR (es la única fuente: la usan la app, `pyproject.toml` y los metadatos del `.exe`/`.app`) y mergealo a `main`. **El release se crea solo**: el workflow ve que esa versión todavía no tiene tag, compila macOS y Windows, verifica que la versión dentro del `.exe` y del `.app` sea la correcta, y publica el release creando el tag `vX.Y.Z`. Si el PR no cambia la versión, no se publica nada.

En cada PR también se compila y verifica, sin publicar.

Crear el tag a mano sigue funcionando (por ejemplo, para relanzar un release). Si el tag no coincide con `config/version.py`, el build falla a propósito: si no, la app instalada se creería más vieja y ofrecería actualizar para siempre.

Si un sistema no compila (por ejemplo, GitHub no consigue un runner de macOS), el release se publica igual con el zip del otro. Para agregar el que falta: Actions → el run del release → **Re-run failed jobs**.

## Changelog

### v1.6.2

- Fix (Windows): la actualización automática a veces no reemplazaba la app (por ejemplo en el escritorio) y volvía a abrir la versión vieja sin avisar. Ahora espera hasta 3 minutos si el archivo está bloqueado (un antivirus como AVG lo analiza), copia la versión nueva al lado de la instalación antes de cambiarla, no se traba con un respaldo viejo y deja un registro. Al volver a abrirse, la app confirma la actualización o explica por qué no se pudo y dónde quedó la versión descargada para reemplazarla a mano
- Fix: si se desenchufaba el Launchpad y se volvía a enchufar, la app no lo detectaba. Ahora revisa cada 2 segundos: muestra "Launchpad desconectado" y se reconecta sola al enchufarlo (con la animación), aunque Windows le cambie el número al puerto ("Launchpad Mini 0" → "Launchpad Mini 1"). Las listas de Ajustes se actualizan solas

### v1.6.1

- Ajustes más prolijos: las etiquetas van arriba de cada lista, agrupadas en "Launchpad (MIDI)" y "Audio", y las listas usan todo el ancho del panel. Los nombres largos de Windows (p. ej. "Asignador de sonido Microsoft - Output") ya no se cortan en "Asignador d"; la lista desplegable es tan ancha como el nombre más largo y el nombre completo aparece al pasar el mouse
- Fix: en modo asignación, tocar varias veces un pad del Launchpad abría una ventana por cada toque y se acumulaban. Ahora hay una sola; si ya está abierta, se trae al frente
- Fix: si con la ventana del pad abierta se cambiaba de banco con los botones 1-8, al guardar el pad quedaba en el banco nuevo. Ahora se guarda en el banco donde se abrió

### v1.6.0

- Nuevo: animación de bienvenida al conectar el Launchpad. Tres ondas salen del centro del grid y cambian de rojo a naranja, amarillo y verde al abrirse; después aparecen los pads del banco. Dura unos 2,6 s y se corta tocando un pad o cambiando de banco
- Usa solo colores que el Launchpad Mini puede encender, y manda únicamente los pads que cambian, sin pasar los ~400 mensajes por segundo que procesa el Mini
- CI: actions actualizadas a versiones con Node 24 (GitHub dejó de dar soporte a Node 20)

### v1.5.0

- Nuevo: soporte del **Launchpad Mini** (MK1 / MK2), Launchpad S y Launchpad original. La app detecta el modelo por el nombre del puerto MIDI y usa su mapa de notas, sus colores y su modo de parpadeo. Antes solo hablaba el protocolo del Launchpad RGB: en un Mini los pads no coincidían y los colores no se veían bien
- El selector de colores y el grid en pantalla muestran los colores que el modelo conectado puede encender
- Los proyectos existentes se abren igual: cada color se muestra con el LED más parecido
- El panel y el diálogo del pad muestran su posición (fila, columna); la barra de estado, la nota del modelo conectado
- Los botones A-H de la derecha se ignoran (en el Mini podían disparar sonidos por error)
- Los bancos se llaman "Banco 1", "Banco 2"… como el botón del Launchpad que los elige (antes A, B, C…). Los proyectos viejos se renombran solos al abrirlos; los nombres puestos a mano no cambian

### v1.4.2

- Fix (macOS): el actualizador funciona aunque la app se haya abierto desde Descargas sin moverla. macOS la ejecutaba desde una copia temporal de solo lectura (App Translocation) y decía "No hay permiso de escritura"; ahora reemplaza la app original
- El diálogo de actualizaciones es más grande y redimensionable: se leen los cambios completos y las rutas largas no se cortan
- Build: el release se crea solo al mergear a `main` un cambio de versión (ya no hace falta crear el tag a mano)
- Build: si macOS o Windows no compila, el release se publica igual con el zip disponible (antes, sin runner de macOS no se publicaba tampoco Windows)

### v1.4.1

- Fix: el actualizador elige el release de versión más alta en lugar del marcado como "latest" por GitHub (relanzar el build de una versión vieja podía hacer creer que no había actualizaciones)
- Build: el release marca como "latest" solo la versión más alta

### v1.4.0

- Nuevo: renombrar bancos — doble clic en la pestaña o clic derecho → "Renombrar…" (máx. 20 caracteres; se guarda en el proyecto)
- Nuevo: eliminar bancos — clic derecho → "Eliminar banco…"; pide confirmación si tiene pads configurados y siempre queda al menos uno. Los bancos siguientes se corren y los botones de escena del LP siguen el nuevo orden
- Fix: al agregar un banco se usa la primera letra libre (antes podía repetir un nombre)
- Fix: los botones de escena sin banco se apagan en el Launchpad

### v1.3.0

- Nuevo: **Ayuda → Comprobar actualizaciones…** — consulta el último release, descarga el zip de la plataforma (verificando SHA-256), reemplaza la instalación y reinicia la app. Si se ejecuta desde el código fuente o la carpeta no tiene permiso de escritura, ofrece la descarga manual
- Fix: "Acerca de" mostraba la versión 1.1.0; ahora la versión sale de una única fuente (`config/version.py`)
- Nuevo: la versión aparece en Propiedades → Detalles del `.exe` (Windows) y en "Obtener información" del `.app` (macOS)
- Build: el release falla si el tag no coincide con `config/version.py`; en cada PR se compila y verifica la versión de los ejecutables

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
