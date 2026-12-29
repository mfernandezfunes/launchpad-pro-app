from __future__ import annotations
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QMenu, QTabBar

BANK_NAMES = list("ABCDEFGH")
MAX_BANKS = 8
MAX_NAME_LEN = 20


def next_bank_name(existing: list[str]) -> str:
    """Primera letra A-H que no esté en uso (tras borrar el B, el próximo
    banco nuevo se llama B y no se repite un nombre)."""
    used = set(existing)
    for name in BANK_NAMES:
        if name not in used:
            return name
    n = len(existing) + 1
    while f"Banco {n}" in used:
        n += 1
    return f"Banco {n}"


def clean_bank_name(text: str) -> str:
    """Normaliza un nombre ingresado: sin espacios de más y con largo máximo.
    Devuelve "" si no es válido."""
    return " ".join(text.split())[:MAX_NAME_LEN]


class BankSelector(QTabBar):
    bank_changed = pyqtSignal(int)
    add_bank_requested = pyqtSignal()
    rename_requested = pyqtSignal(int)
    delete_requested = pyqtSignal(int)

    def __init__(self, names: list[str], parent=None) -> None:
        super().__init__(parent)
        self._bank_count = 0
        self.setElideMode(Qt.TextElideMode.ElideRight)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        for name in names:
            self._add_tab(name)
        self._update_plus_tab()
        self.currentChanged.connect(self._on_tab_changed)

    def _add_tab(self, name: str) -> None:
        idx = self.addTab(name)
        self.setTabToolTip(idx, f"{name}\nDoble clic para renombrar · clic derecho para más opciones")
        self._bank_count += 1

    def add_bank(self, name: str) -> None:
        self.blockSignals(True)
        if self._bank_count < MAX_BANKS:
            self.removeTab(self.count() - 1)  # quitar "+"
        self._add_tab(name)
        self._update_plus_tab()
        self.blockSignals(False)

    def set_banks(self, names: list[str], current: int = 0) -> None:
        """Reconstruye las pestañas (p. ej. al abrir o crear un proyecto,
        o al eliminar un banco)."""
        self.blockSignals(True)
        while self.count():
            self.removeTab(0)
        self._bank_count = 0
        for name in names:
            self._add_tab(name)
        self._update_plus_tab()
        if 0 <= current < self._bank_count:
            self.setCurrentIndex(current)
        self.blockSignals(False)

    def rename_bank(self, index: int, name: str) -> None:
        if self.is_bank_tab(index):
            self.setTabText(index, name)
            self.setTabToolTip(index, f"{name}\nDoble clic para renombrar · clic derecho para más opciones")

    def set_active(self, index: int) -> None:
        """Selecciona un banco sin emitir señales."""
        if 0 <= index < self._bank_count:
            self.blockSignals(True)
            self.setCurrentIndex(index)
            self.blockSignals(False)

    def is_bank_tab(self, index: int) -> bool:
        """True si el índice es un banco (no la pestaña "+")."""
        return 0 <= index < self._bank_count

    @property
    def bank_count(self) -> int:
        return self._bank_count

    def _update_plus_tab(self) -> None:
        if self._bank_count < MAX_BANKS:
            idx = self.addTab("+")
            self.setTabToolTip(idx, "Agregar banco")

    def _on_tab_changed(self, index: int) -> None:
        if self._bank_count < MAX_BANKS and index == self.count() - 1:
            self.add_bank_requested.emit()
        else:
            self.bank_changed.emit(index)

    def mouseDoubleClickEvent(self, event) -> None:
        index = self.tabAt(event.position().toPoint())
        if self.is_bank_tab(index):
            self.rename_requested.emit(index)
        else:
            super().mouseDoubleClickEvent(event)

    def build_context_menu(self, index: int) -> QMenu:
        menu = QMenu(self)
        menu.addAction("Renombrar…", lambda: self.rename_requested.emit(index))
        act_delete = menu.addAction("Eliminar banco…", lambda: self.delete_requested.emit(index))
        act_delete.setEnabled(self._bank_count > 1)
        return menu

    def _show_context_menu(self, pos) -> None:
        index = self.tabAt(pos)
        if self.is_bank_tab(index):
            self.build_context_menu(index).exec(self.mapToGlobal(pos))

    @property
    def active_bank(self) -> int:
        return self.currentIndex()
