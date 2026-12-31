from pathlib import Path
import pytest
from unittest.mock import MagicMock, patch
from models.project import Project, Bank
from ui.main_window import MainWindow


@pytest.fixture
def window(qapp):
    midi_engine = MagicMock()
    midi_engine.connected = False
    midi_engine.device_name = "Sin conexión"
    midi_engine.connect.return_value = False
    midi_engine.can_connect.return_value = False   # sin Launchpad enchufado
    midi_engine.is_device_present.return_value = True
    audio_engine = MagicMock()
    project = Project.new()
    with patch("ui.main_window.list_midi_devices", return_value=[]), \
         patch("ui.main_window.sd.query_devices", return_value=[]):
        return MainWindow(project=project, midi_engine=midi_engine, audio_engine=audio_engine)


def test_window_has_title(window):
    assert "Launchpad" in window.windowTitle()


def test_status_bar_shows_disconnected(window):
    assert "Desconectado" in window.label_status.text() or \
           "Sin conexión" in window.label_status.text()


def test_assignment_mode_starts_disabled(window):
    assert window.assignment_mode_active is False


def test_toggle_assignment_mode(window):
    window.toggle_assignment_mode()
    assert window.assignment_mode_active is True
    window.toggle_assignment_mode()
    assert window.assignment_mode_active is False


def test_add_bank_and_switch(window):
    window._on_add_bank()
    assert len(window.project.banks) == 2
    assert window.project.active_bank_index == 1


def test_load_project_rebuilds_bank_tabs(window):
    from models.project import PadConfig
    project = Project.new()
    project.banks += [Bank(name="B"), Bank(name="C")]
    project.active_bank_index = 2
    window._load_project_into_ui(project, "/tmp/x.lpsampler")
    assert window.bank_selector.count() == 4  # 3 + "+"
    assert window.bank_selector.active_bank == 2
    assert window._dirty is False
    window.audio_engine.stop_all.assert_called()


def test_physical_pad_signal_plays_audio(window, qtbot, tmp_path):
    from models.project import PadConfig
    wav = tmp_path / "kick.wav"
    wav.write_bytes(b"x")
    window.project.active_bank.pads[11] = PadConfig(audio_file=str(wav), color=5)
    window.audio_engine.play.return_value = True
    window.physical_pad_pressed.emit(11)
    window.audio_engine.play.assert_called_once()
    window.midi_engine.start_blink.assert_called_once_with(11, 5)


def test_playback_finished_restores_led(window):
    from models.project import PadConfig
    window.project.active_bank.pads[11] = PadConfig(audio_file="/a.wav", color=5)
    window.playback_finished.emit(11)
    window.midi_engine.stop_blink.assert_called_with(11, 5)


def test_color_change_marks_dirty(window):
    window.on_color_changed(11, 5)
    assert window._dirty is True
    assert "*" in window.windowTitle()


def test_help_menu_has_check_updates(window):
    help_menu = [a for a in window.menuBar().actions() if a.text() == "Ayuda"][0].menu()
    texts = [a.text() for a in help_menu.actions()]
    assert "Comprobar actualizaciones…" in texts


def test_install_update_launches_replacer_and_closes(window):
    dialog = MagicMock()
    dialog.target_version = "9.9.9"
    with patch("ui.main_window.updater.launch_replacer") as launch, \
         patch("ui.main_window.updater.record_pending", return_value=Path("/tmp/u.log")) as rec, \
         patch.object(window, "close") as close:
        window._install_update(dialog, "/tmp/new.app", "/Apps/Launchpad Sampler.app")
    launch.assert_called_once()
    rec.assert_called_once()
    assert rec.call_args[0][0] == "9.9.9"
    assert launch.call_args.kwargs["log_path"] == Path("/tmp/u.log")
    dialog.mark_installing.assert_called_once()
    close.assert_called_once()


def test_install_update_aborts_if_user_cancels_save(window):
    window._dirty = True
    with patch.object(window, "_confirm_discard", return_value=False), \
         patch("ui.main_window.updater.launch_replacer") as launch:
        window._install_update(MagicMock(), "/tmp/new.app", "/Apps/X.app")
    launch.assert_not_called()


def _window_with_banks(window, names, active=0):
    from models.project import PadConfig
    window.project.banks = [Bank(name=n) for n in names]
    window.project.banks[1].pads[11] = PadConfig(audio_file="/a.wav", color=5)
    window.project.active_bank_index = active
    window.bank_selector.set_banks(names, active)
    return window


