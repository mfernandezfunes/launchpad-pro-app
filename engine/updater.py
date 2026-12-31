"""Comprobación e instalación de actualizaciones desde GitHub Releases.

Flujo:
1. check_for_update() consulta el último release del repositorio y busca
   el zip de la plataforma actual entre sus assets.
2. download() baja el zip (verificando el SHA-256 si GitHub lo informa).
3. extract() lo descomprime y devuelve la app nueva (.app o .exe).
4. launch_replacer() escribe y lanza un script que espera a que la app
   actual se cierre, reemplaza la instalación y abre la versión nueva.
   La app tiene que cerrarse justo después (un ejecutable en uso no se
   puede reemplazar).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger(__name__)

REPO = "mfernandezfunes/launchpad-pro-app"
RELEASES_URL = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
RELEASES_PAGE_URL = f"https://github.com/{REPO}/releases"
USER_AGENT = "launchpad-sampler-updater"

# Fragmento del nombre del asset por plataforma
ASSET_MARKERS = {"darwin": "macOS", "win32": "Windows"}
# Nombre de la app dentro del zip
APP_NAMES = {"darwin": "Launchpad Sampler.app", "win32": "Launchpad Sampler.exe"}


class UpdateError(Exception):
    """Error mostrable al usuario."""


@dataclass
class UpdateInfo:
    version: str          # "1.3.0"
    tag: str              # "v1.3.0"
    notes: str
    html_url: str
    asset_name: str
    asset_url: str
    asset_size: int
    sha256: Optional[str] = None


# ── Versiones ──────────────────────────────────────────────────────────

def parse_version(text: str) -> tuple[int, ...]:
    """'v1.2.10' → (1, 2, 10). Ignora sufijos como '-beta'."""
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", text or "")
    if not m:
        raise ValueError(f"Versión inválida: {text!r}")
    parts = [int(p) for p in m.group(1).split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer(candidate: str, current: str) -> bool:
    return parse_version(candidate) > parse_version(current)


# ── Red ────────────────────────────────────────────────────────────────

def _ssl_context() -> ssl.SSLContext:
    # Si el usuario definió SSL_CERT_FILE (p. ej. proxy corporativo), se
    # respeta. Si no, en apps empaquetadas con PyInstaller los certificados
    # del sistema no siempre se encuentran: se usa el bundle de certifi.
    if os.environ.get("SSL_CERT_FILE"):
        return ssl.create_default_context()
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _open(url: str, timeout: float, accept: str):
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": accept}
    )
    return urllib.request.urlopen(req, timeout=timeout, context=_ssl_context())


def pick_newest_release(releases: list[dict]) -> Optional[dict]:
    """El release publicado de versión más alta.

    No se usa /releases/latest: GitHub puede marcar como "latest" un
    release viejo si se lo vuelve a publicar (p. ej. al relanzar su build),
    y la app creería que no hay versiones nuevas.
    """
    best, best_version = None, None
    for rel in releases:
        if rel.get("draft") or rel.get("prerelease"):
            continue
        try:
            version = parse_version(rel.get("tag_name", ""))
        except ValueError:
            continue
        if best_version is None or version > best_version:
            best, best_version = rel, version
    return best


def fetch_latest_release(timeout: float = 10.0) -> dict:
    try:
        with _open(RELEASES_URL, timeout, "application/vnd.github+json") as resp:
            releases = json.loads(resp.read().decode("utf-8"))
        newest = pick_newest_release(releases if isinstance(releases, list) else [])
        if newest is None:
            raise UpdateError("No hay releases publicados todavía.")
        return newest
    except UpdateError:
        raise
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError("No hay releases publicados todavía.") from e
        if e.code == 403:
            raise UpdateError(
                "GitHub limitó las consultas momentáneamente. Probá más tarde."
            ) from e
        raise UpdateError(f"GitHub respondió con error {e.code}.") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise UpdateError(
            "No se pudo conectar con GitHub. Revisá la conexión a internet."
        ) from e


def find_asset(release: dict, platform: str = sys.platform) -> Optional[dict]:
    marker = ASSET_MARKERS.get(platform)
    if not marker:
        return None
    for asset in release.get("assets", []):
        name = asset.get("name", "")
        if marker.lower() in name.lower() and name.lower().endswith(".zip"):
            return asset
    return None


def check_for_update(
    current_version: str,
    platform: str = sys.platform,
    timeout: float = 10.0,
) -> Optional[UpdateInfo]:
    """Devuelve UpdateInfo si hay una versión más nueva con zip para esta
    plataforma; None si ya está actualizada."""
    release = fetch_latest_release(timeout)
    if release.get("draft") or release.get("prerelease"):
        return None
    tag = release.get("tag_name", "")
    try:
        if not is_newer(tag, current_version):
            return None
    except ValueError:
        logger.warning("Tag de release no reconocido: %s", tag)
        return None
    asset = find_asset(release, platform)
    if asset is None:
        raise UpdateError(
            f"La versión {tag} no tiene un paquete para este sistema operativo."
        )
    digest = asset.get("digest") or ""
    sha256 = digest.split(":", 1)[1] if digest.startswith("sha256:") else None
    return UpdateInfo(
        version=".".join(str(p) for p in parse_version(tag)),
        tag=tag,
        notes=release.get("body") or "",
        html_url=release.get("html_url") or RELEASES_PAGE_URL,
        asset_name=asset["name"],
        asset_url=asset["browser_download_url"],
        asset_size=int(asset.get("size") or 0),
        sha256=sha256,
    )


def download(
    info: UpdateInfo,
    dest_dir: Path,
    progress: Optional[Callable[[int, int], None]] = None,
    cancel: Optional[threading.Event] = None,
    timeout: float = 30.0,
) -> Path:
    """Descarga el zip a dest_dir. progress(bajados, total)."""
    dest = Path(dest_dir) / info.asset_name
    hasher = hashlib.sha256()
    done = 0
    try:
        with _open(info.asset_url, timeout, "application/octet-stream") as resp, \
                open(dest, "wb") as f:
            total = int(resp.headers.get("Content-Length") or info.asset_size or 0)
            while True:
                if cancel is not None and cancel.is_set():
                    raise UpdateError("Descarga cancelada.")
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                hasher.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except UpdateError:
        dest.unlink(missing_ok=True)
        raise
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        dest.unlink(missing_ok=True)
        raise UpdateError("Falló la descarga de la actualización.") from e

    if info.asset_size and done != info.asset_size:
        dest.unlink(missing_ok=True)
        raise UpdateError("La descarga quedó incompleta.")
    if info.sha256 and hasher.hexdigest().lower() != info.sha256.lower():
        dest.unlink(missing_ok=True)
        raise UpdateError("El archivo descargado no coincide con el publicado (SHA-256).")
    return dest


# ── Instalación ────────────────────────────────────────────────────────

def installed_app_path(platform: str = sys.platform) -> Optional[Path]:
    """Ruta de la app instalada (.app o .exe), o None si se ejecuta desde
    el código fuente (no empaquetada)."""
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve()
    if platform == "darwin":
        # .../Launchpad Sampler.app/Contents/MacOS/Launchpad Sampler
        for parent in exe.parents:
            if parent.suffix == ".app":
                if is_translocated(parent):
                    # Gatekeeper la ejecuta desde una copia de solo lectura:
                    # hay que reemplazar la original (p. ej. en Descargas)
                    return translocation_original(parent) or parent
                return parent
        return None
    if platform == "win32":
        return exe
    return None


def is_translocated(app_path: Path) -> bool:
    """True si macOS ejecuta la app desde una copia temporal de solo lectura
    ("App Translocation"): pasa con apps sin firmar abiertas desde la
    carpeta donde se descomprimieron (Descargas), sin moverlas antes."""
    return "AppTranslocation" in Path(app_path).parts


def translocation_original(app_path: Path) -> Optional[Path]:
    """Ruta real de una app translocada, o None si no se puede averiguar.

    Usa SecTranslocateCreateOriginalPathForURL (Security.framework,
    macOS 10.12+), la misma función que usan otros actualizadores."""
    if sys.platform != "darwin":
        return None
    try:
        import ctypes
        cf = ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        sec = ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/Security.framework/Security")
        cf.CFURLCreateFromFileSystemRepresentation.restype = ctypes.c_void_p
        cf.CFURLCreateFromFileSystemRepresentation.argtypes = [
            ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_bool]
        cf.CFURLGetFileSystemRepresentation.restype = ctypes.c_bool
        cf.CFURLGetFileSystemRepresentation.argtypes = [
            ctypes.c_void_p, ctypes.c_bool, ctypes.c_char_p, ctypes.c_long]
        cf.CFRelease.argtypes = [ctypes.c_void_p]
        fn = sec.SecTranslocateCreateOriginalPathForURL
        fn.restype = ctypes.c_void_p
        fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p]

        raw = os.fsencode(str(app_path))
        url = cf.CFURLCreateFromFileSystemRepresentation(None, raw, len(raw), True)
        if not url:
            return None
        try:
            original = fn(url, None)
        finally:
            cf.CFRelease(url)
        if not original:
            return None
        try:
            buf = ctypes.create_string_buffer(4096)
            if not cf.CFURLGetFileSystemRepresentation(original, True, buf, len(buf)):
                return None
        finally:
            cf.CFRelease(original)
        path = Path(os.fsdecode(buf.value))
        if is_translocated(path) or not path.exists():
            return None
        return path
    except Exception as e:  # SPI no disponible o cambió
        logger.warning("No se pudo resolver la ruta original de la app: %s", e)
        return None


def can_replace(app_path: Path) -> bool:
    """True si se puede escribir en la carpeta de la app instalada.

    En Windows os.access() no consulta los permisos reales (ACL) y diría
    que sí en "Program Files": se prueba creando un archivo de verdad.
    """
    if is_translocated(app_path):
        return False
    parent = Path(app_path).parent
    try:
        with tempfile.TemporaryFile(dir=parent):
            pass
    except OSError:
        return False
    return not app_path.exists() or os.access(app_path, os.W_OK)


def processes_to_wait() -> list[int]:
    """PIDs que mantienen bloqueada la app instalada.

    Una app PyInstaller "onefile" corre en dos procesos: el lanzador (que
    tiene abierto el .exe) y el intérprete. Hay que esperar a ambos.
    """
    pids = [os.getpid()]
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        if Path(meipass).resolve() != Path(sys.executable).resolve().parent:
            ppid = os.getppid()
            if ppid > 1:
                pids.append(ppid)
    return pids


def _safe_extract_zip(zip_path: Path, dest: Path) -> None:
    dest = dest.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.infolist():
            target = (dest / member.filename).resolve()
            if dest != target and dest not in target.parents:
                raise UpdateError("El paquete descargado contiene rutas inválidas.")
        zf.extractall(dest)


def extract(zip_path: Path, dest_dir: Path, platform: str = sys.platform) -> Path:
    """Descomprime el zip y devuelve la ruta de la app nueva."""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    try:
        if platform == "darwin":
            # ditto conserva permisos de ejecución y symlinks del bundle
            # (zipfile de Python los pierde).
            subprocess.run(
                ["/usr/bin/ditto", "-x", "-k", str(zip_path), str(dest_dir)],
                check=True, capture_output=True,
            )
        else:
            _safe_extract_zip(zip_path, dest_dir)
    except subprocess.CalledProcessError as e:
        raise UpdateError("No se pudo descomprimir la actualización.") from e
    except zipfile.BadZipFile as e:
        raise UpdateError("El archivo descargado está dañado.") from e

    expected = APP_NAMES.get(platform)
    candidates = [dest_dir / expected] if expected else []
    suffix = ".app" if platform == "darwin" else ".exe"
    candidates += sorted(dest_dir.rglob(f"*{suffix}"))
    for c in candidates:
        if c.exists():
            return c
    raise UpdateError("No se encontró la aplicación dentro del paquete.")


def build_replace_script(
    new_app: Path,
    installed: Path,
    pids: list[int],
    platform: str = sys.platform,
    work_dir: Optional[Path] = None,
    log_path: Optional[Path] = None,
    retry_seconds: int = 180,
) -> tuple[str, str]:
    """Devuelve (contenido, extensión) del script que espera a que la app
    se cierre, reemplaza la instalación (con respaldo y vuelta atrás si
    falla), borra los temporales y abre la app."""
    backup = installed.with_name(installed.name + ".old")
    if platform == "darwin":
        def q(p) -> str:
            return "'" + str(p).replace("'", "'\\''") + "'"
        waits = "\n".join(
            f"for i in $(seq 1 120); do kill -0 {pid} 2>/dev/null || break; sleep 0.5; done"
            for pid in pids
        )
        cleanup_work = f"rm -rf {q(work_dir)}\n" if work_dir else ""
        content = f"""#!/bin/bash
