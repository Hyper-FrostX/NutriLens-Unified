"""Install or verify the optional local Label OCR model assets."""

import argparse
import shutil
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services.ppocr_assets import DETECTOR, RECOGNIZER, RUNTIME, verify_asset


def install_model(model, *, verify_only):
    repository, revision, folder, files = model
    directory = RUNTIME / folder
    for filename, checksum in files.items():
        target = directory / filename
        try:
            verify_asset(target, checksum)
        except (FileNotFoundError, ValueError):
            if verify_only:
                raise
            directory.mkdir(parents=True, exist_ok=True)
            source = f"https://huggingface.co/PaddlePaddle/{repository}/resolve/{revision}/{filename}"
            request = Request(source, headers={"User-Agent": "LabelLens local OCR setup"})
            with NamedTemporaryFile(dir=directory, suffix=".download", delete=False) as pending:
                temporary = Path(pending.name)
            try:
                with urlopen(request, timeout=45) as response, temporary.open("wb") as stream:
                    shutil.copyfileobj(response, stream)
                verify_asset(temporary, checksum)
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
        print(f"Verified {folder}/{filename} ({revision})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-only", action="store_true", help="Verify installed assets offline.")
    args = parser.parse_args()
    try:
        for model in (RECOGNIZER, DETECTOR):
            install_model(model, verify_only=args.verify_only)
    except (OSError, ValueError) as error:
        raise SystemExit(f"Label OCR model setup failed: {error}") from error
