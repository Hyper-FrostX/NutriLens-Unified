"""Check checkpoints, train the queued detector, and verify candidate serving."""

import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import random
import socket
import subprocess
import sys
import tempfile
import threading
import time
import zipfile


BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
DETECTOR_DATA = BACKEND / "data/training/multidish"
DETECTOR_RUN = DETECTOR_DATA / "food-region-yolov8n"
OUTPUT = BACKEND / "data/training/indian_food_expanded"


def verify_checkpoint(path, mode):
    import torch

    content = path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        bad = archive.testzip()
        if bad:
            raise ValueError(f"Corrupt checkpoint member: {bad}")
    # The detector checkpoint is produced locally by Ultralytics and stores a model object.
    data = torch.load(io.BytesIO(content), map_location="cpu", weights_only=mode != "detector")
    verified = {"path": str(path), "bytes": len(content),
                "sha256": hashlib.sha256(content).hexdigest()}
    if mode == "detector":
        if data.get("ema") is None and data.get("model") is None:
            raise ValueError("Detector checkpoint is missing weights")
        verified.update(epoch=data["epoch"], resumable=data.get("optimizer") is not None)
        return verified

    classes = data["classes"]
    if (data["architecture"] != "mobilenet_v3_large"
            or len(classes) != 36 or len(set(classes)) != 36 or not data["state_dict"]):
        raise ValueError("Classifier weights, architecture or class count failed verification")
    if mode == "resume":
        state = data["resume"]
        history = state["history"]
        epoch = state["completed_epochs"]
        if [row["epoch"] for row in history] != list(range(1, epoch + 1)):
            raise ValueError("Checkpoint history does not match the completed epoch")
        for field in ("optimizer", "scheduler", "best_state", "ema_shadow"):
            if not state[field]:
                raise ValueError(f"Missing {field} state")
        best = max(history, key=lambda row: (
            row.get("ema_val_macro_f1", 0) if state["best_source"] == "ema" else row["val_macro_f1"],
            row.get("ema_val_top1", 0) if state["best_source"] == "ema" else row["val_top1"],
        ))
        verified.update(history[-1], best_epoch=best["epoch"], best_source=state["best_source"],
                        best_val_macro_f1=state["best_macro_f1"], stale_epochs=state["stale"])
    else:
        calibration = data["calibration"]
        test = data["evaluation"]
        test_calibration = test["test_calibration"]
        before, after = calibration["validation_nll_before"], calibration["validation_nll_after"]
        temperature = calibration["temperature"]
        threshold = calibration["unrecognized_threshold"]
        if (
            data["confidence_calibrated"] is not True
            or calibration["temperature_fitted"] is not True
            or calibration["threshold_fitted"] is not True
            or data["confidence_temperature"] != temperature
            or data["unknown_threshold"] != threshold
            or test["calibration"] != calibration
            or not all(math.isfinite(number) for number in (before, after, temperature, threshold))
            or not 0.05 - 1e-8 <= temperature <= 20
            or not 0 <= threshold <= 1
            or not 0 <= after <= before + 1e-6
            or not 20 <= calibration["validation_examples"] <= data["split"]["validation_images"]
            or not 0 < calibration["minimum_accepted"] <= calibration["validation_accepted"]
                <= calibration["validation_examples"]
            or not 0 < calibration["target_known_precision"] <= calibration["validation_accepted_precision"] <= 1
            or not 0 < test["images"] <= data["split"]["test_images"]
            or not all(math.isfinite(test_calibration[key]) and test_calibration[key] >= 0
                       for key in ("nll_before", "nll_after"))
            or not 0 <= test_calibration["accepted_examples"] <= test["images"]
            or not math.isclose(test_calibration["coverage"],
                                test_calibration["accepted_examples"] / test["images"])
        ):
            raise ValueError("Final classifier has inconsistent or unvalidated calibration metadata")
        verified.update(classes=classes, evaluation=data["evaluation"], split=data["split"])
    return verified