# Reemplazo de Launchpad Sampler (generado por la app)
NEW={q(new_app)}
DEST={q(installed)}
BAK={q(backup)}
{waits}
rm -rf "$BAK"
if mv "$DEST" "$BAK" && mv "$NEW" "$DEST"; then
  xattr -dr com.apple.quarantine "$DEST" 2>/dev/null
  rm -rf "$BAK"
else
  [ -e "$BAK" ] && [ ! -e "$DEST" ] && mv "$BAK" "$DEST"
fi
{cleanup_work}open "$DEST"
rm -f -- "$0"
"""
        return content, ".sh"
    if platform == "win32":
        def q(p) -> str:
            return "'" + str(p).replace("'", "''") + "'"
        waits = "\n".join(
            f"Wait-Process -Id {pid} -Timeout 60 -ErrorAction SilentlyContinue"
            for pid in pids
        )
        # Si falla, la versión descargada queda en work_dir para copiarla a mano
        cleanup_work = (
            f"  Remove-Item -LiteralPath {q(work_dir)} -Recurse -Force "
            "-ErrorAction SilentlyContinue\n" if work_dir else ""
        )
        log = log_path or Path(tempfile.gettempdir()) / "lp-sampler-update.log"
        content = f"""# Reemplazo de Launchpad Sampler (generado por la app)