def test_rename_bank(window):
    from PyQt6.QtWidgets import QInputDialog
    with patch.object(QInputDialog, "getText", return_value=("  Batería ", True)):
        window.rename_bank(0)
    assert window.project.banks[0].name == "Batería"
    assert window.bank_selector.tabText(0) == "Batería"
    assert window._dirty


def test_rename_bank_rejects_empty(window):
    from PyQt6.QtWidgets import QInputDialog, QMessageBox
    with patch.object(QInputDialog, "getText", return_value=("   ", True)), \
         patch.object(QMessageBox, "warning") as warn:
        window.rename_bank(0)
    warn.assert_called_once()
    assert window.project.banks[0].name == "Banco 1"


def test_rename_bank_cancel_keeps_name(window):
    from PyQt6.QtWidgets import QInputDialog
    with patch.object(QInputDialog, "getText", return_value=("X", False)):
        window.rename_bank(0)
    assert window.project.banks[0].name == "Banco 1"
    assert not window._dirty


def test_delete_empty_bank_before_active_shifts_index(window):
    _window_with_banks(window, ["A", "B", "C"], active=2)
    window.delete_bank(0)  # vacío: sin confirmación
    assert [b.name for b in window.project.banks] == ["B", "C"]
    assert window.project.active_bank_index == 1
    assert window.bank_selector.active_bank == 1
    assert window.bank_selector.count() == 3  # 2 + "+"


def test_delete_active_bank_stops_audio(window):
    _window_with_banks(window, ["A", "B", "C"], active=2)
    window.delete_bank(2)
    window.audio_engine.stop_all.assert_called()
    assert window.project.active_bank_index == 1


def test_delete_bank_with_pads_asks_confirmation(window):
    from PyQt6.QtWidgets import QMessageBox
    _window_with_banks(window, ["A", "B"])
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No) as q:
        window.delete_bank(1)
    q.assert_called_once()
    assert len(window.project.banks) == 2
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
        window.delete_bank(1)
    assert [b.name for b in window.project.banks] == ["A"]


def test_cannot_delete_last_bank(window):
    from PyQt6.QtWidgets import QMessageBox
    with patch.object(QMessageBox, "information") as info:
        window.delete_bank(0)
    info.assert_called_once()
    assert len(window.project.banks) == 1


def test_add_after_delete_reuses_number(window):
    _window_with_banks(window, ["Banco 1", "Banco 2", "Banco 3"])
    window.delete_bank(2)
    window._on_add_bank()
    assert [b.name for b in window.project.banks] == ["Banco 1", "Banco 2", "Banco 3"]


def test_renamed_bank_survives_save_and_load(window, tmp_path):
    from PyQt6.QtWidgets import QInputDialog
    from config.project_file import load_project
    with patch.object(QInputDialog, "getText", return_value=("Voces", True)):
        window.rename_bank(0)
    path = tmp_path / "p.lpsampler"
    window._save_to(str(path))
    assert load_project(path).banks[0].name == "Voces"


def test_connecting_a_mini_switches_palette_and_status(window):
    from engine.launchpad_models import MINI, pad_to_note
    from models.project import PadConfig
    window.project.active_bank.pads[pad_to_note(0, 0)] = PadConfig(audio_file="", color=72)
    window.midi_engine.connect.return_value = True
    window.midi_engine.device_name = "Launchpad Mini"
    window.midi_engine.model = MINI
    window._reconnect_midi()
    assert "Launchpad Mini" in window.label_status.text()
    assert list(window.config_panel.palette.buttons) == MINI.palette()
    # El grid en pantalla muestra el LED real del Mini (rojo intenso)
    window._update_grid_bank()
    assert "#FF0000" in window.grid.buttons[(0, 0)].styleSheet()
    # La nota mostrada es la del Mini (fila 0, col 0 = nota 0)
    window._show_note(pad_to_note(0, 0))
    assert window.label_note.text().startswith("Nota: 0 ")


def test_connect_plays_intro_then_shows_bank(window, qtbot):
    from engine.launchpad_models import MINI
    window.midi_engine.connect.return_value = True
    window.midi_engine.device_name = "Launchpad Mini"
    window.midi_engine.model = MINI
    window.midi_engine.update_bank_leds.reset_mock()
    window._reconnect_midi()
    assert window._intro is not None and window._intro.running
    window.midi_engine.update_bank_leds.assert_not_called()
    qtbot.waitUntil(lambda: window.midi_engine.update_bank_leds.called, timeout=6000)


def test_pad_press_cuts_intro(window):
    from engine.launchpad_models import MINI
    window.midi_engine.connect.return_value = True
    window.midi_engine.device_name = "Launchpad Mini"
    window.midi_engine.model = MINI
    window._reconnect_midi()
    window.midi_engine.update_bank_leds.reset_mock()
    window.on_physical_pad(11)
    assert window._intro is None
    window.midi_engine.update_bank_leds.assert_called_once()


