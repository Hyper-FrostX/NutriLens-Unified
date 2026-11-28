"""Build the private lightweight source archive and record package checksums."""

import hashlib
import json
import shutil
import subprocess
import zipfile

from common import ROOT

RELEASE = ROOT / "release"
SOURCE_NAME = "labellens-unified-source.zip"
PRIVATE_NAMES = ("nutriai-inference-private.zip", "nutriai-benchmark-private.zip")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    RELEASE.mkdir(exist_ok=True)
    names = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT
    ).decode("utf-8").split("\0")
    source_files = sorted({name for name in names if name and (ROOT / name).is_file()})
    with zipfile.ZipFile(RELEASE / SOURCE_NAME, "w", zipfile.ZIP_DEFLATED) as package:
        for name in source_files:
            package.write(ROOT / name, name)
    for source, target in (
        ("food/deployment/models.json", "models.json"),
        ("README.md", "INSTALL.md"),
        ("docs/REVIEW.md", "REVIEW.md"),
        ("docs/VERIFICATION.md", "VERIFICATION.md"),
        ("docs/LICENSE-NOTICES.md", "LICENSE-NOTICES.md"),
        ("food/deployment/LICENSE-NOTICES.md", "NUTRIAI-LICENSE-NOTICES.md"),
    ):
        shutil.copyfile(ROOT / source, RELEASE / target)
    packages = []
    for name in (SOURCE_NAME, *PRIVATE_NAMES):
        path = RELEASE / name
        if not path.is_file() and name == PRIVATE_NAMES[-1]:
            continue
        with zipfile.ZipFile(path) as archive:
            bad_file = archive.testzip()
            if bad_file:
                raise ValueError(f"Invalid archive member: {name}/{bad_file}")
            packages.append({"name": name, "bytes": path.stat().st_size,
                             "uncompressed_bytes": sum(item.file_size for item in archive.infolist()),
                             "sha256": digest(path), "members": len(archive.infolist())})
    (RELEASE / "package-checksums.json").write_text(
        json.dumps(packages, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(packages, indent=2))


if __name__ == "__main__":
    main()
