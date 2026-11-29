"""Check bundled model installation without loading PyTorch."""

import shutil
from zipfile import ZipFile

import pytest

from food.backend.tools.verify_model_integrity import (
    BUNDLED_ARCHIVE,
    BUNDLED_SHA256,
    install,
    verify,
)


def test_bundled_install_reuses_valid_weights_and_repairs_damage(tmp_path):
    target = tmp_path / "release"
    models = install(BUNDLED_ARCHIVE, target, archive_sha256=BUNDLED_SHA256)
    assert models == verify(target)
    mtimes = {role: path.stat().st_mtime_ns for role, path in models.items()}
    assert install(tmp_path / "unavailable.zip", target) == models
    assert {role: path.stat().st_mtime_ns for role, path in models.items()} == mtimes

    models["food-region-detector"].write_bytes(b"invalid")
    with pytest.raises(ValueError, match="Model integrity check failed"):
        verify(target)
    assert install(BUNDLED_ARCHIVE, target, archive_sha256=BUNDLED_SHA256) == models
    assert verify(target) == models


def test_missing_and_corrupt_archives_leave_no_installation(tmp_path):
    target = tmp_path / "release"
    archive = tmp_path / BUNDLED_ARCHIVE.name
    with pytest.raises(ValueError, match="Missing model archive"):
        install(archive, target, archive_sha256=BUNDLED_SHA256)

    shutil.copyfile(BUNDLED_ARCHIVE, archive)
    with archive.open("ab") as stream:
        stream.write(b"modified")
    with pytest.raises(ValueError, match="Model archive SHA-256 mismatch"):
        install(archive, target, archive_sha256=BUNDLED_SHA256)
    assert not target.exists()


def test_alternate_archive_needs_the_matching_manifest(tmp_path):
    archive = tmp_path / "alternate.zip"
    with ZipFile(archive, "w") as package:
        package.writestr("models.json", "{}")
        package.writestr("../unexpected.pt", b"unexpected")
    target = tmp_path / "models/release"
    with pytest.raises(ValueError, match="archive's manifest differs"):
        install(archive, target)
    assert not target.exists()
    assert not (target.parent / "unexpected.pt").exists()
