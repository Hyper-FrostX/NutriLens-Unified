"""Verify runtime mode and database isolation without starting services."""

import sqlite3
import sys
from argparse import Namespace
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runtime"))
import gateway as runtime_gateway
import launch as runtime_launch


def test_runtime_mode_must_be_explicit():
    with pytest.raises(SystemExit):
        runtime_launch.build_parser().parse_args([])

    assert runtime_launch.build_parser().parse_args(["--normal-state"]).normal_state
    assert runtime_launch.build_parser().parse_args(
        ["--verification-state", ".work/test-state"]
    ).verification_state == ".work/test-state"


@pytest.mark.parametrize("candidate", ["state", "state/child", "parent"])
def test_verification_state_cannot_overlap_application_state(tmp_path, candidate):
    application_state = tmp_path / "state"
    paths = {
        "state": application_state,
        "state/child": application_state / "child",
        "parent": tmp_path,
    }

    with pytest.raises(ValueError, match="outside the application state"):
        runtime_launch.prepare_verification_state(
            paths[candidate], (application_state,)
        )

    assert not application_state.exists()


def test_verification_state_must_be_new_and_disjoint(tmp_path):
    existing_state = tmp_path / "already-exists"
    existing_state.mkdir()

    with pytest.raises(ValueError, match="requires a new state directory"):
        runtime_launch.prepare_verification_state(existing_state, ())


def test_verification_forces_label_database_into_isolated_state(tmp_path):
    configured_database = "sqlite:///normal-user-data.db"

    url = runtime_launch.label_database_url(
        tmp_path, verification=True, configured_url=configured_database
    )

    assert url == f"sqlite:///{(tmp_path / 'label' / 'labels.sqlite3').as_posix()}"
    assert runtime_launch.label_database_url(
        tmp_path, verification=False, configured_url=configured_database
    ) == configured_database


@pytest.mark.parametrize(
    ("verification", "expected_mode"),
    [(True, "verification"), (False, "normal")],
)
def test_gateway_health_reports_explicit_runtime_mode(
    tmp_path, verification, expected_mode
):
    frontend = tmp_path / "frontend"
    samples = tmp_path / "samples"
    (frontend / "assets").mkdir(parents=True)
    samples.mkdir()
    app = runtime_gateway.create_app(
        FastAPI(),
        "http://127.0.0.1:8001",
        frontend,
        samples,
        verification=verification,
    )

    with TestClient(app) as client:
        health = client.get("/api/health").json()

    assert health["runtime_mode"] == expected_mode
    assert health["verification"] is verification


def test_food_subprocess_uses_state_bound_to_runtime(tmp_path, monkeypatch):
    captured = {}
    expected_process = object()
    monkeypatch.setattr(
        runtime_launch, "python_executable", lambda _role: Path(sys.executable)
    )

    def fake_popen(command, **_kwargs):
        captured["command"] = command
        return expected_process

    monkeypatch.setattr(runtime_launch.subprocess, "Popen", fake_popen)

    process, _url, control = runtime_launch.start_food(
        tmp_path,
        Namespace(
            port=8000,
            device="cpu",
            profile="default",
            detector_weights=None,
            detector_sha256=None,
        ),
        {},
    )
    try:
        state_index = captured["command"].index("--state-dir") + 1
        assert Path(captured["command"][state_index]) == tmp_path / "food"
        assert process is expected_process
    finally:
        control.close()


def test_sqlite_migration_backup_is_verified_and_preserves_source(tmp_path):
    database_path = tmp_path / "labels.sqlite3"
    with sqlite3.connect(database_path) as connection:
        connection.executescript(
            "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL);"
            "INSERT INTO alembic_version VALUES ('revision-a');"
            "CREATE TABLE synthetic_records (id INTEGER PRIMARY KEY, value TEXT);"
            "INSERT INTO synthetic_records VALUES (1, 'test-only');"
        )

    backup_path = runtime_launch.backup_sqlite_database(
        database_path, ("revision-a",)
    )

    with sqlite3.connect(database_path) as source:
        assert source.execute("SELECT COUNT(*) FROM synthetic_records").fetchone() == (1,)
    with sqlite3.connect(backup_path) as backup:
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone() == ("revision-a",)
        assert backup.execute(
            "SELECT value FROM synthetic_records"
        ).fetchone() == ("test-only",)


def test_sqlite_migration_backup_rejects_wrong_revision(tmp_path):
    database_path = tmp_path / "labels.sqlite3"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"
        )
        connection.execute("INSERT INTO alembic_version VALUES ('revision-a')")

    with pytest.raises(RuntimeError, match="revision verification"):
        runtime_launch.backup_sqlite_database(database_path, ("revision-b",))

    assert list(tmp_path.iterdir()) == [database_path]


def test_pending_sqlite_migration_requires_verified_backup_before_upgrade(tmp_path):
    database_path = tmp_path / "labels.sqlite3"
    with sqlite3.connect(database_path) as connection:
        connection.executescript(
            "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL);"
            "INSERT INTO alembic_version VALUES ('fcb731ac12f9');"
            "CREATE TABLE synthetic_records (id INTEGER PRIMARY KEY);"
        )
    config = Config(str(runtime_launch.LABEL / "alembic.ini"))
    database_url = f"sqlite:///{database_path.as_posix()}"

    runtime_launch.prepare_label_migration(
        config, database_url, lambda url: create_engine(url)
    )

    backups = list(tmp_path.glob("labels.pre-migration-*.sqlite3"))
    assert len(backups) == 1
    with sqlite3.connect(database_path) as connection:
        assert connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone() == ("fcb731ac12f9",)


def test_relative_sqlite_migration_path_is_backed_up_from_working_directory(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    with sqlite3.connect("labels.sqlite3") as connection:
        connection.execute(
            "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"
        )
        connection.execute("INSERT INTO alembic_version VALUES ('revision-a')")
    monkeypatch.setattr(
        runtime_launch,
        "migration_heads",
        lambda *_args: (("revision-a",), ("revision-b",), True),
    )

    runtime_launch.prepare_label_migration(
        None, "sqlite:///labels.sqlite3", None
    )

    assert len(list(tmp_path.glob("labels.pre-migration-*.sqlite3"))) == 1


def test_existing_non_sqlite_migration_requires_matching_backup_acknowledgment(
    monkeypatch,
):
    monkeypatch.setattr(
        runtime_launch,
        "migration_heads",
        lambda *_args: (("revision-a",), ("revision-b",), True),
    )
    monkeypatch.delenv("LABEL_MIGRATION_BACKUP_VERIFIED", raising=False)
    database_url = "postgresql+psycopg://user:pass@localhost/labels"

    with pytest.raises(RuntimeError, match="external verified backup"):
        runtime_launch.prepare_label_migration(None, database_url, None)

    monkeypatch.setenv("LABEL_MIGRATION_BACKUP_VERIFIED", "revision-a->revision-b")
    runtime_launch.prepare_label_migration(None, database_url, None)
