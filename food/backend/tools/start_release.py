"""Run an isolated, offline NutriAI review instance on loopback."""

import argparse
import hashlib
import os
from pathlib import Path
import secrets
import socket
import sys
import threading

from verify_model_integrity import BACKEND, MANIFEST, MODEL_DIR, verify


def configure(profile, device, state_directory=None, *, model_dir=MODEL_DIR,
              manifest=MANIFEST, serve_frontend=True, detector_weights=None,
              detector_sha256=None):
    models = verify(model_dir, manifest)
    project = BACKEND.parent
    for asset in ("frontend/index.html", "frontend/src/main.js", "frontend/src/styles/base.css",
                  "frontend/samples/thali.jpg", "backend/nutrition.py"):
        if not (project / asset).is_file():
            raise ValueError(f"Missing runtime asset: {asset}")
    state = state_directory.resolve() if state_directory else project / "release-state"
    state.mkdir(parents=True, exist_ok=True)
    key = state / "jwt.key"
    try:
        with key.open("x", encoding="utf-8") as stream:
            stream.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    classifier = "original-classifier" if profile in ("original", "rollback") else "expanded-classifier"
    detector = "generic-detector" if profile == "rollback" else "food-region-detector"
    detector_path = models[detector]
    if profile == "pilot-experimental":
        if detector_weights is None or not detector_sha256:
            raise ValueError("The pilot-experimental profile requires detector weights and their expected SHA-256.")
        detector_path = Path(detector_weights).resolve()
        if not detector_path.is_file():
            raise ValueError(f"Experimental detector checkpoint is missing: {detector_path}")
        digest = hashlib.sha256(detector_path.read_bytes()).hexdigest()
        if digest != detector_sha256.strip().lower():
            raise ValueError("Experimental detector checkpoint SHA-256 does not match the supplied value.")
    elif detector_weights is not None or detector_sha256 is not None:
        raise ValueError("Experimental detector arguments require --profile pilot-experimental.")
    os.environ.update(
        NUTRIAI_DEVICE=device, PYTORCH_ENABLE_MPS_FALLBACK="1",
        CLASSIFIER_CHECKPOINT=str(models[classifier]), CLASSIFIER_URL="",
        CLASSIFIER_ENGINE="efficientnet", YOLO_WEIGHTS=str(detector_path),
        YOLO_FOOD_REGION="false" if profile == "rollback" else "true",
        ENABLE_TORCH_MODELS="true", REQUIRE_RELEASE_MODELS="true",
        ENABLE_MIDAS="false", ENABLE_CALORIECLIP="false", ENABLE_SEGMENTATION="false",
        ENABLE_OPEN_CLIP="false", ENABLE_CLIP_FALLBACK="false",
        HF_HUB_OFFLINE="1", YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false",
        ULTRALYTICS_CONFIG_DIR=str(state / "ultralytics"),
        USDA_API_KEY="", SERVE_FRONTEND=str(serve_frontend).lower(),
        DATABASE_URL=f"sqlite:///{(state / 'nutriai.db').as_posix()}",
        UPLOAD_DIR=str(state / "uploads"),
        JWT_SECRET=key.read_text(encoding="utf-8").strip(),
    )
    torch_dlls = Path(sys.prefix) / "Lib/site-packages/torch/lib"
    if torch_dlls.is_dir():
        os.environ["PATH"] = str(torch_dlls) + os.pathsep + os.environ.get("PATH", "")
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    os.environ.setdefault("MKL_NUM_THREADS", "2")
    sys.path.insert(0, str(BACKEND))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("default", "expanded", "original", "rollback", "pilot-experimental"), default="default")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda", "mps"), default="auto")
    parser.add_argument("--detector-weights", type=Path)
    parser.add_argument("--detector-sha256")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--state-dir", type=Path)
    parser.add_argument("--model-dir", type=Path, default=MODEL_DIR)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--control-port", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--public-port", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        configure(args.profile, args.device, args.state_dir,
                  model_dir=args.model_dir, manifest=args.manifest,
                  serve_frontend=args.control_port is None,
                  detector_weights=args.detector_weights,
                  detector_sha256=args.detector_sha256)
        import torch
        import uvicorn
    except (ImportError, OSError, ValueError) as exc:
        parser.exit(1, f"Startup verification failed: {exc}\n")
    torch.set_num_threads(2)
    target = "main:app"
    if args.control_port is not None and args.public_port is not None:
        from fastapi import Request
        from fastapi.responses import RedirectResponse
        from main import app

        @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
        @app.api_route("/favicon.svg", methods=["GET", "HEAD"], include_in_schema=False)
        @app.api_route("/favicon.ico", methods=["GET", "HEAD"], include_in_schema=False)
        def redirect_to_gateway(request: Request):
            return RedirectResponse(f"http://127.0.0.1:{args.public_port}{request.url.path}")

        target = app
    server = uvicorn.Server(uvicorn.Config(
        target, host="127.0.0.1", port=args.port, proxy_headers=False,
        log_level="warning" if args.control_port is not None else "info",
    ))
    if args.control_port is None:
        server.run()
    else:
        with socket.create_connection(("127.0.0.1", args.control_port), timeout=10) as control:
            control.settimeout(None)

            def stop_when_parent_exits():
                try:
                    control.recv(1)
                except OSError:
                    pass
                server.should_exit = True

            threading.Thread(target=stop_when_parent_exits, daemon=True).start()
            server.run()
    if not server.started:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
