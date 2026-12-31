from __future__ import annotations
import logging
import os
from pathlib import Path
from typing import Optional
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QLabel, QSlider, QToolButton, QFileDialog, QMessageBox,
    QStackedWidget, QStatusBar, QInputDialog,
)
from models.project import PadConfig, Bank, Project
from engine.audio_engine import AudioEngine
from engine.midi_engine import MidiEngine, pad_to_note, note_to_pad, list_midi_devices
from ui.pad_grid import PadGrid
from ui.bank_selector import BankSelector, MAX_BANKS, clean_bank_name, next_bank_name
from ui.pad_config_panel import PadConfigPanel
from ui.settings_panel import SettingsPanel
from ui.pad_config_dialog import PadConfigDialog
from ui.startup_animation import StartupAnimation
from ui.about_dialog import AboutDialog
from ui.update_dialog import UpdateDialog
from engine import updater
from config.version import __version__
from ui.color_palette import LP_COLORS
import sounddevice as sd

# Cada cuánto se revisa si el Launchpad se desenchufó o se volvió a enchufar
MIDI_WATCH_MS = 2000


PROJECT_FILTER = "Proyecto LP Sampler (*.lpsampler)"


class MainWindow(QMainWindow):
    # Señales para pasar eventos de hilos MIDI/audio al hilo de la UI.
    # Qt las encola automáticamente cuando se emiten desde otro hilo.
    physical_pad_pressed = pyqtSignal(int)
    scene_pressed = pyqtSignal(int)
    playback_finished = pyqtSignal(int)

    def __init__(
        self,
        project: Project,
        midi_engine: MidiEngine,
        audio_engine: AudioEngine,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.project = project
        self.midi_engine = midi_engine
        self.audio_engine = audio_engine
        self.assignment_mode_active = False
        self._project_path: Optional[str] = None
        self._dirty = False
        self._intro: Optional[StartupAnimation] = None
        self._pad_dialog: Optional[PadConfigDialog] = None

        self.physical_pad_pressed.connect(self.on_physical_pad)
        self.scene_pressed.connect(self.on_bank_changed)
        self.playback_finished.connect(self._on_playback_finished)

        self._update_title()
        self.resize(800, 540)
        self._build_ui()
        self._build_menu()
        self._connect_midi()
        self._update_grid_bank()

    # ── Construcción de UI ──────────────────────────────────────────────

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setSpacing(4)
        main_layout.setContentsMargins(8, 8, 8, 4)

        # Fila superior: bancos + botón modo asignación
        bank_row = QHBoxLayout()
        names = [b.name for b in self.project.banks]
        self.bank_selector = BankSelector(names=names)
        self.bank_selector.bank_changed.connect(self.on_bank_changed)
        self.bank_selector.add_bank_requested.connect(self._on_add_bank)
        self.bank_selector.rename_requested.connect(self.rename_bank)
        self.bank_selector.delete_requested.connect(self.delete_bank)
        bank_row.addWidget(self.bank_selector, 1)

        self.btn_assignment_mode = QToolButton()
        self.btn_assignment_mode.setText("⚡ Modo Asignación")
        self.btn_assignment_mode.setCheckable(True)
        self.btn_assignment_mode.clicked.connect(self.toggle_assignment_mode)
        bank_row.addWidget(self.btn_assignment_mode)
        main_layout.addLayout(bank_row)

        # Área central: grid + panel derecho
        center_area = QHBoxLayout()
        self.grid = PadGrid(color_palette=LP_COLORS)
        self.grid.pad_selected.connect(self.on_pad_click_ui)
        center_area.addWidget(self.grid, 1)

        # Panel derecho apilado: config pad / ajustes
        self.stack_panel = QStackedWidget()
        self.stack_panel.setMinimumWidth(240)
        self.stack_panel.setMaximumWidth(300)

        self.config_panel = PadConfigPanel()
        self.config_panel.color_changed.connect(self.on_color_changed)
        self.config_panel.audio_changed.connect(self.on_audio_changed)
        self.stack_panel.addWidget(self.config_panel)  # índice 0

        midi_devices = list_midi_devices()
        audio_devices = [d["name"] for d in sd.query_devices()
                         if d.get("max_output_channels", 0) > 0]
        self.settings_panel = SettingsPanel(
            settings=self.project.settings,
            midi_devices=midi_devices,
            audio_devices=audio_devices,
        )
        self.settings_panel.settings_changed.connect(self.on_settings_changed)
        self.stack_panel.addWidget(self.settings_panel)  # índice 1

        center_area.addWidget(self.stack_panel)
        main_layout.addLayout(center_area, 1)

        # Barra de estado
        self.label_status = QLabel("● Sin conexión")
        self.statusBar().addWidget(self.label_status, 1)

        self.label_note = QLabel("")
        self.statusBar().addPermanentWidget(self.label_note)

        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(int(self.project.settings.volume * 100))
        self.volume_slider.setMaximumWidth(100)
        self.volume_slider.valueChanged.connect(self._on_volume_slider)
        self.statusBar().addPermanentWidget(QLabel("Vol:"))
        self.statusBar().addPermanentWidget(self.volume_slider)

    def _build_menu(self) -> None:
        mb = self.menuBar()

        m_file = mb.addMenu("Archivo")
        m_file.addAction("Nuevo", self.new_project)
        m_file.addAction("Abrir...", self.open_project)
        m_file.addAction("Guardar", self.save_project)
        m_file.addAction("Guardar como...", self.save_project_as)
        m_file.addSeparator()
        m_file.addAction("Salir", self.close)

        m_config = mb.addMenu("Configuración")
        m_config.addAction("Ajustes", self.show_settings)

        m_help = mb.addMenu("Ayuda")
        m_help.addAction("Comprobar actualizaciones…", self.check_for_updates)
        m_help.addSeparator()
        m_help.addAction("Acerca de", self.show_about)

    # ── MIDI ────────────────────────────────────────────────────────────

    def _connect_midi(self) -> None:
        # Los callbacks de rtmidi corren en otro hilo: solo emiten señales.
        self.midi_engine.set_callback_pad(self.physical_pad_pressed.emit)
        self.midi_engine.set_callback_scene(self.scene_pressed.emit)
        self._reconnect_midi()
        # Detecta cuando se desenchufa o se vuelve a enchufar el Launchpad
        self._midi_watch = QTimer(self)
        self._midi_watch.setInterval(MIDI_WATCH_MS)
        self._midi_watch.timeout.connect(self._check_midi_connection)
        self._midi_watch.start()

    def _check_midi_connection(self) -> None:
        engine = self.midi_engine
        s = self.project.settings
        if engine.connected:
            if not engine.is_device_present():
                self._stop_intro()
                engine.mark_lost()
                self.label_status.setText(
                    "● Launchpad desconectado — volvé a enchufarlo y se conecta solo"
                )
                self.settings_panel.set_midi_devices(list_midi_devices())
        elif engine.can_connect(s.midi_input or "Launchpad", s.midi_output or None):
            self.settings_panel.set_midi_devices(list_midi_devices())
            self._reconnect_midi(interactive=False)

    def _reconnect_midi(self, interactive: bool = True) -> None:
        s = self.project.settings
        try:
            ok = self.midi_engine.connect(
                s.midi_input or "Launchpad", s.midi_output or None
            )
        except Exception:
            ok = False
        if ok:
            model = self.midi_engine.model
            device = self.midi_engine.device_name
            # El modelo detectado, salvo que ya figure en el nombre del puerto
            suffix = "" if model.name.lower() in device.lower() else f" ({model.name})"
            self.label_status.setText(f"● Conectado: {device}{suffix}")
            self._apply_model(model)
            self._play_intro()
        else:
            self.label_status.setText("● Sin conexión — abrí Configuración > Ajustes")
            if interactive:
                self.show_settings()

    def _apply_model(self, model) -> None:
        """Muestra en pantalla los colores que puede encender el modelo."""
        display = model.display_colors()
        self.grid.set_color_palette(display)
        self.config_panel.palette.set_colors(model.palette(), display)

    def _play_intro(self) -> None:
        """Anillos que salen del centro al conectar; después, los pads del
        banco. Tocar un pad o cambiar de banco la corta."""
        self._stop_intro()
        self._intro = StartupAnimation(self.midi_engine.set_pad_color, self)
        self._intro.finished.connect(self._refresh_leds)
        self._intro.start()

    def _stop_intro(self) -> None:
        intro, self._intro = self._intro, None
        if intro is not None:
            intro.finished.disconnect()
            intro.stop()
            intro.deleteLater()

    def _refresh_leds(self) -> None:
        self.midi_engine.update_bank_leds(
            self.project.active_bank,
            self.project.active_bank_index,
            self.project.banks,
        )

    def _show_note(self, pad_id: int) -> None:
        row, col = note_to_pad(pad_id)
        note = self.midi_engine.model.device_note(pad_id)
        self.label_note.setText(f"Nota: {note}  (R{row+1} C{col+1})")

    def on_physical_pad(self, pad_id: int) -> None:
        """Pad físico presionado (ya en el hilo de la UI vía señal)."""
        if self._intro is not None and self._intro.running:
            self._stop_intro()
            self._refresh_leds()
        self._show_note(pad_id)
        if self.assignment_mode_active:
            if self._pad_dialog is not None:
                # Ya hay una ventana abierta: las pulsaciones siguen llegando
                # mientras espera (exec), así que no se abre otra encima.
                self._pad_dialog.raise_()
                self._pad_dialog.activateWindow()
                return
            bank = self.project.active_bank  # se guarda acá aunque se cambie de banco
            current_config = bank.pads.get(pad_id)
            model = self.midi_engine.model
            dialog = PadConfigDialog(
                pad_id=pad_id, current_config=current_config, parent=self,
                colors=model.palette(), display=model.display_colors(),
            )
            self._pad_dialog = dialog
            try:
                accepted = dialog.exec()
            finally:
                self._pad_dialog = None
            if accepted:
                new_config = dialog.get_config()
                if new_config:
                    bank.pads[pad_id] = new_config
                    if bank is self.project.active_bank:
                        self.midi_engine.set_pad_color(pad_id, new_config.color)
                        row, col = note_to_pad(pad_id)
                        self.grid.set_pad_color(row, col, new_config.color)
                    self._mark_dirty()
        else:
            config = self.project.active_bank.pads.get(pad_id)
            if not config or not config.audio_file:
                return
            if not os.path.exists(config.audio_file):
                self.statusBar().showMessage(
                    f"Archivo no encontrado: {config.audio_file}", 4000
                )
                return
            started = self.audio_engine.play(
                config.audio_file,
                volume=self.project.settings.volume,
                mode=self.project.settings.play_mode,
                pad_id=pad_id,
                on_complete=self.playback_finished.emit,
                device=self.project.settings.audio_output or None,
            )
            if started:
                self.midi_engine.start_blink(pad_id, config.color)

    def _on_playback_finished(self, pad_id: int) -> None:
        """Restaura el color estático del pad al terminar el audio."""
        config = self.project.active_bank.pads.get(pad_id)
        self.midi_engine.stop_blink(pad_id, config.color if config else 0)

    def on_pad_click_ui(self, row: int, col: int) -> None:
        """Selección desde la UI (click en grid)."""
        pad_id = pad_to_note(row, col)
        self._show_note(pad_id)
        config = self.project.active_bank.pads.get(pad_id)
        self.config_panel.show_pad(pad_id, config)
        self.stack_panel.setCurrentIndex(0)

    def on_color_changed(self, pad_id: int, color: int) -> None:
        config = self.project.active_bank.pads.get(pad_id)
        if config:
            config.color = color
        else:
            self.project.active_bank.pads[pad_id] = PadConfig(audio_file="", color=color)
        row, col = note_to_pad(pad_id)
        self.grid.set_pad_color(row, col, color)
        self.midi_engine.set_pad_color(pad_id, color)
        self._mark_dirty()

    def on_audio_changed(self, pad_id: int, path: str) -> None:
        config = self.project.active_bank.pads.get(pad_id)
        if config:
            config.audio_file = path
        else:
            self.project.active_bank.pads[pad_id] = PadConfig(audio_file=path, color=0)
        self._mark_dirty()

    def on_bank_changed(self, index: int) -> None:
        if index < 0 or index >= len(self.project.banks):
            return
        self._stop_intro()
        self.project.active_bank_index = index
        self.bank_selector.set_active(index)
        self._update_grid_bank()
        self._refresh_leds()

    def _on_add_bank(self) -> None:
        count = len(self.project.banks)
        if count >= MAX_BANKS:
            return
        name = next_bank_name([b.name for b in self.project.banks])
        self.project.banks.append(Bank(name=name))
        self.bank_selector.add_bank(name)
        self.on_bank_changed(count)
        self._mark_dirty()

    def rename_bank(self, index: int) -> None:
        if not 0 <= index < len(self.project.banks):
            return
        bank = self.project.banks[index]
        text, ok = QInputDialog.getText(
            self, "Renombrar banco", "Nombre del banco:", text=bank.name
        )
        if not ok:
            return
        name = clean_bank_name(text)
        if not name:
            QMessageBox.warning(self, "Renombrar banco", "El nombre no puede estar vacío.")
            return
        if name == bank.name:
            return
        bank.name = name
        self.bank_selector.rename_bank(index, name)
        self._mark_dirty()

    def delete_bank(self, index: int) -> None:
        banks = self.project.banks
        if not 0 <= index < len(banks):
            return
        if len(banks) == 1:
            QMessageBox.information(
                self, "Eliminar banco", "El proyecto tiene que tener al menos un banco."
            )
            return
        bank = banks[index]
        if bank.pads:
            n = len(bank.pads)
            answer = QMessageBox.question(
                self,
                "Eliminar banco",
                f"El banco «{bank.name}» tiene {n} pad{'s' if n != 1 else ''} "
                "configurado" + ("s" if n != 1 else "") + ". ¿Eliminarlo?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        active = self.project.active_bank_index
        if index == active:
            # Los pads que suenan son del banco activo: cortarlos
            self.audio_engine.stop_all()
        del banks[index]
        if index < active:
            active -= 1
        elif index == active:
            active = min(index, len(banks) - 1)
        self.project.active_bank_index = active
        self.bank_selector.set_banks([b.name for b in banks], active)
        self.config_panel.show_pad(None, None)
        self._update_grid_bank()
        self._refresh_leds()
        self._mark_dirty()

    def on_settings_changed(self, settings) -> None:
        old = self.project.settings
        midi_changed = (settings.midi_input != old.midi_input
                        or settings.midi_output != old.midi_output)
        audio_changed = settings.audio_output != old.audio_output
        self.project.settings = settings
        self.volume_slider.blockSignals(True)
        self.volume_slider.setValue(int(round(settings.volume * 100)))
        self.volume_slider.blockSignals(False)
        if audio_changed:
            self.audio_engine.stop_all()
        if midi_changed and settings.midi_input:
            self._reconnect_midi()
        self._mark_dirty()

    def toggle_assignment_mode(self) -> None:
        self.assignment_mode_active = not self.assignment_mode_active
        self.btn_assignment_mode.setChecked(self.assignment_mode_active)

    def show_settings(self) -> None:
        self.stack_panel.setCurrentIndex(1)

    def show_about(self) -> None:
        dialog = AboutDialog(
            connected_device=self.midi_engine.device_name,
            parent=self,
        )
        dialog.exec()

    def check_for_updates(self) -> None:
        dialog = UpdateDialog(parent=self)
        dialog.install_requested.connect(
            lambda new_app, installed: self._install_update(dialog, new_app, installed)
        )
        dialog.exec()

    def _install_update(self, dialog: UpdateDialog, new_app: str, installed: str) -> None:
        """Cierra la app y lanza el script que reemplaza la instalación."""
        if not self._confirm_discard():
            return
        try:
            # El aviso para la próxima apertura es opcional: si no se puede
            # guardar, se actualiza igual
            log = updater.record_pending(str(dialog.target_version), Path(installed),
                                         Path(new_app))
        except Exception as e:
            log = None
            logging.getLogger(__name__).warning("No se pudo guardar el aviso: %s", e)
        try:
            updater.launch_replacer(
                Path(new_app), Path(installed), work_dir=dialog.work_dir, log_path=log
            )
        except Exception as e:
            QMessageBox.critical(self, "Actualización", f"No se pudo instalar:\n{e}")
            return
        dialog.mark_installing()
        dialog.reject()
        self._dirty = False  # ya se guardó o se descartó en _confirm_discard
        self.close()

    def check_previous_update(self) -> None:
        """Al abrir: si se acaba de actualizar, confirma que funcionó o
        explica qué pasó (antes, si fallaba, volvía a abrir la versión vieja
        sin avisar)."""
        result = updater.take_update_result(__version__, updater.installed_app_path())
        if result is None:
            return
        if result.ok:
            QMessageBox.information(self, "Actualización",
                                    f"Listo: se actualizó a la versión {__version__}.")
            return
        text = (f"No se pudo instalar la versión {result.version}; "
                f"sigue abierta la {__version__}.\n\n")
        if result.error:
            text += f"Motivo: {result.error}\n\n"
        text += ("Suele pasar cuando un antivirus (por ejemplo AVG o Avast) "
                 "bloquea el archivo nuevo mientras lo analiza. Podés esperar "
                 "unos minutos y volver a probar desde Ayuda → Comprobar "
                 "actualizaciones, o agregar la carpeta de la app a las "
                 "excepciones del antivirus.")
        if result.new_app is not None:
            text += ("\n\nTambién podés reemplazarla a mano: la versión nueva "
                     f"quedó descargada en\n{result.new_app}")
        QMessageBox.warning(self, "Actualización", text)

    # ── Archivo ─────────────────────────────────────────────────────────

    def new_project(self) -> None:
        if not self._confirm_discard():
            return
        self._load_project_into_ui(Project.new(), None)

    def open_project(self) -> None:
        from config.project_file import load_project
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Abrir proyecto", "", PROJECT_FILTER)
        if path:
            try:
                project = load_project(path)
            except Exception as e:
                QMessageBox.critical(self, "Error", f"No se pudo abrir el proyecto:\n{e}")
                return
            self._load_project_into_ui(project, path)

    def _load_project_into_ui(self, project: Project, path: Optional[str]) -> None:
        """Reemplaza el proyecto y sincroniza toda la UI y los LEDs."""
        old_settings = self.project.settings
        self.audio_engine.stop_all()
        self.project = project
        self._project_path = path
        self.bank_selector.set_banks(
            [b.name for b in project.banks], project.active_bank_index
        )
        self.settings_panel.set_settings(project.settings)
        self.volume_slider.blockSignals(True)
        self.volume_slider.setValue(int(round(project.settings.volume * 100)))
        self.volume_slider.blockSignals(False)
        self.config_panel.show_pad(None, None)
        self._update_grid_bank()
        s = project.settings
        if s.midi_input and (s.midi_input != old_settings.midi_input
                             or s.midi_output != old_settings.midi_output):
            self._reconnect_midi()
        else:
            self._refresh_leds()
        self._dirty = False
        self._update_title()

    def save_project(self) -> None:
        if self._project_path:
            self._save_to(self._project_path)
        else:
            self.save_project_as()

    def save_project_as(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Guardar proyecto", "", PROJECT_FILTER)
        if path:
            if not path.endswith(".lpsampler"):
                path += ".lpsampler"
            self._save_to(path)

    def _save_to(self, path: str) -> None:
        from config.project_file import save_project
        try:
            save_project(self.project, path)
            self._project_path = path
            self._dirty = False
            self._update_title()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo guardar:\n{e}")

    # ── Helpers ─────────────────────────────────────────────────────────

    def _update_grid_bank(self) -> None:
        bank = self.project.active_bank
        for row in range(8):
            for col in range(8):
                note = pad_to_note(row, col)
                config = bank.pads.get(note)
                color = config.color if config else 0
                self.grid.set_pad_color(row, col, color)

    def _on_volume_slider(self, value: int) -> None:
        self.project.settings.volume = value / 100.0
        self.settings_panel.set_volume(value / 100.0)
        self._mark_dirty()

    def _mark_dirty(self) -> None:
        if not self._dirty:
            self._dirty = True
            self._update_title()

    def _update_title(self) -> None:
        name = os.path.basename(self._project_path) if self._project_path else "Sin título"
        mark = " *" if self._dirty else ""
        self.setWindowTitle(f"{name}{mark} — Launchpad Mini MK2 Sampler")

    def _confirm_discard(self) -> bool:
        """Pregunta si guardar cambios pendientes. False = cancelar acción."""
        if not self._dirty:
            return True
        answer = QMessageBox.question(
            self,
            "Cambios sin guardar",
            "El proyecto tiene cambios sin guardar. ¿Guardarlos?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        if answer == QMessageBox.StandardButton.Save:
            self.save_project()
            return not self._dirty  # si canceló el diálogo de guardado
        return True

    def closeEvent(self, event) -> None:
        if not self._confirm_discard():
            event.ignore()
            return
        self._stop_intro()
        self.audio_engine.stop_all()
        self.midi_engine.disconnect()
        super().closeEvent(event)