$ErrorActionPreference = 'Stop'
$new = {q(new_app)}
$dest = {q(installed)}
$bak = {q(backup)}
$stage = $dest + '.new'
$log = {q(log)}
function Log($msg) {{
  try {{ Add-Content -LiteralPath $log -Encoding UTF8 -Value ((Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + ' ' + $msg) }} catch {{}}
}}
Log "Actualizando $dest"
{waits}
$ok = $false
$last = ''
# El .exe puede quedar bloqueado un buen rato: el lanzador, o un antivirus
# que lo analiza (AVG/Avast CyberCapture tarda minutos)
$deadline = (Get-Date).AddSeconds({int(retry_seconds)})
while (-not $ok) {{
  try {{
    # Si un intento anterior dejó la app solo en el respaldo, restaurarla
    # antes de nada (nunca borrar el respaldo sin app instalada).
    if (-not (Test-Path -LiteralPath $dest) -and (Test-Path -LiteralPath $bak)) {{
      Move-Item -LiteralPath $bak -Destination $dest -Force
    }}
    # Copiar (no mover) al lado de la instalación: leer un archivo que el
    # antivirus está analizando suele estar permitido; moverlo, no.
    Copy-Item -LiteralPath $new -Destination $stage -Force
    if (Test-Path -LiteralPath $bak) {{
      try {{ Remove-Item -LiteralPath $bak -Force }}
      catch {{ $bak = $dest + '.old-' + (Get-Date).Ticks }}  # respaldo viejo trabado
    }}
    Move-Item -LiteralPath $dest -Destination $bak -Force
    try {{
      Move-Item -LiteralPath $stage -Destination $dest -Force
      $ok = $true
    }} catch {{
      Move-Item -LiteralPath $bak -Destination $dest -Force
      throw
    }}
  }} catch {{
    if ($_.Exception.Message -ne $last) {{
      $last = $_.Exception.Message
      Log "Reintentando: $last"
    }}
    if ((Get-Date) -ge $deadline) {{ break }}
    Start-Sleep -Milliseconds 1000
  }}
}}
if ($ok) {{
  Remove-Item -LiteralPath $bak -Force -ErrorAction SilentlyContinue
  Log 'Reemplazo terminado'
{cleanup_work}}} else {{
  Remove-Item -LiteralPath $stage -Force -ErrorAction SilentlyContinue
  Log "ERROR: no se pudo reemplazar: $last"
}}
try {{ Start-Process -FilePath $dest }} catch {{ Log "ERROR: no se pudo abrir la app: $($_.Exception.Message)" }}
Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
"""
        return content, ".ps1"
    raise UpdateError("Actualización automática no disponible en este sistema.")


# Flags de CreateProcess (Windows)
_DETACHED_PROCESS = 0x00000008
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000
_CREATE_NO_WINDOW = 0x08000000


def state_dir() -> Path:
    """Carpeta fija (no se borra al terminar) para el registro y el aviso de
    la última actualización."""
    return Path(tempfile.gettempdir()) / "lp-sampler-state"


PENDING_FILE = "pending-update.json"
LOG_FILE = "update.log"


@dataclass
class UpdateResult:
    """Cómo terminó la última actualización (se revisa al volver a abrir)."""
    ok: bool
    version: str                 # la versión que se quiso instalar
    new_app: Optional[Path]      # la versión descargada, si quedó (al fallar)
    error: str                   # último error del registro, si hubo


def record_pending(version: str, installed: Path, new_app: Path,
                   base: Optional[Path] = None) -> Path:
    """Guarda qué se está instalando, para avisar al volver a abrir si el
    reemplazo no funcionó. Devuelve la ruta del registro del script."""
    base = base or state_dir()
    base.mkdir(parents=True, exist_ok=True)
    log = base / LOG_FILE
    log.unlink(missing_ok=True)
    (base / PENDING_FILE).write_text(json.dumps({
        "version": version, "installed": str(installed), "new_app": str(new_app),
    }), encoding="utf-8")
    return log


def take_update_result(current_version: str, installed: Optional[Path],
                       base: Optional[Path] = None) -> Optional[UpdateResult]:
    """Si hubo una actualización pendiente para esta instalación, dice cómo
    terminó (y olvida el aviso). None si no había ninguna."""
    base = base or state_dir()
    pending = base / PENDING_FILE
    try:
        data = json.loads(pending.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    finally:
        pending.unlink(missing_ok=True)
    if installed is None or not isinstance(data, dict):
        return None
    try:
        same = Path(data.get("installed", "")).resolve() == installed.resolve()
    except OSError:
        same = False
    if not same:
        return None
    version = str(data.get("version", ""))
    ok = parse_version(current_version) >= parse_version(version)
    error = ""
    try:
        lines = (base / LOG_FILE).read_text(encoding="utf-8-sig").splitlines()
        errors = [l.split("ERROR: ", 1)[1] for l in lines if "ERROR: " in l]
        retries = [l.split("Reintentando: ", 1)[1] for l in lines if "Reintentando: " in l]
        error = (errors or retries or [""])[-1].strip()
    except OSError:
        pass
    new_app = Path(data["new_app"]) if data.get("new_app") else None
    if ok or (new_app is not None and not new_app.exists()):
        new_app = None
    return UpdateResult(ok=ok, version=version, new_app=new_app, error=error)


def launch_replacer(
    new_app: Path,
    installed: Path,
    platform: str = sys.platform,
    work_dir: Optional[Path] = None,
    log_path: Optional[Path] = None,
) -> None:
    """Lanza el script de reemplazo en segundo plano. Después de llamarla,
    la app debe cerrarse."""
    content, ext = build_replace_script(
        new_app, installed, processes_to_wait(), platform, work_dir,
        log_path=log_path,
    )
    fd, script_path = tempfile.mkstemp(prefix="lp-sampler-update-", suffix=ext)
    # utf-8-sig: Windows PowerShell 5.1 lee como ANSI los .ps1 sin BOM y
    # rompería rutas con acentos o ñ.
    encoding = "utf-8-sig" if platform == "win32" else "utf-8"
    with os.fdopen(fd, "w", encoding=encoding) as f:
        f.write(content)
    if platform == "darwin":
        os.chmod(script_path, 0o755)
        subprocess.Popen(
            ["/bin/bash", script_path],
            start_new_session=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    elif platform == "win32":
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
               "-WindowStyle", "Hidden", "-File", script_path]
        base = _DETACHED_PROCESS | _CREATE_NEW_PROCESS_GROUP | _CREATE_NO_WINDOW
        try:
            # Salir del "job" del lanzador de PyInstaller para que el script
            # no muera junto con la app.
            subprocess.Popen(cmd, creationflags=base | _CREATE_BREAKAWAY_FROM_JOB,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            subprocess.Popen(cmd, creationflags=base,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def make_work_dir() -> Path:
    return Path(tempfile.mkdtemp(prefix="lp-sampler-update-"))


def cleanup(path: Optional[Path]) -> None:
    if path:
        shutil.rmtree(path, ignore_errors=True)
