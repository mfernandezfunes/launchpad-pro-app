from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QThread, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QProgressBar, QPushButton,
    QTextBrowser, QVBoxLayout,
)

from config.version import __version__
from engine import updater


def _breakable(path: Path) -> str:
    """Ruta en HTML que puede partirse en varias líneas (después de cada /)."""
    import html
    return html.escape(str(path)).replace("/", "/&#8203;").replace("\\", "\\&#8203;")


class _CheckThread(QThread):
    found = pyqtSignal(object)   # UpdateInfo | None
    failed = pyqtSignal(str)

    def run(self) -> None:
        try:
            self.found.emit(updater.check_for_update(__version__))
        except updater.UpdateError as e:
            self.failed.emit(str(e))
        except Exception as e:  # pragma: no cover - errores inesperados
            self.failed.emit(f"Error inesperado: {e}")


class _DownloadThread(QThread):
    progress = pyqtSignal(int, int)
    ready = pyqtSignal(str)       # ruta de la app nueva
    failed = pyqtSignal(str)

    def __init__(self, info: updater.UpdateInfo, work_dir: Path, parent=None) -> None:
        super().__init__(parent)
        self.info = info
        self.work_dir = work_dir
        self.cancel = threading.Event()

    def run(self) -> None:
        try:
            zip_path = updater.download(
                self.info, self.work_dir,
                progress=lambda d, t: self.progress.emit(d, t),
                cancel=self.cancel,
            )
            new_app = updater.extract(zip_path, self.work_dir / "nueva")
            self.ready.emit(str(new_app))
        except updater.UpdateError as e:
            self.failed.emit(str(e))
        except Exception as e:  # pragma: no cover
            self.failed.emit(f"Error inesperado: {e}")


