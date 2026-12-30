from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from config.version import __version__
from engine.updater import UpdateInfo
from ui.update_dialog import UpdateDialog


def _info():
    return UpdateInfo(
        version="9.0.0", tag="v9.0.0", notes="- Mejoras", html_url="https://x/rel",
        asset_name="pkg.zip", asset_url="https://x/pkg.zip", asset_size=1024 * 1024,
    )


def test_up_to_date_message(qapp):
    d = UpdateDialog(auto_check=False, installed=Path("/Apps/X.app"))
    d.on_check_result(None)
    assert "última versión" in d.label.text()
    assert not d.btn_update.isVisible()


def test_update_available_from_source_offers_github(qapp):
    d = UpdateDialog(auto_check=False)  # desde código fuente: installed=None
    d.on_check_result(_info())
    assert "9.0.0" in d.label.text()
    assert d.btn_update.text() == "Ver en GitHub"


def test_update_available_installed(qapp, tmp_path):
    app = tmp_path / "Launchpad Sampler.app"
    app.mkdir()
    d = UpdateDialog(auto_check=False, installed=app)
    d.on_check_result(_info())
    assert d.btn_update.text() == "Actualizar"


def test_download_ready_emits_install(qapp, tmp_path, qtbot):
    app = tmp_path / "Launchpad Sampler.app"
    app.mkdir()
    d = UpdateDialog(auto_check=False, installed=app)
    d.on_check_result(_info())
    d.on_download_ready("/tmp/nueva/Launchpad Sampler.app")
    assert d.btn_update.text() == "Reiniciar y actualizar"
    with qtbot.waitSignal(d.install_requested) as blocker:
        d.btn_update.click()
    assert blocker.args == ["/tmp/nueva/Launchpad Sampler.app", str(app)]


def test_error_offers_retry(qapp, tmp_path):
    d = UpdateDialog(auto_check=False, installed=tmp_path)
    d.on_check_result(_info())
    d.on_error("Falló la descarga de la actualización.")
    assert "Falló" in d.label.text()
    assert d.btn_update.text() == "Reintentar"


def test_about_dialog_shows_current_version(qapp):
    from ui.about_dialog import AboutDialog
    assert __version__ in AboutDialog(connected_device="x").label_info.text()


def test_pyproject_version_matches():
    import importlib.metadata
    assert importlib.metadata.version("launchpad-sampler") == __version__


def test_translocated_app_explains_move_to_applications(qapp, tmp_path):
    app = tmp_path / "AppTranslocation" / "ABC" / "d" / "Launchpad Sampler.app"
    app.mkdir(parents=True)
    d = UpdateDialog(auto_check=False, installed=app)
    d.on_check_result(_info())
    assert "Aplicaciones" in d.label.text()
    assert d.btn_update.text() == "Descargar manualmente"


def test_dialog_is_big_enough_for_notes(qapp):
    d = UpdateDialog(auto_check=False, installed=Path("/Apps/X.app"))
    assert d.minimumWidth() >= 560
    assert d.notes.minimumHeight() >= 180
