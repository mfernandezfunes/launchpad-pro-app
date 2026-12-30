from unittest.mock import MagicMock, patch

import pytest

from engine.colors import (
    LP_COLORS, MINI_LEDS, mini_palette_indices, mini_velocity, nearest_mini_led,
)
from engine.launchpad_models import MINI, RGB, detect_model, pad_to_note
from engine.midi_engine import MidiEngine


@pytest.fixture(autouse=True)
def fake_rtmidi():
    with patch("engine.midi_engine.rtmidi.MidiIn"), \
         patch("engine.midi_engine.rtmidi.MidiOut"):
        yield


# ── Detección por nombre de puerto ──────────────────────────────────

@pytest.mark.parametrize("port", [
    "Launchpad Mini", "2- Launchpad Mini", "MIDIIN2 (Launchpad Mini)",
    "Launchpad Mini:Launchpad Mini MIDI 1 20:0", "Launchpad Mini MK2",
    "Launchpad S", "Launchpad", "Launchpad Mini 1",
])
def test_classic_ports_use_mini_protocol(port):
    assert detect_model(port) is MINI


@pytest.mark.parametrize("port", [
    "Launchpad MK2", "Launchpad Pro", "Launchpad X",
    "Launchpad Mini MK3 LPMiniMK3 MIDI", "IAC Driver Bus 1",
])
def test_other_ports_keep_rgb_protocol(port):
    assert detect_model(port) is RGB


# ── Notas del Launchpad Mini ────────────────────────────────────────

def test_mini_grid_notes():
    # Arriba a la izquierda = nota 0; abajo a la derecha = 16*7+7 = 119
    assert MINI.device_note(pad_to_note(0, 0)) == 0
    assert MINI.device_note(pad_to_note(0, 7)) == 7
    assert MINI.device_note(pad_to_note(7, 0)) == 112
    assert MINI.device_note(pad_to_note(7, 7)) == 119


def test_mini_note_roundtrip():
    for row in range(8):
        for col in range(8):
            pad_id = pad_to_note(row, col)
            assert MINI.pad_from_note(MINI.device_note(pad_id)) == pad_id


def test_mini_right_column_buttons_are_ignored():
    # A-H: notas 8, 24, ..., 120 (columna 8)
    for row in range(8):
        assert MINI.pad_from_note(16 * row + 8) is None


# ── Colores del Launchpad Mini ──────────────────────────────────────

def test_mini_velocity_off_and_flags():
    assert mini_velocity(0) == 0x0C          # apagado, copy+clear
    assert mini_velocity(0) & 0x33 == 0
    red_full = mini_velocity(72)             # rojo brillante
    assert red_full & 0x03 == 3 and red_full & 0x30 == 0
    green_full = mini_velocity(21)           # verde
    assert green_full & 0x30 == 0x30 and green_full & 0x03 == 0


def test_every_rgb_color_maps_to_a_lit_led():
    for index in LP_COLORS:
        if index != 0:
            assert nearest_mini_led(index) != (0, 0)


def test_mini_palette_has_one_entry_per_led():
    indices = mini_palette_indices()
    assert len(indices) == len(MINI_LEDS)
    assert len(set(indices)) == len(indices)
    for (_, red, green, _), index in zip(MINI_LEDS, indices):
        assert nearest_mini_led(index) == (red, green)


# ── MidiEngine con un Launchpad Mini conectado ──────────────────────

def _mini_engine():
    engine = MidiEngine()
    ports = ["Launchpad Mini"]
    engine._midi_in.get_ports.return_value = ports
    engine._midi_out.get_ports.return_value = ports
    engine._midi_in.get_message.return_value = None
    assert engine.connect() is True
    engine._midi_out.send_message.reset_mock()
    return engine


def _sent(engine):
    return [c.args[0] for c in engine._midi_out.send_message.call_args_list]


def test_connect_mini_sends_reset_and_enables_flashing():
    engine = MidiEngine()
    engine._midi_in.get_ports.return_value = ["Launchpad Mini"]
    engine._midi_out.get_ports.return_value = ["Launchpad Mini"]
    engine._midi_in.get_message.return_value = None
    engine.connect()
    assert engine.model is MINI
    sent = _sent(engine)
    assert sent[:2] == [[0xB0, 0, 0], [0xB0, 0, 0x28]]
    assert not any(m[0] == 0xF0 for m in sent)  # nada de SysEx RGB


def test_mini_set_pad_color_translates_note_and_color():
    engine = _mini_engine()
    engine.set_pad_color(pad_to_note(0, 0), 72)  # rojo
    assert _sent(engine)[-1] == [0x90, 0, mini_velocity(72)]


def test_mini_blink_uses_flash_flag():
    engine = _mini_engine()
    pad = pad_to_note(2, 3)
    engine.start_blink(pad, 21)
    note = 16 * 2 + 3
    assert _sent(engine)[-1] == [0x90, note, 0x38]   # verde intenso, flash
    engine.stop_blink(pad, 21)
    assert _sent(engine)[-1] == [0x90, note, 0x3C]   # verde intenso, fijo


def test_mini_pad_press_reports_pad_id():
    engine = _mini_engine()
    cb = MagicMock()
    engine.set_callback_pad(cb)
    engine._on_message(([0x90, 0, 127], 0.0))    # arriba a la izquierda
    engine._on_message(([0x90, 8, 127], 0.0))    # botón A: ignorado
    engine._on_message(([0x90, 0, 0], 0.0))      # soltar: ignorado
    cb.assert_called_once_with(pad_to_note(0, 0))


def test_mini_bank_buttons():
    from models.project import Bank
    engine = _mini_engine()
    banks = [Bank(name="A"), Bank(name="B", pads={11: MagicMock()}), Bank(name="C")]
    engine.update_bank_leds(banks[0], 0, banks)
    sent = _sent(engine)
    assert [0xB0, 104, 0x38] in sent   # activo: verde titilando
    assert [0xB0, 105, 0x1C] in sent   # con pads: verde bajo
    assert [0xB0, 106, 0x0C] in sent   # vacío: apagado
    assert [0xB0, 111, 0x0C] in sent   # sin banco: apagado
    # El grid del Mini usa notas 0-119, nunca las del RGB
    grid = [m for m in sent if m[0] == 0x90]
    assert len(grid) == 64 and all(m[1] % 16 < 8 for m in grid)


def test_mini_disconnect_resets_device():
    engine = _mini_engine()
    engine.disconnect()
    assert _sent(engine)[-1] == [0xB0, 0, 0]


def test_rgb_device_keeps_old_protocol():
    engine = MidiEngine()
    engine._midi_in.get_ports.return_value = ["Launchpad MK2"]
    engine._midi_out.get_ports.return_value = ["Launchpad MK2"]
    engine._midi_in.get_message.return_value = None
    engine.connect()
    assert engine.model is RGB
    engine.set_pad_color(11, 5)
    assert _sent(engine)[-1] == [0x90, 11, 5]
