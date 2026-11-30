"""Start the LabelLens gateway and supervise the isolated Food Scan service."""

import argparse
import asyncio
import os
import secrets
import socket
import subprocess
import sys
import time

import httpx
import uvicorn
from common import (
    FOOD,
    FRONTEND,
    LABEL,
    ROOT,
    local_caches,
    project_path,
    python_executable,
)
from dotenv import load_dotenv


def generated_secret(directory):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "jwt.key"
    try:
        with path.open("x", encoding="ascii") as handle:
            handle.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    return path.read_text(encoding="ascii").strip()


def configure_label(state):
    label_state = state / "label"
    os.environ["DATABASE_URL"] = os.environ.get("LABEL_DATABASE_URL") or (
        f"sqlite:///{(label_state / 'labels.sqlite3').as_posix()}"
    )
    if not os.environ.get("JWT_SECRET_KEY"):
        os.environ["JWT_SECRET_KEY"] = generated_secret(label_state)
    os.environ.setdefault("CORS_ALLOWED_ORIGINS", f"http://127.0.0.1:{os.environ['LABELLENS_PORT']}")

    sys.path.insert(0, str(LABEL))
    from alembic import command
    from alembic.config import Config
    from app.database.config import get_session_factory
    from app.repositories.ingredient_knowledge_repository import (
        IngredientKnowledgeRepository,
    )
    from app.security.tokens import get_jwt_secret_key
    from app.services.product_import import seed_reference_products
    from main import app

    get_jwt_secret_key()
    label_state.mkdir(parents=True, exist_ok=True)
    command.upgrade(Config(str(LABEL / "alembic.ini")), "head")
    with get_session_factory()() as session:
        IngredientKnowledgeRepository.seed_curated_data(session)
        seed_reference_products(session)
    return app


def start_food(state, args, environment):
    executable = python_executable("food")
    if not executable.is_file():
        raise ValueError("Food Scan environment is missing. Run the setup script first.")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    environment["CORS_ORIGINS"] = f"http://127.0.0.1:{args.port}"
    control = socket.socket()
    control.bind(("127.0.0.1", 0))
    control.listen()
    control.settimeout(0.25)
    command = [
        str(executable), str(FOOD / "backend/tools/start_release.py"),
        "--port", str(port), "--state-dir", str(state / "food"),
        "--device", args.device, "--profile", args.profile,
        "--control-port", str(control.getsockname()[1]), "--public-port", str(args.port),
    ]
    if os.environ.get("FOOD_MODEL_DIR"):
        command.extend(["--model-dir", str(project_path(os.environ["FOOD_MODEL_DIR"]))])
    if os.environ.get("FOOD_MODEL_MANIFEST"):
        command.extend(["--manifest", str(project_path(os.environ["FOOD_MODEL_MANIFEST"]))])
    try:
        process = subprocess.Popen(
            command, cwd=FOOD / "backend", env=environment, stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
            start_new_session=os.name != "nt",
        )
    except BaseException:
        control.close()
        raise
    return process, url, control


def wait_for_food(process, url, listener):
    deadline = time.monotonic() + 120
    control = None
    with httpx.Client(timeout=2, trust_env=False) as client:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise ValueError(f"Food Scan exited during startup (exit {process.returncode}). See its log above.")
            try:
                if control is None:
                    control, _ = listener.accept()
                response = client.get(f"{url}/api/health")
                if response.is_success:
                    return control
            except (httpx.TransportError, TimeoutError):
                pass
            time.sleep(0.25)
    raise ValueError("Food Scan did not become ready in 120 seconds. See its log above.")


def stop_food(process):
    try:
        process.wait(timeout=12)
    except subprocess.TimeoutExpired:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


async def serve(server, process, public_socket, public_url):
    ready = False

    async def monitor():
        nonlocal ready
        while not server.started:
            if process.poll() is not None:
                server.should_exit = True
                return
            await asyncio.sleep(0.05)
        try:
            async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
                homepage = await client.get(public_url + "/")
                homepage.raise_for_status()
                if "text/html" not in homepage.headers.get("content-type", "") or "data-unified" not in homepage.text:
                    raise ValueError("The homepage did not return the LabelLens frontend.")
        except (httpx.HTTPError, ValueError) as error:
            print(f"LabelLens frontend check failed at {public_url}: {error}", file=sys.stderr, flush=True)
            server.should_exit = True
            return
        ready = True
        print(f"LabelLens is ready at {public_url}", flush=True)
        while process.poll() is None:
            await asyncio.sleep(0.5)
        print(f"Food Scan exited (exit {process.returncode}). Shutting down LabelLens.", file=sys.stderr)
        server.should_exit = True

    monitor_task = asyncio.create_task(monitor())
    try:
        await server.serve(sockets=[public_socket])
    finally:
        monitor_task.cancel()
    return ready and process.poll() is None


def main():
    load_dotenv(ROOT / ".env", encoding="utf-8-sig", override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=os.environ.get("LABELLENS_PORT", "8000"))
    parser.add_argument("--device", choices=("auto", "cpu", "cuda", "mps"),
                        default=os.environ.get("FOOD_DEVICE") or "auto")
    parser.add_argument("--profile", choices=("default", "expanded", "original", "rollback"),
                        default=os.environ.get("FOOD_MODEL_PROFILE") or "default")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    if args.device not in ("auto", "cpu", "cuda", "mps") or args.profile not in ("default", "expanded", "original", "rollback"):
        parser.error("Check FOOD_DEVICE and FOOD_MODEL_PROFILE in .env.")

    os.environ["LABELLENS_PORT"] = str(args.port)
    frontend = FRONTEND / "dist"
    if not (frontend / "index.html").is_file():
        parser.exit(1, "The frontend build is missing. Run the setup script first.\n")
    state = project_path(os.environ.get("LABELLENS_STATE_DIR") or ".state")
    environment = local_caches(state / "cache")
    for name in ("TEMP", "TMP", "TMPDIR"):
        os.environ[name] = environment[name]

    process = listener = control = None
    public_url = f"http://127.0.0.1:{args.port}"
    with socket.socket() as public_socket:
        if os.name == "nt":
            public_socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            public_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            try:
                public_socket.bind(("127.0.0.1", args.port))
            except OSError as error:
                raise RuntimeError(f"Cannot bind {public_url}. Check whether port {args.port} is already in use. {error}") from error
            label = configure_label(state)
            from gateway import create_app

            process, food_url, listener = start_food(state, args, environment)
            control = wait_for_food(process, food_url, listener)
            listener.close()
            app = create_app(label, food_url, frontend, FOOD / "frontend/samples")
            server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, proxy_headers=False))
            # The Windows proactor can log connection resets during HTTP client teardown.
            loop_factory = asyncio.SelectorEventLoop if os.name == "nt" else None
            healthy_exit = asyncio.run(serve(server, process, public_socket, public_url), loop_factory=loop_factory)
            return int(not (healthy_exit and server.started))
        except KeyboardInterrupt:
            return 0
        except (RuntimeError, ValueError, OSError) as error:
            parser.exit(1, f"LabelLens startup failed: {error}\n")
        finally:
            if listener is not None:
                listener.close()
            if control is not None:
                control.close()
            if process is not None:
                stop_food(process)


if __name__ == "__main__":
    raise SystemExit(main())
