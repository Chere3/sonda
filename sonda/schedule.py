"""Agente de launchd que ejecuta el ciclo semanal.

Se usa StartCalendarInterval en vez de un intervalo fijo porque launchd, si el Mac estaba
dormido a la hora prevista, lanza el trabajo en cuanto despierta. Con un intervalo se
perderia la semana.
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


def install(weekday: int = 1, hour: int = 9, minute: int = 0) -> str:
    """weekday: 0=domingo, 1=lunes ... 6=sabado (convencion de launchd)."""
    ensure_dirs()
    LOGS.mkdir(parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)

    plist = {
        "Label": LABEL,
        "ProgramArguments": [_binary(), "run-week"],
        "StartCalendarInterval": {"Weekday": weekday, "Hour": hour, "Minute": minute},
        "StandardOutPath": str(LOGS / "sonda.log"),
        "StandardErrorPath": str(LOGS / "sonda.err.log"),
        "RunAtLoad": False,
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