def train_detector():
    from ultralytics import YOLO

    if DETECTOR_RUN.exists():
        raise FileExistsError(DETECTOR_RUN)
    model = YOLO(str(BACKEND / "yolov8n.pt"))

    def check_epoch(trainer):
        checkpoint = verify_checkpoint(trainer.last, "detector")
        checkpoint["completed_epoch"] = trainer.epoch + 1
        print(json.dumps(checkpoint), flush=True)
        with (DETECTOR_RUN / "checkpoint-verification.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(checkpoint) + "\n")

    model.add_callback("on_model_save", check_epoch)
    model.train(data=str(DETECTOR_DATA / "dataset.yaml"), single_cls=True,
                device=0, imgsz=416, batch=2, workers=0, amp=False, epochs=30,
                patience=10, seed=42, project=str(DETECTOR_RUN.parent), name=DETECTOR_RUN.name)


def evaluate_detector():
    from ultralytics import YOLO

    best = DETECTOR_RUN / "weights/best.pt"
    verified = verify_checkpoint(best, "detector")
    with (DETECTOR_RUN / "results.csv").open(newline="", encoding="utf-8") as stream:
        history = list(csv.DictReader(stream))
    best_row = max(history, key=lambda row: float(row["metrics/mAP50-95(B)"]))
    metrics = YOLO(str(best)).val(data=str(DETECTOR_DATA / "dataset.yaml"), split="test",
                                  single_cls=True, device=0, imgsz=416, batch=2, workers=0,
                                  plots=False, project=str(DETECTOR_RUN), name="held-out")
    result = {
        "checkpoint": verified,
        "completed_epochs": int(history[-1]["epoch"]),
        "best_validation_by_map50_95": best_row,
        "held_out_images": len(list((DETECTOR_DATA / "images/test").glob("*.jpg"))),
        "precision": float(metrics.box.mp), "recall": float(metrics.box.mr),
        "map50": float(metrics.box.map50), "map50_95": float(metrics.box.map),
    }
    (DETECTOR_DATA / "food_region_evaluation.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


def check_frontend():
    scripts = sorted((BACKEND.parent / "frontend").rglob("*.js"))
    if not scripts:
        raise RuntimeError("No frontend JavaScript files found")
    for path in scripts:
        subprocess.run(["node", "--input-type=module", "--check"], input=path.read_bytes(),
                       check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    print(f"Passed JavaScript syntax checks for {len(scripts)} files.")


def check_api(device, checkpoint, detector=None, *, baseline=False):
    import torch
    import uvicorn

    torch.set_num_threads(2)
    if device == "cpu":
        # This workstation's CUDA build crashes when CUDA_VISIBLE_DEVICES=-1.
        torch.cuda.is_available = lambda: False
    elif not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable for candidate validation")
    cache = Path.home() / ".cache"
    os.environ.update(CLASSIFIER_CHECKPOINT=str(checkpoint), CLASSIFIER_URL="",
                      YOLO_WEIGHTS=str(detector or BACKEND / "yolov8n.pt"),
                      YOLO_FOOD_REGION="true" if detector else "false",
                      ENABLE_OPEN_CLIP="false", HF_HUB_OFFLINE="1",
                      HF_HOME=str(cache / "huggingface"), TORCH_HOME=str(cache / "torch"),
                      USDA_API_KEY="")
    with tempfile.TemporaryDirectory(dir=OUTPUT, ignore_cleanup_errors=True) as scratch:
        os.environ.update(DATABASE_URL=f"sqlite:///{Path(scratch, 'api.db').as_posix()}",
                          UPLOAD_DIR=str(Path(scratch, "uploads")))
        import main

        server = uvicorn.Server(uvicorn.Config(main.app, log_level="warning"))
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            worker.start()
            try:
                deadline = time.monotonic() + 90
                while not server.started and worker.is_alive() and time.monotonic() < deadline:
                    time.sleep(0.5)
                if not server.started:
                    raise RuntimeError("Candidate API failed to start")
                observations = exercise_api(port, device, detector, expected_classes=17 if baseline else 36)
            finally:
                server.should_exit = True
                worker.join(15)
    prefix = "review" if baseline and detector else "baseline" if baseline else "candidate"
    (OUTPUT / f"{prefix}_api_{device}.json").write_text(
        json.dumps(observations, indent=2) + "\n", encoding="utf-8")


def summarize_meal(meal):
    keys = ("calories", "protein_g", "carbs_g", "fat_g")
    items = []
    for item in meal["items"]:
        grams = item["estimated_weight_g"]
        if not math.isfinite(grams) or grams <= 0:
            raise ValueError("The API returned an invalid estimated portion")
        macros = {key: item[key] for key in keys}
        if any(not math.isfinite(value) or value < 0 for value in macros.values()):
            raise ValueError("The API returned invalid item nutrition")
        items.append({"label": item["classified_label"], "grams": grams,
                      "source": item["nutrition_source"], **macros})
    totals = {key: meal["totals"][key] for key in keys}
    for key, total in totals.items():
        if not math.isfinite(total) or abs(total - sum(item[key] for item in items)) > 0.1 + 0.05 * len(items):
            raise ValueError(f"Meal {key} does not match its item totals")
    return {"items": items, "totals": totals}


def exercise_api(port, device, detector, *, expected_classes):
    import httpx
    from PIL import Image

    root = DETECTOR_DATA / "images/test"
    groups = {}
    for image in sorted(root.glob("*.jpg")):
        groups.setdefault(image.stem.split(".rf.")[0], image)
    reviewed = random.Random(42).sample(list(groups.values()), 12)
    uniform = io.BytesIO()
    Image.new("RGB", (416, 416), (108, 120, 132)).save(uniform, format="JPEG")
    idli = next(iter(sorted((BACKEND / "data/raw/huggingface/idli").glob("*.jpg"))))
    cases = [
        ("idli", "/api/classify/indian", idli.read_bytes()),
        ("unsupported_pasta", "/api/classify/indian", reviewed[6].read_bytes()),
        ("uniform_image", "/api/classify/indian", uniform.getvalue()),
    ]
    if expected_classes == 36:
        for label in ("jalebi", "biryani", "dhokla"):
            image = next(iter(sorted((BACKEND / "data/raw/huggingface_expanded" / label).glob("*.jpg"))))
            cases.append((label, "/api/classify/indian", image.read_bytes()))
    cases.extend(
        (reviewed[index].name, endpoint, reviewed[index].read_bytes())
        for index in (3, 5, 9, 11) for endpoint in ("/api/meals/scan", "/api/meals/analyze")
    )
    observations = []
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=90) as client:
        health = client.get("/api/health")
        health.raise_for_status()
        models = health.json()["models"]
        classifier = models["classification"]
        if (classifier["classes"] != expected_classes or classifier["device"] != device
                or not classifier["confidence_calibrated"]):
            raise RuntimeError(f"Candidate classifier did not load on {device}: {classifier}")
        if detector and Path(models["detection"]["version"]) != detector:
            raise RuntimeError(f"Candidate detector did not load: {models['detection']}")
        for name, endpoint, content in cases:
            response = client.post(endpoint, files={"image": ("sample.jpg", content, "image/jpeg")})
            data = response.json()
            if response.status_code not in (200, 422):
                response.raise_for_status()
            observations.append({
                "sample": name, "endpoint": endpoint, "status": response.status_code,
                "label": data.get("class"), "confidence": data.get("confidence"),
                "nutrition": data.get("nutrition") or data.get("totals"),
                "items": [item.get("label") or item.get("classified_label") for item in data.get("items", [])],
                "detail": data.get("detail"),
            })
            if response.status_code == 200 and endpoint == "/api/meals/analyze":
                observations[-1]["analysis"] = summarize_meal(data)

        client.get("/").raise_for_status()
        client.get("/samples/thali.jpg").raise_for_status()
        invalid = client.post("/api/classify/indian", files={"image": ("bad.jpg", b"bad", "image/jpeg")})
        empty = client.post("/api/classify/indian", files={"image": ("empty.jpg", b"", "image/jpeg")})
        if invalid.status_code != 400 or empty.status_code != 400:
            raise RuntimeError(f"Invalid uploads returned {invalid.status_code} and {empty.status_code}")

        confirmed = []
        for path in (BACKEND.parent / "frontend/samples/thali.jpg", reviewed[3]):
            scan = client.post("/api/meals/scan", files={"image": (path.name, path.read_bytes(), "image/jpeg")})
            if scan.status_code == 422:
                confirmed.append({"sample": path.name, "status": 422, "detail": scan.json()["detail"]})
                continue
            scan.raise_for_status()
            draft = scan.json()
            # Exercise adding a missed dish as the review page does. The bundled
            # thali is an illustration, so use it for the scripted correction.
            edits = [{"index": -1, "label": "jalebi"}] if path.name == "thali.jpg" else []
            final = client.post(f"/api/meals/{draft['draft_id']}/analyze",
                                headers={"Authorization": f"Bearer {draft['token']}"},
                                json={"plate_diameter_cm": 26, "items": edits})
            final.raise_for_status()
            analysis = summarize_meal(final.json())
            if edits and not any(item["label"] == "jalebi" and "Katori recipe" in item["source"]
                                 for item in analysis["items"]):
                raise RuntimeError("The reviewed meal lost the added recipe item or its provenance")
            confirmed.append({"sample": path.name, "status": 200, "scan_items": len(draft["items"]),
                              "added_recipe": bool(edits), "analysis": analysis})
        recipes = []
        for label in ("biryani", "jalebi", "lassi", "paani_puri", "pakode", "ras_malai"):
            lookup = client.get("/api/nutrition/lookup", params={"food": label})
            lookup.raise_for_status()
            data = lookup.json()
            if "Katori recipe (estimated)" not in data["source"]:
                raise RuntimeError(f"Missing recipe provenance for {label}")
            recipes.append(data)
        return {"models": models, "cases": observations, "two_stage_meals": confirmed,
                "invalid_upload_status": invalid.status_code, "empty_upload_status": empty.status_code,
                "recipe_lookups": recipes}


def main():
    command, *arguments = sys.argv[1:]
    if command == "checkpoint":
        print(json.dumps(verify_checkpoint(Path(arguments[0]), arguments[1])))
    elif command == "detector-train":
        train_detector()
    elif command == "detector-evaluate":
        evaluate_detector()
    elif command == "frontend":
        check_frontend()
    elif command in ("api", "api-baseline"):
        device, checkpoint, *detector = arguments
        check_api(device, Path(checkpoint), Path(detector[0]) if detector else None,
                  baseline=command == "api-baseline")
    else:
        raise SystemExit(f"Unknown command: {command}")


if __name__ == "__main__":
    main()
