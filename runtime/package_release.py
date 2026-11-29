"""Build the private lightweight source archive and record package checksums."""

import argparse
import hashlib
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

from common import ROOT

RELEASE = ROOT / "release"
SOURCE_NAME = "labellens-unified-source.zip"
PRIVATE_NAMES = ("nutriai-inference-private.zip", "nutriai-benchmark-private.zip")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-inventory", type=Path,
                        help="Prior source archive to use from an exported workspace.")
    parser.add_argument("--include", action="append", default=[],
                        help="New source file to add to a prior archive inventory.")
    args = parser.parse_args()
    RELEASE.mkdir(exist_ok=True)
    if args.source_inventory:
        with zipfile.ZipFile(args.source_inventory) as prior:
            names = prior.namelist()
    else:
        names = subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT
        ).decode("utf-8").split("\0")
    for name in [*names, *args.include]:
        if name and not (ROOT / name).resolve().is_relative_to(ROOT.resolve()):
            raise ValueError(f"Source path is outside the workspace: {name}")
    for name in args.include:
        if not (ROOT / name).is_file():
            raise ValueError(f"Included source file does not exist: {name}")
    names.extend(args.include)
    source_files = sorted({
        name for name in names if name and (ROOT / name).is_file()
        and not (ROOT / name).resolve().is_relative_to(RELEASE.resolve())
    })
    temporary = RELEASE / (SOURCE_NAME + ".tmp")
    with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as package:
        for name in source_files:
            package.write(ROOT / name, name)
    with zipfile.ZipFile(temporary) as archive:
        if archive.testzip():
            raise ValueError("Source archive failed its ZIP integrity check.")
    temporary.replace(RELEASE / SOURCE_NAME)
    for source, target in (
        ("food/deployment/models.json", "models.json"),
        ("README.md", "INSTALL.md"),
        ("docs/REVIEW.md", "REVIEW.md"),
        ("docs/VERIFICATION.md", "VERIFICATION.md"),
        ("docs/LABEL-OCR-ACCURACY.md", "LABEL-OCR-ACCURACY.md"),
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
