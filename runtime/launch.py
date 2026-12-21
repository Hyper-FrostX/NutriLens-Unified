"""Start the LabelLens gateway and supervise the isolated Food Scan service."""

import argparse
import asyncio
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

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


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    state_mode = parser.add_mutually_exclusive_group(required=True)
    state_mode.add_argument(
        "--normal-state",
        action="store_true",
        help="Use the configured application state (including normal Food Scan cleanup).",
    )
    state_mode.add_argument(
        "--verification-state",
        metavar="NEW_DIRECTORY",
        help="Create isolated test state with SQLite and mark this gateway as a verification instance.",
    )
    parser.add_argument("--port", type=int, default=os.environ.get("LABELLENS_PORT", "8000"))
    parser.add_argument("--allow-gemini-scan", action="store_true",
                        help="Allow explicit AI scans with existing Gemini credentials in verification state.")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda", "mps"),
                        default=os.environ.get("FOOD_DEVICE") or "auto")
    parser.add_argument("--profile", choices=("default", "expanded", "original", "rollback", "pilot-experimental"),
                        default=os.environ.get("FOOD_MODEL_PROFILE") or "default")
    parser.add_argument("--detector-weights", type=Path,
                        help="Experimental detector checkpoint; requires --profile pilot-experimental and --detector-sha256.")
    parser.add_argument("--detector-sha256",
                        help="Expected SHA-256 for the experimental detector checkpoint.")
    return parser


def prepare_verification_state(path, reserved_states):
    state = project_path(path)
    if any(
        state.is_relative_to(reserved) or reserved.is_relative_to(state)
        for reserved in reserved_states
    ):
        raise ValueError(
            "Verification state must be outside the application state directories."
        )
    try:
        state.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        raise ValueError(
            f"Verification requires a new state directory: {error}"
        ) from error
    return state


def label_database_url(state, *, verification, configured_url=None):
    isolated_url = f"sqlite:///{(state / 'label' / 'labels.sqlite3').as_posix()}"
    return isolated_url if verification else configured_url or isolated_url


def migration_heads(config, database_url, build_engine):
    from alembic.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from sqlalchemy import inspect

    engine = build_engine(database_url)
    try:
        with engine.connect() as connection:
            current = tuple(
                sorted(MigrationContext.configure(connection).get_current_heads())
            )
            application_tables = set(inspect(connection).get_table_names()) - {
                "alembic_version"
            }
        target = tuple(sorted(ScriptDirectory.from_config(config).get_heads()))
        return current, target, bool(application_tables)
    finally:
        engine.dispose()


def _sqlite_alembic_heads(connection):
    exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='alembic_version'"
    ).fetchone()
    if exists is None:
        return ()
    return tuple(
        sorted(row[0] for row in connection.execute(
            "SELECT version_num FROM alembic_version"
        ))
    )


def backup_sqlite_database(database_path, expected_heads):
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup_path = database_path.with_name(
        f"{database_path.stem}.pre-migration-{timestamp}-{secrets.token_hex(4)}"
        f"{database_path.suffix}"
    )
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{database_path.name}.", suffix=".partial", dir=database_path.parent
    )
    os.close(descriptor)
    temporary_path = project_path(temporary_name)
    try:
        source_uri = database_path.resolve().as_uri() + "?mode=ro"
        with (
            closing(sqlite3.connect(source_uri, uri=True)) as source,
            closing(sqlite3.connect(temporary_path)) as target,
        ):
            source.backup(target)
            integrity = target.execute("PRAGMA integrity_check").fetchone()
            copied_heads = _sqlite_alembic_heads(target)
        if integrity != ("ok",) or copied_heads != tuple(sorted(expected_heads)):
            raise RuntimeError(
                "The pre-migration SQLite backup failed integrity or revision verification."
            )
        try:
            os.link(temporary_path, backup_path)
        except FileExistsError as error:
            raise RuntimeError(
                "Refusing to overwrite an existing migration backup."
            ) from error
        temporary_path.unlink()
        return backup_path
    except (OSError, sqlite3.Error) as error:
        raise RuntimeError(
            "Could not create and verify a pre-migration SQLite backup; migration was not run."
        ) from error
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def prepare_label_migration(config, database_url, build_engine):
    from sqlalchemy.engine import make_url

    current, target, has_application_tables = migration_heads(
        config, database_url, build_engine
    )
    if current == target:
        return

    url = make_url(database_url)
    if url.drivername in {"sqlite", "sqlite+pysqlite"}:
        database = url.database
        if database and database != ":memory:" and url.query.get("mode") != "memory":
            database_path = Path(database).expanduser().resolve()
            if database_path.is_file():
                backup_sqlite_database(database_path, current)
                print("Verified a pre-migration Label SQLite backup.", flush=True)
        return

    if has_application_tables:
        backup_token = f"{','.join(current)}->{','.join(target)}"
        if os.environ.get("LABEL_MIGRATION_BACKUP_VERIFIED") != backup_token:
            raise RuntimeError(
                "A pending Label database migration requires an external verified "
                "backup. After verifying it, set LABEL_MIGRATION_BACKUP_VERIFIED "
                f"to {backup_token} for this startup only."
            )
        print("External Label database backup verification was acknowledged.", flush=True)