class UpdateDialog(QDialog):
    """Ayuda > Comprobar actualizaciones.

    Emite install_requested(nueva_app, app_instalada) cuando la versión
    nueva está descargada y lista; la ventana principal se encarga de
    cerrar la app y lanzar el reemplazo.
    """

    install_requested = pyqtSignal(str, str)

    def __init__(self, parent=None, installed: Optional[Path] = None,
                 auto_check: bool = True) -> None:
        super().__init__(parent)
        self.setWindowTitle("Comprobar actualizaciones")
        self.setMinimumSize(560, 360)
        self.resize(640, 480)
        self.setSizeGripEnabled(True)
        self._installed = installed if installed is not None else updater.installed_app_path()
        self._info: Optional[updater.UpdateInfo] = None
        self._work_dir: Optional[Path] = None
        self._new_app: Optional[str] = None
        self._check_thread: Optional[_CheckThread] = None
        self._download_thread: Optional[_DownloadThread] = None
        self._installing = False

        layout = QVBoxLayout(self)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.label.setOpenExternalLinks(True)
        layout.addWidget(self.label)

        self.notes = QTextBrowser()
        self.notes.setMinimumHeight(180)
        self.notes.setOpenExternalLinks(True)
        self.notes.setVisible(False)
        layout.addWidget(self.notes)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.buttons = QDialogButtonBox()
        self.btn_update = QPushButton("Actualizar")
        self.btn_update.clicked.connect(self._on_update_clicked)
        self.btn_update.setVisible(False)
        self.buttons.addButton(self.btn_update, QDialogButtonBox.ButtonRole.AcceptRole)
        self.btn_close = self.buttons.addButton(QDialogButtonBox.StandardButton.Close)
        self.btn_close.setText("Cerrar")
        self.btn_close.clicked.connect(self.reject)
        layout.addWidget(self.buttons)

        if auto_check:
            self.start_check()

    # ── Comprobación ────────────────────────────────────────────────

    def start_check(self) -> None:
        self.label.setText(f"Versión instalada: {__version__}\nBuscando actualizaciones…")
        self.progress.setRange(0, 0)  # indeterminado
        self.progress.setVisible(True)
        self._check_thread = _CheckThread(self)
        self._check_thread.found.connect(self.on_check_result)
        self._check_thread.failed.connect(self.on_error)
        self._check_thread.start()

    def on_check_result(self, info: Optional[updater.UpdateInfo]) -> None:
        self.progress.setVisible(False)
        self._info = info
        if info is None:
            self.label.setText(
                f"Tenés la última versión ({__version__})."
            )
            return
        size_mb = info.asset_size / (1024 * 1024) if info.asset_size else 0
        self.label.setText(
            f"<b>Hay una versión nueva: {info.version}</b><br>"
            f"Versión instalada: {__version__}"
            + (f"<br>Descarga: {size_mb:.1f} MB" if size_mb else "")
        )
        if info.notes:
            self.notes.setMarkdown(info.notes)
            self.notes.setVisible(True)
        if self._installed is None:
            # Ejecutando desde el código fuente: no hay app que reemplazar
            self.btn_update.setText("Ver en GitHub")
            self.label.setText(
                self.label.text()
                + "<br><br>La app se está ejecutando desde el código fuente: "
                "actualizá con <code>git pull</code> o descargá el paquete."
            )
        elif updater.is_translocated(self._installed):
            # macOS la abrió desde una copia temporal de solo lectura
            self.btn_update.setText("Descargar manualmente")
            self.label.setText(
                self.label.text()
                + "<br><br>macOS está ejecutando la app desde una copia "
                "temporal de solo lectura, así que no puede actualizarse sola."
                "<br>Para que funcione: cerrá la app, arrastrá "
                "<b>Launchpad Sampler</b> a la carpeta <b>Aplicaciones</b> "
                "con el Finder, abrila desde ahí y volvé a comprobar."
            )
        elif not updater.can_replace(self._installed):
            self.btn_update.setText("Descargar manualmente")
            self.label.setText(
                self.label.text()
                + f"<br><br>No hay permiso de escritura en "
                f"<code>{_breakable(self._installed.parent)}</code>. Descargá el paquete "
                "y reemplazalo a mano."
            )
        self.btn_update.setVisible(True)

    # ── Descarga e instalación ──────────────────────────────────────

    def _on_update_clicked(self) -> None:
        if self._info is None:
            return
        if self._new_app:
            self._request_install()
            return
        if self._installed is None or not updater.can_replace(self._installed):
            QDesktopServices.openUrl(QUrl(self._info.html_url))
            return
        self.btn_update.setEnabled(False)
        self.btn_close.setText("Cancelar")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.label.setText(f"Descargando versión {self._info.version}…")
        self._work_dir = updater.make_work_dir()
        self._download_thread = _DownloadThread(self._info, self._work_dir, self)
        self._download_thread.progress.connect(self._on_progress)
        self._download_thread.ready.connect(self.on_download_ready)
        self._download_thread.failed.connect(self.on_error)
        self._download_thread.start()

    def _on_progress(self, done: int, total: int) -> None:
        if total > 0:
            self.progress.setValue(int(done * 100 / total))

    def on_download_ready(self, new_app: str) -> None:
        self._new_app = new_app
        self.progress.setValue(100)
        self.btn_close.setText("Más tarde")
        self.btn_update.setText("Reiniciar y actualizar")
        self.btn_update.setEnabled(True)
        self.label.setText(
            f"La versión {self._info.version} está lista.<br>"
            "La app se va a cerrar, se reemplaza la instalación y vuelve a abrirse."
        )

    def _request_install(self) -> None:
        self.install_requested.emit(self._new_app, str(self._installed))

    @property
    def target_version(self) -> str:
        return self._info.version if self._info else ""

    @property
    def work_dir(self) -> Optional[Path]:
        return self._work_dir

    def on_error(self, message: str) -> None:
        self.progress.setVisible(False)
        self.btn_update.setEnabled(True)
        self.btn_close.setText("Cerrar")
        self.label.setText(f"No se pudo completar la actualización.\n{message}")
        updater.cleanup(self._work_dir)
        self._work_dir = None
        self._new_app = None
        self.btn_update.setVisible(self._info is not None)
        if self._info is not None:
            self.btn_update.setText("Reintentar")

    def reject(self) -> None:
        if self._download_thread and self._download_thread.isRunning():
            self._download_thread.cancel.set()
            self._download_thread.wait(5000)
        if self._check_thread and self._check_thread.isRunning():
            self._check_thread.wait(11000)
        if not self._installing:
            # Si no se instaló, no dejar archivos temporales
            updater.cleanup(self._work_dir)
            self._work_dir = None
        super().reject()

    def mark_installing(self) -> None:
        """La ventana principal lo llama justo antes de lanzar el reemplazo,
        para que no se borre la app nueva al cerrar el diálogo."""
        self._installing = True
