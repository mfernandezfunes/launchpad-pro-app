import pytest
from unittest.mock import patch, MagicMock, call
from engine.midi_engine import MidiEngine, pad_to_note, note_to_pad, SCENE_NOTES


@pytest.fixture(autouse=True)
def fake_rtmidi():
    # Evita depender de un subsistema MIDI real (p. ej. ALSA en CI)
    with patch("engine.midi_engine.rtmidi.MidiIn"), \
         patch("engine.midi_engine.rtmidi.MidiOut"):
        yield


def test_pad_to_note_top_left_corner():
    # Fila visual 0 (arriba), col 0 → nota MIDI 81
    assert pad_to_note(0, 0) == 81


def test_pad_to_note_bottom_right_corner():
    # Fila visual 7 (abajo), col 7 → nota MIDI 18
    assert pad_to_note(7, 7) == 18


def test_note_to_pad_roundtrip():
    for row in range(8):
        for col in range(8):
            note = pad_to_note(row, col)
            r2, c2 = note_to_pad(note)
            assert (r2, c2) == (row, col)


def test_scene_notes_are_8():
    assert len(SCENE_NOTES) == 8


def test_list_midi_devices_calls_rtmidi():
    with patch("engine.midi_engine.rtmidi.MidiIn") as mock_in:
        mock_in.return_value.get_ports.return_value = ["Launchpad Mini", "otro"]
        from engine.midi_engine import list_midi_devices
        devices = list_midi_devices()
        assert "Launchpad Mini" in devices


def test_connect_detects_launchpad():
    engine = MidiEngine()
    with patch.object(engine, "_midi_in") as mock_in, \
         patch.object(engine, "_midi_out") as mock_out:
        mock_in.get_ports.return_value = ["Launchpad Mini MK2", "otro"]
        mock_out.get_ports.return_value = ["Launchpad Mini MK2", "otro"]
        result = engine.connect()
        assert result is True


def test_set_pad_color_sends_note_on():
    engine = MidiEngine()
    mock_out = MagicMock()
    engine._midi_out = mock_out
    engine._connected = True
    engine.set_pad_color(pad_id=11, color=3)
    # note_on ch1 (0x90), nota 11, velocity 3
    mock_out.send_message.assert_called_with([0x90, 11, 3])


def test_set_pad_color_turns_off_with_0():
    engine = MidiEngine()
    mock_out = MagicMock()
    engine._midi_out = mock_out
    engine._connected = True
    engine.set_pad_color(pad_id=11, color=0)
    mock_out.send_message.assert_called_with([0x90, 11, 0])


def _connected_engine():
    engine = MidiEngine()
    engine._midi_out = MagicMock()
    engine._connected = True
    return engine


def test_connect_prefers_configured_port():
    engine = MidiEngine()
    ports = ["Launchpad Mini MK2 A", "Launchpad Mini MK2 B"]
    engine._midi_in.get_ports.return_value = ports
    engine._midi_out.get_ports.return_value = ports
    assert engine.connect("Launchpad Mini MK2 B") is True
    engine._midi_in.open_port.assert_called_with(1)
    assert engine.device_name == "Launchpad Mini MK2 B"


def test_connect_returns_false_without_device():
    engine = MidiEngine()
    engine._midi_in.get_ports.return_value = ["otro"]
    engine._midi_out.get_ports.return_value = ["otro"]
    assert engine.connect() is False
    assert engine.device_name == "Sin conexión"


def test_short_messages_are_ignored():
    engine = _connected_engine()
    cb = MagicMock()
    engine.set_callback_pad(cb)
    engine._on_message(([0xC0, 5], 0.0))  # program change (2 bytes)
    engine._on_message(([0xF8], 0.0))     # clock
    cb.assert_not_called()


def test_grid_note_triggers_pad_callback():
    engine = _connected_engine()
    cb = MagicMock()
    engine.set_callback_pad(cb)
    engine._on_message(([0x90, 11, 127], 0.0))
    engine._on_message(([0x90, 19, 127], 0.0))  # columna de escena: ignorada
    cb.assert_called_once_with(11)


def test_scene_cc_triggers_scene_callback():
    engine = _connected_engine()
    cb = MagicMock()
    engine.set_callback_scene(cb)
    engine._on_message(([0xB0, 106, 127], 0.0))
    cb.assert_called_once_with(2)


def test_send_errors_do_not_raise():
    engine = _connected_engine()
    engine._midi_out.send_message.side_effect = RuntimeError("desconectado")
    engine.set_pad_color(11, 3)  # no debe lanzar


def test_update_bank_leds_turns_off_unused_scene_buttons():
    from models.project import Bank
    engine = _connected_engine()
    banks = [Bank(name="A"), Bank(name="B")]
    engine.update_bank_leds(banks[0], 0, banks)
    sent = [c.args[0] for c in engine._midi_out.send_message.call_args_list]
    # Botones de escena 3-8 (CC 106-111) apagados
    for cc in range(106, 112):
        assert [0xB0, cc, 0] in sent
    assert [0xB1, 104, 3] in sent  # banco activo titila


def test_find_port_matches_same_device_with_another_number():
    from engine.midi_engine import _find_port
    # Windows renumera el puerto al reenchufar
    assert _find_port(["Microsoft GS", "Launchpad Mini 1"], "Launchpad Mini 0") == 1
    assert _find_port(["Launchpad Mini:Launchpad Mini MIDI 1 24:0"],
                      "Launchpad Mini:Launchpad Mini MIDI 1 20:0") == 0
    assert _find_port(["Launchpad MK2 0"], "Launchpad Mini 0") is None


def test_unplug_is_detected_and_ports_closed_without_sending():
    engine = MidiEngine()
    engine._midi_in.get_ports.return_value = ["Launchpad Mini 0"]
    engine._midi_out.get_ports.return_value = ["Launchpad Mini 0"]
    engine._midi_in.get_message.return_value = None
    assert engine.connect("Launchpad Mini 0")
    assert engine.is_device_present()
    engine._midi_in.get_ports.return_value = []          # desenchufado
    assert not engine.is_device_present()
    engine._midi_out.send_message.reset_mock()
    engine._midi_out.close_port.side_effect = RuntimeError("device gone")
    engine.mark_lost()                                   # no debe lanzar
    assert not engine.connected
    engine._midi_out.send_message.assert_not_called()


def test_replug_with_new_number_reconnects():
    engine = MidiEngine()
    engine._midi_in.get_ports.return_value = ["Launchpad Mini 1"]
    engine._midi_out.get_ports.return_value = ["Launchpad Mini 1"]
    engine._midi_in.get_message.return_value = None
    assert engine.can_connect("Launchpad Mini 0")
    assert engine.connect("Launchpad Mini 0")
    assert engine.device_name == "Launchpad Mini 1"


def test_can_connect_false_without_launchpad():
    engine = MidiEngine()
    engine._midi_in.get_ports.return_value = ["Microsoft GS Wavetable Synth 0"]
    engine._midi_out.get_ports.return_value = ["Microsoft GS Wavetable Synth 0"]
    assert not engine.can_connect("Launchpad Mini 0")
