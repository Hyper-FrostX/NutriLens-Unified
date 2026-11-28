"""Portable application paths shared by setup and startup."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABEL = ROOT / "backend"
FOOD = ROOT / "food"
FRONTEND = ROOT / "frontend"


def project_path(value):
    return (ROOT / Path(value).expanduser()).resolve()


def python_executable(role):
    override = os.environ.get(f"LABELLENS_{role.upper()}_PYTHON")
    if override:
        return project_path(override)
    directory = ROOT / ".runtime" / role
    return directory / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def local_caches(directory):
    directory.mkdir(parents=True, exist_ok=True)
    environment = dict(os.environ)
    for variable, name in {
        "PIP_CACHE_DIR": "pip", "npm_config_cache": "npm", "XDG_CACHE_HOME": "xdg",
        "TORCH_HOME": "torch", "MPLCONFIGDIR": "matplotlib", "TEMP": "tmp",
        "TMP": "tmp", "TMPDIR": "tmp",
    }.items():
        path = directory / name
        path.mkdir(exist_ok=True)
        environment[variable] = str(path)
    return environment
