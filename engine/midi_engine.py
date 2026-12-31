from __future__ import annotations
import logging
import re
import threading
from typing import Callable, Optional

import rtmidi

logger = logging.getLogger(__name__)

from engine.launchpad_models import (  # noqa: F401  (re-exportados)
    RGB, LaunchpadModel, SCENE_CCS, detect_model, note_to_pad, pad_to_note,
)

# Botones de arriba (1-8) que eligen el banco
SCENE_NOTES = SCENE_CCS


def list_midi_devices() -> list[str]:
    try:
        midi_in = rtmidi.MidiIn()
        return midi_in.get_ports()
    except Exception as e:  # sin subsistema MIDI disponible
        logger.error("No se pudieron listar dispositivos MIDI: %s", e)
        return []


def _base_name(port: str) -> str:
    """Nombre del puerto sin el número que agrega el sistema, que puede
    cambiar al reenchufar: "Launchpad Mini 0" → "launchpad mini" (Windows,
    macOS); "Launchpad Mini:Launchpad Mini MIDI 1 20:0" (Linux) también."""
    return re.sub(r"(\s+\d+(:\d+)?)+$", "", port).strip().lower()


def _find_port(ports: list[str], name: str) -> Optional[int]:
    """Busca la coincidencia exacta; si no, parcial (sin mayúsculas); si no,
    el mismo dispositivo con otro número (al reenchufarlo en Windows,
    "Launchpad Mini 0" puede volver como "Launchpad Mini 1")."""
    if not name:
        return None
    if name in ports:
        return ports.index(name)
    partial = next(
        (i for i, p in enumerate(ports) if name.lower() in p.lower()),
        None,
    )
    if partial is not None:
        return partial
    base = _base_name(name)
    return next((i for i, p in enumerate(ports) if _base_name(p) == base), None)


class MidiEngine:
    def __init__(self) -> None:
        self._midi_in = rtmidi.MidiIn()
        self._midi_out = rtmidi.MidiOut()
        self._connected = False
        self._port_name = ""
        self._lock = threading.Lock()
        self._callback_pad: Optional[Callable[[int], None]] = None
        self._callback_scene: Optional[Callable[[int], None]] = None
        self.model: LaunchpadModel = RGB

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
        self.model = detect_model(self._port_name)
        self._init_device()
        logger.info("Launchpad conectado: %s (%s)", self._port_name, self.model.name)
        return True

    def can_connect(self, device_name: str = "Launchpad",
                    output_name: Optional[str] = None) -> bool:
        """True si connect() encontraría los puertos (sin abrirlos)."""
        try:
            ports_in = self._midi_in.get_ports()
            ports_out = self._midi_out.get_ports()
        except Exception:
            return False
        has_out = (_find_port(ports_out, output_name or device_name) is not None
                   or (bool(output_name) and _find_port(ports_out, device_name) is not None))
        return _find_port(ports_in, device_name) is not None and has_out

    def is_device_present(self) -> bool:
        """True si el puerto conectado sigue en la lista del sistema (si se
        desenchufó el Launchpad, desaparece)."""
        if not self._connected:
            return False
        try:
            ports = self._midi_in.get_ports()
        except Exception:
            return False
        base = _base_name(self._port_name)
        return any(p == self._port_name or _base_name(p) == base for p in ports)

    def mark_lost(self) -> None:
        """El Launchpad se desenchufó: cierra los puertos sin mandarle nada."""
        self._close_ports()
        self._connected = False
        self._port_name = ""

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
        """Inicializa el Launchpad y vacía el buffer de eventos."""
        for message in self.model.init_messages():
            self._send(message)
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
        # Con el Launchpad desenchufado, cerrar puede fallar: no importa
        for port in (self._midi_in, self._midi_out):
            try:
                if port.is_port_open():
                    port.close_port()
            except Exception as e:
                logger.warning("No se pudo cerrar el puerto MIDI: %s", e)

    def _reset_device(self) -> None:
        """Apaga todos los LEDs al desconectar."""
        for message in self.model.reset_messages():
            self._send(message)

    def set_callback_pad(self, callback: Callable[[int], None]) -> None:
        """callback(pad_id: int) llamado al presionar un pad del grid."""
        self._callback_pad = callback

    def set_callback_scene(self, callback: Callable[[int], None]) -> None:
        """callback(bank_index: int) llamado al presionar botón de escena."""
        self._callback_scene = callback

    def set_pad_color(self, pad_id: int, color: int) -> None:
        """Envía color estático a un pad. color=0 apaga."""
        self._send(self.model.pad_message(pad_id, color))

    def start_blink(self, pad_id: int, color: int) -> None:
        """Hace parpadear un pad mientras suena."""
        self.stop_blink(pad_id)
        self._send(self.model.blink_message(pad_id, color))

    def stop_blink(self, pad_id: int, color: int = 0) -> None:
        """Detiene el parpadeo y restaura color estático."""
        self._send(self.model.pad_message(pad_id, color))

    def set_bank_button(self, bank_index: int, state: str) -> None:
        """Botón de banco (1-8 arriba): "off", "used" o "active" (titila)."""
        self._send(self.model.bank_button_message(bank_index, state))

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
                self.set_bank_button(i, "off")
            elif i == active_bank_index:
                self.set_bank_button(i, "active")
            elif b.pads:
                self.set_bank_button(i, "used")
            else:
                self.set_bank_button(i, "off")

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
            # Solo el grid 8x8; los botones de la derecha (A-H) no se usan
            pad_id = self.model.pad_from_note(note)
            if pad_id is not None and self._callback_pad:
                self._callback_pad(pad_id)
        elif msg_type == 0xB0:  # control change (botones 1-8 de arriba)
            if note in SCENE_NOTES and self._callback_scene:
                self._callback_scene(SCENE_NOTES.index(note))

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def device_name(self) -> str:
        if not self._connected:
            return "Sin conexión"
        return self._port_name or "Desconocido"
