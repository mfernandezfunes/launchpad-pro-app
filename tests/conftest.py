import sys
from unittest.mock import MagicMock

import pytest

# En entornos sin servidor de audio (p. ej. runners de CI), importar
# sounddevice falla al inicializar PortAudio. Los tests mockean `sd` igual,
# así que se reemplaza el módulo por un stub para poder importar el código.
try:
    import sounddevice  # noqa: F401
except Exception:  # OSError / PortAudioError
    sys.modules["sounddevice"] = MagicMock(name="sounddevice")

from PyQt6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app
