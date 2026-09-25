"""Agente de launchd que ejecuta el ciclo semanal.

Corre los viernes porque es el dia de lanzamientos de la industria (los "New Music Friday"
desde 2015): el genero nuevo llega junto con la musica nueva.

Se usa StartCalendarInterval en vez de un intervalo fijo porque launchd, si el Mac estaba
dormido a la hora prevista, lanza el trabajo en cuanto despierta. Con un intervalo se
perderia la semana. Si estaba apagado, launchd no recupera el disparo: por eso RunAtLoad
corre el ciclo en cada inicio de sesion (es idempotente) y la app lo intenta al abrirse.
"""
from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

from .config import HOME, ensure_dirs

LABEL = "com.diego.sonda"
PLIST = Path("~/Library/LaunchAgents").expanduser() / f"{LABEL}.plist"
LOGS = HOME / "logs"


def _binary() -> str:
    """La ruta al ejecutable `sonda` del entorno actual."""
    candidate = Path(sys.executable).parent / "sonda"
    return str(candidate if candidate.exists() else Path(sys.argv[0]).resolve())


def install(weekday: int = 5, hour: int = 9, minute: int = 0, retries: bool = True) -> str:
    """weekday: 0=domingo, 1=lunes ... 6=sabado (convencion de launchd).

    Con `retries` se programan dos disparos extra (esa misma tarde y el dia siguiente).
    Ojo: la semana de `weekly` empieza en viernes, asi que con weekday=4 (jueves) el
    reintento del dia siguiente caeria en otra semana y elegiria un segundo genero.
    El proyecto vive en un disco externo: si no esta montado a la hora prevista, el
    ejecutable no existe y la semana se perderia. `run-week` es idempotente -- si la
    semana ya tiene genero no hace nada --, asi que disparar de mas es gratis.
    """
    ensure_dirs()
    LOGS.mkdir(parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)

    intervals = [{"Weekday": weekday, "Hour": hour, "Minute": minute}]
    if retries:
        intervals.append({"Weekday": weekday, "Hour": 19, "Minute": 0})
        intervals.append({"Weekday": (weekday + 1) % 7, "Hour": 13, "Minute": 0})

    plist = {
        "Label": LABEL,
        "ProgramArguments": [_binary(), "run-week"],
        "StartCalendarInterval": intervals,
        "StandardOutPath": str(LOGS / "sonda.log"),
        "StandardErrorPath": str(LOGS / "sonda.err.log"),
        "RunAtLoad": True,
        "EnvironmentVariables": {"PATH": os.environ.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin")},
    }
    with PLIST.open("wb") as fh:
        plistlib.dump(plist, fh)

    uid = os.getuid()
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], capture_output=True)
    r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(PLIST)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"launchctl bootstrap falló: {r.stderr.strip()}")
    return str(PLIST)


def uninstall() -> bool:
    uid = os.getuid()
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], capture_output=True)
    if PLIST.exists():
        PLIST.unlink()
        return True
    return False


def status() -> dict:
    uid = os.getuid()
    r = subprocess.run(["launchctl", "print", f"gui/{uid}/{LABEL}"],
                       capture_output=True, text=True)
    info: dict = {"plist": str(PLIST), "instalado": PLIST.exists(), "cargado": r.returncode == 0}
    if PLIST.exists():
        with PLIST.open("rb") as fh:
            info["horario"] = plistlib.load(fh).get("StartCalendarInterval")
    return info