def test_assignment_mode_opens_a_single_dialog(window):
    """Las pulsaciones llegan mientras la ventana espera: no se acumulan."""
    from ui import main_window as mw
    opened = []

    class FakeDialog:
        def __init__(self, **kwargs):
            opened.append(self)
            self.raised = 0

        def exec(self):
            # Mientras está abierta se vuelve a tocar el mismo pad y otro
            window.on_physical_pad(11)
            window.on_physical_pad(12)
            return False

        def raise_(self):
            self.raised += 1

        def activateWindow(self):
            pass

    window.assignment_mode_active = True
    with patch.object(mw, "PadConfigDialog", FakeDialog):
        window.on_physical_pad(11)
        assert len(opened) == 1
        assert opened[0].raised == 2
        assert window._pad_dialog is None
        window.on_physical_pad(11)  # ya cerrada: se puede abrir de nuevo
        assert len(opened) == 2


def test_pad_dialog_saves_into_the_bank_it_was_opened_for(window):
    from ui import main_window as mw
    from models.project import Bank, PadConfig
    window.project.banks.append(Bank(name="Banco 2"))

    class FakeDialog:
        def __init__(self, **kwargs):
            pass

        def exec(self):
            window.on_bank_changed(1)  # botón 2 del Launchpad con la ventana abierta
            return True

        def get_config(self):
            return PadConfig(audio_file="/a.wav", color=21)

    window.assignment_mode_active = True
    with patch.object(mw, "PadConfigDialog", FakeDialog):
        window.on_physical_pad(11)
    assert window.project.banks[0].pads[11].audio_file == "/a.wav"
    assert 11 not in window.project.banks[1].pads



def test_unplugging_launchpad_is_detected(window):
    window.midi_engine.connected = True
    window.midi_engine.is_device_present.return_value = False
    with patch("ui.main_window.list_midi_devices", return_value=[]):
        window._check_midi_connection()
    window.midi_engine.mark_lost.assert_called_once()
    assert "desconectado" in window.label_status.text()


def test_plugging_launchpad_back_reconnects_without_jumping_to_settings(window):
    from engine.launchpad_models import MINI
    window.stack_panel.setCurrentIndex(0)
    window.midi_engine.connected = False
    window.midi_engine.can_connect.return_value = True
    window.midi_engine.connect.return_value = True
    window.midi_engine.device_name = "Launchpad Mini 1"
    window.midi_engine.model = MINI
    with patch("ui.main_window.list_midi_devices", return_value=["Launchpad Mini 1"]):
        window._check_midi_connection()
    window.midi_engine.connect.assert_called()
    assert "Conectado: Launchpad Mini 1" in window.label_status.text()
    assert window.settings_panel.combo_midi_in.currentText() == "Launchpad Mini 1"


def test_failed_automatic_reconnect_does_not_jump_to_settings(window):
    window.stack_panel.setCurrentIndex(0)
    window.midi_engine.can_connect.return_value = True
    window.midi_engine.connect.return_value = False
    with patch("ui.main_window.list_midi_devices", return_value=["Launchpad Mini 0"]):
        window._check_midi_connection()
    assert window.stack_panel.currentIndex() == 0



def test_failed_update_is_reported_on_start(window, tmp_path):
    from engine.updater import UpdateResult
    result = UpdateResult(ok=False, version="9.9.9", new_app=tmp_path / "n.exe",
                          error="no se pudo reemplazar: acceso denegado")
    with patch("ui.main_window.updater.take_update_result", return_value=result), \
         patch("ui.main_window.QMessageBox.warning") as warn:
        window.check_previous_update()
    text = warn.call_args[0][2]
    assert "9.9.9" in text and "acceso denegado" in text and "antivirus" in text
    assert str(tmp_path / "n.exe") in text


def test_successful_update_is_confirmed(window):
    from engine.updater import UpdateResult
    result = UpdateResult(ok=True, version="9.9.9", new_app=None, error="")
    with patch("ui.main_window.updater.take_update_result", return_value=result), \
         patch("ui.main_window.QMessageBox.information") as info:
        window.check_previous_update()
    info.assert_called_once()


def test_no_update_no_message(window):
    with patch("ui.main_window.updater.take_update_result", return_value=None), \
         patch("ui.main_window.QMessageBox.information") as info, \
         patch("ui.main_window.QMessageBox.warning") as warn:
        window.check_previous_update()
    info.assert_not_called(); warn.assert_not_called()
