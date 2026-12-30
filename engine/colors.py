"""Colores de LED de los Launchpad.

Los proyectos guardan el color como índice de la paleta RGB de 128 colores
(LP_COLORS). Los modelos sin RGB (Launchpad Mini / S / original) solo tienen
LEDs rojo y verde con 4 niveles cada uno: el índice se traduce al LED más
parecido, así un mismo proyecto funciona en cualquier modelo.
"""
from __future__ import annotations

# Paleta de 128 colores del Launchpad MK2 RGB.
# Índice (velocity 0-127) → hex RGB aproximado según Novation Programmer's Reference
LP_COLORS: dict[int, str] = {
    0: "#000000", 1: "#1C1C1C", 2: "#7C7C7C", 3: "#FCFCFC",
    4: "#FF4E48", 5: "#FE0A00", 6: "#590000", 7: "#190000",
    8: "#FFBC63", 9: "#FF5700", 10: "#591D00", 11: "#271B00",
    12: "#FDFD21", 13: "#FDFD00", 14: "#585800", 15: "#181800",
    16: "#81FD2B", 17: "#40FD00", 18: "#165800", 19: "#132B00",
    20: "#34FD2B", 21: "#00FD00", 22: "#005800", 23: "#001800",
    24: "#33FD46", 25: "#00FD00", 26: "#005800", 27: "#001800",
    28: "#32FD7E", 29: "#00FD3A", 30: "#005814", 31: "#001C0F",
    32: "#2FFCB0", 33: "#00FC6E", 34: "#005831", 35: "#001810",
    36: "#39BEF8", 37: "#00A7F9", 38: "#004051", 39: "#001018",
    40: "#4186F8", 41: "#0050F9", 42: "#001A59", 43: "#000819",
    44: "#4747F8", 45: "#0000F9", 46: "#000058", 47: "#000018",
    48: "#8347F8", 49: "#5000F9", 50: "#1A0059", 51: "#0F0030",
    52: "#FF48FE", 53: "#FF00FE", 54: "#590058", 55: "#190018",
    56: "#FF4E83", 57: "#FF0753", 58: "#59001C", 59: "#220013",
    60: "#FF1500", 61: "#993500", 62: "#795100", 63: "#436400",
    64: "#033900", 65: "#005735", 66: "#00547E", 67: "#0000FE",
    68: "#00454F", 69: "#2500CC", 70: "#7F7F7F", 71: "#202020",
    72: "#FF0A00", 73: "#BAFD00", 74: "#AAED00", 75: "#56FD00",
    76: "#008800", 77: "#00FC7A", 78: "#00A7F9", 79: "#001AFE",
    80: "#3500FF", 81: "#7800FF", 82: "#B4177E", 83: "#412000",
    84: "#FF4A00", 85: "#82E100", 86: "#66FD00", 87: "#00FD00",
    88: "#00FD00", 89: "#45FD61", 90: "#00FCCA", 91: "#5086F9",
    92: "#274DC8", 93: "#847ADE", 94: "#D30CFF", 95: "#FF065A",
    96: "#FF7900", 97: "#E8FF00", 98: "#7BFF00", 99: "#01FF24",
    100: "#3FFF7F", 101: "#35FFAF", 102: "#25E7FF", 103: "#8498FF",
    104: "#7291FF", 105: "#B35AFF", 106: "#EB50FF", 107: "#FF1A70",
    108: "#FF6E22", 109: "#E8FF3A", 110: "#B6FF58", 111: "#5AFF54",
    112: "#6AFF96", 113: "#6AFFC2", 114: "#77E3FF", 115: "#A2C1FF",
    116: "#8C98FF", 117: "#9E73FF", 118: "#FF55FF", 119: "#FF3E7D",
    120: "#FF8547", 121: "#FFD215", 122: "#B4FF3D", 123: "#8FFF49",
    124: "#00FF00", 125: "#19FF5C", 126: "#03D8A7", 127: "#00FFD0",
}


# LEDs del Launchpad Mini: (nombre, rojo 0-3, verde 0-3, hex aproximado)
MINI_LEDS: list[tuple[str, int, int, str]] = [
    ("apagado",          0, 0, "#000000"),
    ("rojo bajo",        1, 0, "#590000"),
    ("rojo",             2, 0, "#B00000"),
    ("rojo intenso",     3, 0, "#FF0000"),
    ("naranja",          3, 1, "#FF5700"),
    ("ámbar",            3, 3, "#FFBC63"),
    ("ámbar bajo",       1, 1, "#591D00"),
    ("amarillo",         2, 3, "#FDFD00"),
    ("lima",             1, 3, "#81FD2B"),
    ("verde bajo",       0, 1, "#005800"),
    ("verde",            0, 2, "#008800"),
    ("verde intenso",    0, 3, "#00FD00"),
]

# Flags del byte de velocity del Launchpad Mini
MINI_FLAG_NORMAL = 0x0C  # copy + clear: fijo en ambos buffers
MINI_FLAG_FLASH = 0x08   # solo clear: se enciende en un buffer → titila


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _distance(a: str, b: str) -> int:
    (r1, g1, b1), (r2, g2, b2) = _rgb(a), _rgb(b)
    return (r1 - r2) ** 2 + (g1 - g2) ** 2 + (b1 - b2) ** 2


def nearest_mini_led(color_index: int) -> tuple[int, int]:
    """(rojo, verde) del LED del Mini más parecido al índice RGB."""
    if color_index == 0:
        return 0, 0
    target = LP_COLORS.get(color_index, "#000000")
    _, red, green, _ = min(
        MINI_LEDS[1:], key=lambda led: _distance(led[3], target)
    )
    return red, green


def mini_velocity(color_index: int, flags: int = MINI_FLAG_NORMAL) -> int:
    red, green = nearest_mini_led(color_index)
    return (green << 4) | red | flags


def mini_palette_indices() -> list[int]:
    """Un índice RGB por cada LED del Mini, para mostrar en el selector:
    el que mejor representa a ese LED y que vuelve a traducirse a él."""
    indices: list[int] = []
    for _, red, green, hex_color in MINI_LEDS:
        if (red, green) == (0, 0):
            indices.append(0)
            continue
        candidates = [
            i for i in LP_COLORS
            if i != 0 and nearest_mini_led(i) == (red, green) and i not in indices
        ]
        indices.append(min(candidates, key=lambda i: _distance(LP_COLORS[i], hex_color)))
    return indices
