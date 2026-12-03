from __future__ import annotations
import logging
import threading
from collections import OrderedDict
from typing import Callable, Optional

import numpy as np
import sounddevice as sd
import soundfile as sf

logger = logging.getLogger(__name__)

# Cantidad máxima de archivos decodificados que se mantienen en memoria
CACHE_SIZE = 64


class _Voice:
    """Una reproducción activa de un pad, con su propio stream de salida.

    Cada pad usa un stream independiente para permitir polifonía: disparar
    un pad no corta el audio de los demás (sd.play/sd.stop son globales).
    """

    def __init__(
        self,
        data: np.ndarray,
        samplerate: int,
        loop: bool,
        device: Optional[str],
        on_finished: Callable[["_Voice"], None],
    ) -> None:
        self._data = data
        self._loop = loop
        self._pos = 0
        self._on_finished = on_finished
        self._finished_once = threading.Event()
        # True cuando la voz se reemplaza por otra del mismo pad (re-disparo)
        self.superseded = False
        self.stream = sd.OutputStream(
            samplerate=samplerate,
            channels=data.shape[1],
            dtype="float32",
            device=device or None,
            callback=self._callback,
            finished_callback=self._finished,
        )

    def start(self) -> None:
        self.stream.start()

    def stop(self) -> None:
        try:
            self.stream.abort()
        except Exception:  # pragma: no cover - el stream ya puede estar cerrado
            pass

    def _callback(self, outdata, frames, time_info, status) -> None:
        data = self._data
        total = len(data)
        written = 0
        while written < frames:
            if self._pos >= total:
                if self._loop and total > 0:
                    self._pos = 0
                else:
                    outdata[written:] = 0
                    raise sd.CallbackStop
            n = min(frames - written, total - self._pos)
            outdata[written:written + n] = data[self._pos:self._pos + n]
            self._pos += n
            written += n

    def _finished(self) -> None:
        if self._finished_once.is_set():
            return
        self._finished_once.set()
        # No se cierra el stream dentro de su propio callback (PortAudio puede
        # bloquearse); se cierra en un hilo aparte.
        threading.Thread(target=self._close, daemon=True).start()
        self._on_finished(self)

    def _close(self) -> None:
        try:
            self.stream.close()
        except Exception:  # pragma: no cover
            pass


class AudioEngine:
    def __init__(self) -> None:
        self._voices: dict[int, _Voice] = {}
        self._lock = threading.RLock()
        self._cache: OrderedDict[str, tuple[np.ndarray, int]] = OrderedDict()

    def _load(self, audio_file: str) -> tuple[np.ndarray, int]:
        with self._lock:
            cached = self._cache.get(audio_file)
            if cached is not None:
                self._cache.move_to_end(audio_file)
                return cached
        data, samplerate = sf.read(audio_file, dtype="float32", always_2d=True)
        with self._lock:
            self._cache[audio_file] = (data, samplerate)
            while len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
        return data, samplerate

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def play(
        self,
        audio_file: str,
        volume: float,
        mode: str,
        pad_id: int,
        on_complete: Optional[Callable[[int], None]],
        device: Optional[str] = None,
    ) -> bool:
        """Reproduce audio para un pad. mode: 'oneshot' | 'loop' | 'toggle'.

        En modo 'toggle' y 'loop', presionar de nuevo un pad que está sonando
        lo detiene. En 'oneshot' lo reinicia desde el principio.
        Devuelve True si comenzó a reproducir.

        on_complete(pad_id) se invoca desde un hilo de audio cuando la voz
        termina (o es detenida); el llamador debe derivarlo al hilo de UI.
        """
        if mode in ("toggle", "loop") and self.is_playing(pad_id):
            self.stop(pad_id)
            return False

        with self._lock:
            old = self._voices.pop(pad_id, None)
        if old:
            old.superseded = True
            old.stop()
        try:
            data, samplerate = self._load(audio_file)
        except FileNotFoundError:
            logger.warning("Archivo de audio no encontrado: %s", audio_file)
            return False
        except Exception as e:
            logger.error("Error leyendo %s: %s", audio_file, e)
            return False

        data = data * float(max(0.0, min(1.0, volume)))

        def finished(voice: _Voice) -> None:
            with self._lock:
                # Solo quitar la entrada si sigue siendo esta voz: evita que una
                # voz vieja que termina borre a la nueva del mismo pad.
                if self._voices.get(pad_id) is voice:
                    del self._voices[pad_id]
            # Si la voz fue reemplazada (re-disparo), no avisar: si no, se
            # apagaría el parpadeo LED de la reproducción nueva.
            if not voice.superseded and on_complete:
                try:
                    on_complete(pad_id)
                except Exception:
                    logger.exception("Error en on_complete del pad %s", pad_id)

        try:
            voice = _Voice(data, samplerate, mode == "loop", device, finished)
            with self._lock:
                self._voices[pad_id] = voice
            voice.start()
        except Exception as e:
            with self._lock:
                self._voices.pop(pad_id, None)
            logger.error("Error reproduciendo %s: %s", audio_file, e)
            return False
        return True

    def stop(self, pad_id: int) -> None:
        with self._lock:
            voice = self._voices.pop(pad_id, None)
        if voice:
            voice.stop()

    def stop_all(self) -> None:
        with self._lock:
            voices = list(self._voices.values())
            self._voices.clear()
        for voice in voices:
            voice.stop()

    def is_playing(self, pad_id: int) -> bool:
        with self._lock:
            return pad_id in self._voices
