"""Install LabelLens dependencies, verify models and build the frontend."""

import argparse
import os
import platform
import shutil
import subprocess
import sys

from common import (
    FOOD,
    FRONTEND,
    LABEL,
    ROOT,
    local_caches,
    project_path,
    python_executable,
)


def run(args, *, env, cwd=ROOT):
    subprocess.run(args, cwd=cwd, env=env, check=True)


def ensure_env(role, env):
    python = python_executable(role)
    if not python.is_file():
        run([sys.executable, "-m", "venv", ROOT / ".runtime" / role], env=env)
    return python


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--torch", choices=("cpu", "cuda"), default="cpu",
                        help="Windows wheel variant. macOS wheels support CPU and eligible MPS devices.")
    parser.add_argument("--models", help="Use an alternate local copy of the matching inference archive.")
    parser.add_argument("--label-ocr-models", action="store_true",
                        help="Install the optional CPU PP-OCRv5 detector and recognizer for Label Scanning.")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 14):
        parser.error("Use Python 3.14.")
    if sys.platform not in ("win32", "darwin"):
        parser.error("This installer supports Windows and macOS.")
    if sys.platform == "darwin" and (platform.machine() != "arm64" or args.torch == "cuda"):
        parser.error("Use native Apple Silicon Python. CUDA wheels are available on Windows.")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        parser.error("Install Node.js 24 LTS and put npm on PATH.")

    env = local_caches(ROOT / ".work" / "downloads")
    food_dir = FOOD / "backend"
    verify = [sys.executable, food_dir / "tools/verify_model_integrity.py"]
    model_args = ["--install", project_path(args.models)] if args.models else ["--install-bundled"]
    run([*verify, *model_args], env=env)
    label_python = ensure_env("label", env)
    food_python = ensure_env("food", env)
    run([label_python, "-m", "pip", "install", "-r", LABEL / "requirements.txt"], env=env)
    if args.label_ocr_models:
        run([label_python, "-m", "pip", "install", "-r", LABEL / "requirements-ppocr.txt"], env=env)
        run([label_python, ROOT / "runtime" / "install_label_ocr.py"], env=env)
    if sys.platform == "darwin":
        run([food_python, "-m", "pip", "install", "-r", food_dir / "requirements-macos.txt"], env=env)
    else:
        run([food_python, "-m", "pip", "install", "-r", food_dir / f"requirements-windows-{args.torch}.txt"], env=env)
        run([food_python, "-m", "pip", "install", "-r", food_dir / "requirements-release.txt"], env=env)
    run([npm, "ci", "--no-audit", "--no-fund"], env=env, cwd=FRONTEND)
    run([npm, "run", "build"], env=env, cwd=FRONTEND)
    print("Setup complete. Use the startup script to launch LabelLens.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Setup failed: {error}") from error
