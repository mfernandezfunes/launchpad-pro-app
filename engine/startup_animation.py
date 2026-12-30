"""Animación de bienvenida al conectar el Launchpad: tres ondas que salen
del centro del grid. Cada onda nace roja y se enfría (naranja, amarillo,
verde) a medida que se abre.

Solo genera los cuadros; quién los envía y con qué ritmo lo decide la UI.
"""
from __future__ import annotations

from engine.launchpad_models import pad_to_note

# Colores de la paleta RGB que el Launchpad Mini también puede encender:
# rojo intenso, naranja, amarillo, verde intenso
TRAIL = [72, 9, 13, 21]
WAVE_STARTS = (0, 3, 6)   # paso en que sale cada onda del centro
# 170 ms: un paso cambia hasta los 64 pads → ~376 mensajes/s, debajo del
# límite de ~400/s del Launchpad Mini (más rápido pierde mensajes)
FRAME_MS = 170
END_PAUSE_MS = 400        # en negro antes de mostrar los pads del banco


def ring(row: int, col: int) -> int:
    """Anillo del pad: 0 = los 4 del centro … 3 = el borde."""
    return int(max(abs(row - 3.5), abs(col - 3.5)))


def frames() -> list[dict[int, int]]:
    """Cuadros completos: pad_id → color (0 = apagado). El último es negro."""
    last = max(WAVE_STARTS) + 3 + len(TRAIL)
    result = []
    for t in range(last + 1):
        frame = {}
        for row in range(8):
            for col in range(8):
                color = 0
                r = ring(row, col)
                for start in WAVE_STARTS:
                    age = t - start - r
                    if 0 <= age < len(TRAIL):
                        color = TRAIL[age]
                        break
                frame[pad_to_note(row, col)] = color
        result.append(frame)
    return result


def frame_updates(all_frames: list[dict[int, int]]) -> list[dict[int, int]]:
    """Lo que hay que enviar en cada paso: el primer cuadro entero (para
    apagar lo que hubiera) y después solo los pads que cambian. El Launchpad
    Mini procesa unos 400 mensajes por segundo: mandar los 64 pads en cada
    paso la haría lenta."""
    updates, previous = [], None
    for frame in all_frames:
        if previous is None:
            updates.append(dict(frame))
        else:
            updates.append({p: c for p, c in frame.items() if previous[p] != c})
        previous = frame
    return updates
