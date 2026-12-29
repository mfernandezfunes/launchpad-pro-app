from __future__ import annotations
import logging
import threading
from typing import Callable, Optional

import rtmidi

logger = logging.getLogger(__name__)

# Notas de escena: CC 104-111 (fila superior del LP Mini MK2)
SCENE_NOTES = list(range(104, 112))

# SysEx para Launchpad Mini MK2 (device ID 0x18)
SYSEX_HEADER_MK2 = [0x00, 0x20, 0x29, 0x02, 0x18]
LAYOUT_SESSION = 0x00
LAYOUT_DRUM_RACK = 0x01
LAYOUT_USER = 0x03


def pad_to_note(row: int, col: int) -> int:
    """Convierte posición visual del grid (row 0=arriba) a nota MIDI."""
    midi_row = 8 - row  # fila visual 0 → fila MIDI 8 (notas 81-88)
    return midi_row * 10 + (col + 1)


def note_to_pad(note: int) -> tuple[int, int]:
    """Convierte nota MIDI a posición visual del grid (row 0=arriba)."""
    midi_row = note // 10
    col = (note % 10) - 1
    row = 8 - midi_row
    return row, col


def list_midi_devices() -> list[str]:
    try:
        midi_in = rtmidi.MidiIn()
        return midi_in.get_ports()
    except Exception as e:  # sin subsistema MIDI disponible
        logger.error("No se pudieron listar dispositivos MIDI: %s", e)
        return []


def _find_port(ports: list[str], name: str) -> Optional[int]:
    """Busca primero coincidencia exacta y luego parcial (sin mayúsculas)."""
    if not name:
        return None
    if name in ports:
        return ports.index(name)
    return next(
        (i for i, p in enumerate(ports) if name.lower() in p.lower()),
        None,
    )