def generated_secret(directory):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "jwt.key"
    try:
        with path.open("x", encoding="ascii") as handle:
            handle.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    return path.read_text(encoding="ascii").strip()


def configure_label(state, *, verification=False, allow_gemini_scan=False):
    label_state = state / "label"
    os.environ["DATABASE_URL"] = label_database_url(
        state,
        verification=verification,
        configured_url=os.environ.get("LABEL_DATABASE_URL"),
    )
    if verification or not os.environ.get("JWT_SECRET_KEY"):
        os.environ["JWT_SECRET_KEY"] = generated_secret(label_state)
    local_origin = f"http://127.0.0.1:{os.environ['LABELLENS_PORT']}"
    if verification:
        os.environ["CORS_ALLOWED_ORIGINS"] = local_origin
        if allow_gemini_scan and os.environ.get("AI_PROVIDER", "").strip().casefold() == "gemini":
            # Keep shared scan settings while disabling external product answers.
            os.environ["GEMINI_API_KEY"] = os.environ.get("AI_API_KEY", "").strip() or os.environ.get("GEMINI_API_KEY", "")
            os.environ["GEMINI_MODEL"] = os.environ.get("GEMINI_MODEL", "").strip() or os.environ.get("AI_MODEL", "")
        os.environ["AI_PROVIDER"] = "none"
        if not allow_gemini_scan:
            os.environ["DISABLE_GEMINI_VISION"] = "true"
    else:
        os.environ.setdefault("CORS_ALLOWED_ORIGINS", local_origin)

    sys.path.insert(0, str(LABEL))
    from alembic import command
    from alembic.config import Config
    from app.database.config import build_engine, get_session_factory
    from app.repositories.ingredient_knowledge_repository import (
        IngredientKnowledgeRepository,
    )
    from app.security.tokens import get_jwt_secret_key
    from app.services.product_import import (
        seed_community_products,
        seed_reference_products,
    )
    from main import app

    get_jwt_secret_key()
    label_state.mkdir(parents=True, exist_ok=True)
    config = Config(str(LABEL / "alembic.ini"))
    if verification:
        command.upgrade(config, "head")
    else:
        try:
            prepare_label_migration(config, os.environ["DATABASE_URL"], build_engine)
            command.upgrade(config, "head")
        finally:
            os.environ.pop("LABEL_MIGRATION_BACKUP_VERIFIED", None)
    with get_session_factory()() as session:
        IngredientKnowledgeRepository.seed_curated_data(session)
        seed_reference_products(session)
        seed_community_products(session)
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
    if args.detector_weights is not None:
        command.extend(["--detector-weights", str(args.detector_weights.resolve())])
    if args.detector_sha256 is not None:
        command.extend(["--detector-sha256", args.detector_sha256])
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
    parser = build_parser()
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    if args.allow_gemini_scan and not args.verification_state:
        parser.error("--allow-gemini-scan requires --verification-state.")
    if args.device not in ("auto", "cpu", "cuda", "mps") or args.profile not in ("default", "expanded", "original", "rollback", "pilot-experimental"):
        parser.error("Check FOOD_DEVICE and FOOD_MODEL_PROFILE in .env.")
    if args.profile == "pilot-experimental":
        if args.detector_weights is None or not args.detector_sha256:
            parser.error("The pilot-experimental profile requires --detector-weights and --detector-sha256.")
    elif args.detector_weights is not None or args.detector_sha256 is not None:
        parser.error("Experimental detector options require --profile pilot-experimental.")

    os.environ["LABELLENS_PORT"] = str(args.port)
    frontend = FRONTEND / "dist"
    if not (frontend / "index.html").is_file():
        parser.exit(1, "The frontend build is missing. Run the setup script first.\n")
    application_state = project_path(os.environ.get("LABELLENS_STATE_DIR") or ".state")
    verification = args.verification_state is not None
    if verification:
        reserved_states = (application_state, project_path(".state"))
        try:
            state = prepare_verification_state(
                args.verification_state, reserved_states
            )
        except ValueError as error:
            parser.error(str(error))
    else:
        state = application_state
    runtime_mode = "verification" if verification else "normal"
    os.environ["LABELLENS_RUNTIME_MODE"] = runtime_mode
    print(f"LabelLens runtime mode: {runtime_mode}", flush=True)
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
            label = configure_label(state, verification=verification, allow_gemini_scan=args.allow_gemini_scan)
            from gateway import create_app

            process, food_url, listener = start_food(state, args, environment)
            control = wait_for_food(process, food_url, listener)
            listener.close()
            app = create_app(label, food_url, frontend, FOOD / "frontend/samples", verification=verification)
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
