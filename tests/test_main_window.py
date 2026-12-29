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
    with patch("ui.main_window.updater.launch_replacer") as launch, \
         patch.object(window, "close") as close:
        window._install_update(dialog, "/tmp/new.app", "/Apps/Launchpad Sampler.app")
    launch.assert_called_once()
    dialog.mark_installing.assert_called_once()
    close.assert_called_once()


def test_install_update_aborts_if_user_cancels_save(window):
    window._dirty = True
    with patch.object(window, "_confirm_discard", return_value=False), \
         patch("ui.main_window.updater.launch_replacer") as launch:
        window._install_update(MagicMock(), "/tmp/new.app", "/Apps/X.app")
    launch.assert_not_called()