class MidiEngine:
    def __init__(self) -> None:
        self._midi_in = rtmidi.MidiIn()
        self._midi_out = rtmidi.MidiOut()
        self._connected = False
        self._port_name = ""
        self._lock = threading.Lock()
        self._callback_pad: Optional[Callable[[int], None]] = None
        self._callback_scene: Optional[Callable[[int], None]] = None

    def connect(
        self,
        device_name: str = "Launchpad",
        output_name: Optional[str] = None,
    ) -> bool:
        """Abre los puertos MIDI. device_name/output_name pueden ser el nombre
        exacto del puerto (desde Ajustes) o un fragmento ("Launchpad")."""
        if self._connected:
            self.disconnect()
        ports_in = self._midi_in.get_ports()
        ports_out = self._midi_out.get_ports()
        idx_in = _find_port(ports_in, device_name)
        idx_out = _find_port(ports_out, output_name or device_name)
        if idx_out is None and output_name:
            idx_out = _find_port(ports_out, device_name)
        if idx_in is None or idx_out is None:
            logger.warning("Launchpad no encontrado en puertos MIDI")
            return False
        try:
            self._midi_in.open_port(idx_in)
            self._midi_out.open_port(idx_out)
        except Exception as e:
            logger.error("No se pudo abrir el puerto MIDI: %s", e)
            self._close_ports()
            return False
        self._midi_in.set_callback(self._on_message)
        self._connected = True
        self._port_name = ports_in[idx_in]
        self._init_device()
        logger.info("Launchpad conectado: %s", self._port_name)
        return True

    def _send(self, message: list[int]) -> None:
        """Envía un mensaje MIDI de forma segura entre hilos."""
        if not self._connected:
            return
        try:
            with self._lock:
                self._midi_out.send_message(message)
        except Exception as e:
            logger.error("Error enviando MIDI %s: %s", message, e)

    def _init_device(self) -> None:
        """Inicializa el Launchpad: layout Session y flush de buffer."""
        self._send([0xF0] + SYSEX_HEADER_MK2 + [0x22, LAYOUT_SESSION, 0xF7])
        self._flush_buttons()

    def _flush_buttons(self) -> None:
        """Limpia el buffer de eventos pendientes del Launchpad."""
        for _ in range(64):
            msg = self._midi_in.get_message()
            if msg is None:
                break

    def disconnect(self) -> None:
        if self._connected:
            self._reset_device()
        self._close_ports()
        self._connected = False
        self._port_name = ""

    def _close_ports(self) -> None:
        try:
            self._midi_in.cancel_callback()
        except Exception:
            pass
        if self._midi_in.is_port_open():
            self._midi_in.close_port()
        if self._midi_out.is_port_open():
            self._midi_out.close_port()

    def _reset_device(self) -> None:
        """Apaga todos los LEDs al desconectar."""
        self._send([0xF0] + SYSEX_HEADER_MK2 + [0x0E, 0x00, 0xF7])

    def set_callback_pad(self, callback: Callable[[int], None]) -> None:
        """callback(pad_id: int) llamado al presionar un pad del grid."""
        self._callback_pad = callback

    def set_callback_scene(self, callback: Callable[[int], None]) -> None:
        """callback(bank_index: int) llamado al presionar botón de escena."""
        self._callback_scene = callback

    def set_pad_color(self, pad_id: int, color: int) -> None:
        """Envía color estático a un pad. color=0 apaga."""
        self._send([0x90, pad_id, color])

    def start_blink(self, pad_id: int, color: int) -> None:
        """Hace parpadear un pad usando canal 2 (0x91) del LP Mini MK2."""
        self.stop_blink(pad_id)
        self._send([0x91, pad_id, color])

    def stop_blink(self, pad_id: int, color: int = 0) -> None:
        """Detiene el parpadeo y restaura color estático."""
        self._send([0x90, pad_id, color])

    def set_scene_color(self, bank_index: int, color: int) -> None:
        """Envía color a un botón de escena (CC 104-111)."""
        self._send([0xB0, 104 + bank_index, color])

    def update_bank_leds(self, bank, active_bank_index: int, all_banks: list) -> None:
        """Actualiza todos los LEDs del LP para el banco dado."""
        # Apagar todos los pads del grid
        for row in range(8):
            for col in range(8):
                note = pad_to_note(row, col)
                self.set_pad_color(note, 0)
        # Iluminar pads del banco activo
        for note, pad_config in bank.pads.items():
            self.set_pad_color(note, pad_config.color)
        # Actualizar botones de escena (los 8: al eliminar un banco, el
        # botón que quedó sin banco tiene que apagarse)
        for i in range(len(SCENE_NOTES)):
            b = all_banks[i] if i < len(all_banks) else None
            if b is None:
                self.set_scene_color(i, color=0)
            elif i == active_bank_index:
                self.start_scene_blink(i, color=3)  # titila verde
            elif b.pads:
                self.set_scene_color(i, color=1)  # iluminado fijo bajo
            else:
                self.set_scene_color(i, color=0)  # apagado

    def start_scene_blink(self, bank_index: int, color: int) -> None:
        self._send([0xB1, 104 + bank_index, color])  # canal 2 = titila

    def _on_message(self, message, data=None) -> None:
        msg, _ = message
        if len(msg) < 3:  # program change, clock, etc.
            return
        status, note, velocity = msg[0], msg[1], msg[2]
        if velocity == 0:
            return
        channel = status & 0x0F
        msg_type = status & 0xF0
        if msg_type == 0x90 and channel == 0:  # note_on canal 1
            if 11 <= note <= 88 and 1 <= (note % 10) <= 8:  # pad del grid
                if self._callback_pad:
                    self._callback_pad(note)
        elif msg_type == 0xB0:  # control change (botones de escena)
            if note in SCENE_NOTES and self._callback_scene:
                self._callback_scene(note - 104)

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def device_name(self) -> str:
        if not self._connected:
            return "Sin conexión"
        return self._port_name or "Desconocido"
