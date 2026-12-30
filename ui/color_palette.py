from __future__ import annotations
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QWidget, QGridLayout, QPushButton

from engine.colors import LP_COLORS  # noqa: F401  (re-exportado)

# Subconjunto curado de colores distinguibles para el selector UI
# Cada valor es el índice MIDI real que se envía al hardware
CURATED_COLORS: list[int] = [
    0,          # off/negro
    3,          # blanco
    5,          # rojo
    72,         # rojo brillante
    9,          # naranja
    84,         # naranja brillante
    96,         # naranja claro
    12,         # amarillo
    13,         # amarillo puro
    121,        # amarillo dorado
    17,         # verde lima
    21,         # verde
    76,         # verde oscuro
    124,        # verde brillante
    33,         # verde menta
    125,        # verde esmeralda
    126,        # turquesa
    90,         # cyan
    78,         # cyan claro
    37,         # azul claro
    41,         # azul
    45,         # azul puro
    67,         # azul intenso
    79,         # azul profundo
    92,         # azul marino
    49,         # violeta
    81,         # púrpura
    69,         # púrpura oscuro
    94,         # magenta
    53,         # fucsia
    118,        # rosa
    57,         # rosa fuerte
    95,         # rosa rojo
    82,         # borgoña
    2,          # gris
    70,         # gris medio
    71,         # gris oscuro
]


class ColorPalette(QWidget):
    color_selected = pyqtSignal(int)  # índice de color MIDI (0-127)

    def __init__(self, parent=None, colors: list[int] | None = None,
                 display: dict[int, str] | None = None) -> None:
        super().__init__(parent)
        self._active_color: int | None = None
        self.buttons: dict[int, QPushButton] = {}
        self._layout = QGridLayout(self)
        self._layout.setSpacing(2)
        self._layout.setContentsMargins(2, 2, 2, 2)
        self.set_colors(colors, display)

    def set_colors(self, colors: list[int] | None = None,
                   display: dict[int, str] | None = None) -> None:
        """Cambia los colores ofrecidos (según el modelo de Launchpad).
        colors=None usa la selección completa; display mapea índice → color
        en pantalla (p. ej. el LED real del Launchpad Mini)."""
        for btn in self.buttons.values():
            self._layout.removeWidget(btn)
            btn.hide()
            btn.deleteLater()
        self.buttons = {}
        self._display = display or LP_COLORS
        cols = 6
        for pos, color_idx in enumerate(colors or CURATED_COLORS):
            row, col = divmod(pos, cols)
            btn = QPushButton()
            btn.setFixedSize(20, 20)
            btn.clicked.connect(lambda _, i=color_idx: self._on_click(i))
            self._layout.addWidget(btn, row, col)
            self.buttons[color_idx] = btn
            self._style(color_idx, selected=False)
        if self._active_color is not None:
            self.set_active_color(self._active_color)

    def _hex(self, index: int) -> str:
        return self._display.get(index, "#000000")

    def _style(self, index: int, selected: bool) -> None:
        if index not in self.buttons:
            return
        border = "2px solid #ffffff" if selected else "1px solid #333"
        self.buttons[index].setStyleSheet(
            f"background-color: {self._hex(index)}; border: {border}; border-radius: 2px;"
        )

    def _on_click(self, index: int) -> None:
        self.set_active_color(index)
        self.color_selected.emit(index)

    def set_active_color(self, index: int) -> None:
        if self._active_color is not None:
            self._style(self._active_color, selected=False)
        self._active_color = index
        self._style(index, selected=True)
