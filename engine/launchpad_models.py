"""Protocolos MIDI de cada modelo de Launchpad.

La app identifica cada pad por un pad_id fijo: la nota del Launchpad RGB
(MK2), 11-88, que es lo que se guarda en los proyectos. Cada modelo traduce
ese pad_id a sus propias notas y colores al hablar con el controlador, así
un mismo proyecto funciona en cualquier Launchpad.
"""
from __future__ import annotations

import re
from typing import Optional

from engine.colors import (
    LP_COLORS, MINI_FLAG_FLASH, MINI_FLAG_NORMAL, MINI_LEDS,
    mini_palette_indices, mini_velocity, nearest_mini_led,
)

# Botones redondos de arriba (1-8): CC 104-111 en todos los modelos.
# En la app eligen el banco.
SCENE_CCS = list(range(104, 112))


def pad_to_note(row: int, col: int) -> int:
    """pad_id de la posición visual del grid (row 0 = arriba)."""
    return (8 - row) * 10 + (col + 1)


def note_to_pad(pad_id: int) -> tuple[int, int]:
    """Posición visual (row 0 = arriba) de un pad_id."""
    return 8 - pad_id // 10, (pad_id % 10) - 1


def pad_label(pad_id: int) -> str:
    """Nombre del pad para mostrar: "fila 1, columna 1" = arriba a la izquierda."""
    row, col = note_to_pad(pad_id)
    return f"fila {row + 1}, columna {col + 1}"


def is_pad_id(value: int) -> bool:
    return 11 <= value <= 88 and 1 <= value % 10 <= 8


class LaunchpadModel:
    """Launchpad RGB (MK2): notas 11-88, paleta de 128 colores, SysEx."""

    name = "Launchpad RGB (MK2)"
    _SYSEX = [0xF0, 0x00, 0x20, 0x29, 0x02, 0x18]

    # ── Mensajes que se envían ──────────────────────────────────────

    def init_messages(self) -> list[list[int]]:
        return [self._SYSEX + [0x22, 0x00, 0xF7]]  # layout Session

    def reset_messages(self) -> list[list[int]]:
        return [self._SYSEX + [0x0E, 0x00, 0xF7]]  # apaga todos los LEDs

    def pad_message(self, pad_id: int, color: int) -> list[int]:
        return [0x90, pad_id, color]

    def blink_message(self, pad_id: int, color: int) -> list[int]:
        return [0x91, pad_id, color]  # canal 2 = titila

    def bank_button_message(self, index: int, state: str) -> list[int]:
        """state: "off" | "used" (con pads) | "active" (titila)."""
        if state == "active":
            return [0xB1, SCENE_CCS[index], 3]
        return [0xB0, SCENE_CCS[index], 1 if state == "used" else 0]

    # ── Mensajes que se reciben ─────────────────────────────────────

    def pad_from_note(self, note: int) -> Optional[int]:
        """pad_id de una nota recibida, o None si no es del grid 8x8
        (p. ej. los botones de la derecha)."""
        return note if is_pad_id(note) else None

    def device_note(self, pad_id: int) -> int:
        """Nota que usa el controlador para el pad (para mostrar)."""
        return pad_id

    # ── Colores ─────────────────────────────────────────────────────

    def palette(self) -> Optional[list[int]]:
        """Colores del selector; None = la selección completa por defecto."""
        return None

    def display_colors(self) -> dict[int, str]:
        """Índice de color → color en pantalla."""
        return LP_COLORS


class LaunchpadMini(LaunchpadModel):
    """Launchpad Mini / S / original: notas 16*fila+columna, LEDs rojo y
    verde con 4 niveles. Los botones A-H de la derecha (columna 8) no se usan.
    """

    name = "Launchpad Mini"

    def init_messages(self) -> list[list[int]]:
        return [
            [0xB0, 0x00, 0x00],  # reset: apaga todo, layout X-Y
            [0xB0, 0x00, 0x28],  # parpadeo automático de los LEDs "flash"
        ]

    def reset_messages(self) -> list[list[int]]:
        return [[0xB0, 0x00, 0x00]]

    def _note(self, pad_id: int) -> int:
        row, col = note_to_pad(pad_id)
        return 16 * row + col

    def pad_message(self, pad_id: int, color: int) -> list[int]:
        return [0x90, self._note(pad_id), mini_velocity(color)]

    def blink_message(self, pad_id: int, color: int) -> list[int]:
        return [0x90, self._note(pad_id), mini_velocity(color, MINI_FLAG_FLASH)]

    def bank_button_message(self, index: int, state: str) -> list[int]:
        if state == "active":
            velocity = 0x30 | MINI_FLAG_FLASH   # verde intenso, titila
        elif state == "used":
            velocity = 0x10 | MINI_FLAG_NORMAL  # verde bajo
        else:
            velocity = MINI_FLAG_NORMAL         # apagado
        return [0xB0, SCENE_CCS[index], velocity]

    def pad_from_note(self, note: int) -> Optional[int]:
        row, col = divmod(note, 16)
        if row > 7 or col > 7:  # col 8 = botones A-H
            return None
        return pad_to_note(row, col)

    def device_note(self, pad_id: int) -> int:
        return self._note(pad_id)

    def palette(self) -> Optional[list[int]]:
        return mini_palette_indices()

    def display_colors(self) -> dict[int, str]:
        hex_by_led = {(r, g): h for _, r, g, h in MINI_LEDS}
        return {i: hex_by_led[nearest_mini_led(i)] for i in LP_COLORS}


RGB = LaunchpadModel()
MINI = LaunchpadMini()


def detect_model(port_name: str) -> LaunchpadModel:
    """Modelo según el nombre del puerto MIDI.

    "Launchpad Mini" (MK1 y MK2), "Launchpad S" y el Launchpad original
    ("Launchpad") usan el protocolo clásico. El resto (MK2 RGB, Pro, X,
    Mini MK3) sigue con el protocolo RGB, que era el único soportado antes.
    """
    # "2- Launchpad Mini", "MIDIIN2 (Launchpad Mini)", "Launchpad Mini:... 20:0"
    words = re.findall(r"[a-z0-9]+", port_name.lower())
    if "launchpad" not in words or "mk3" in words:
        return RGB
    after = words[words.index("launchpad") + 1:]
    after = [w for w in after if not w.isdigit()]  # "Launchpad Mini 1"
    if not after or after[0] in ("mini", "s"):
        return MINI
    return RGB
