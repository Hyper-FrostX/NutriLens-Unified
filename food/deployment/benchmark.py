"""Verify the installed app over HTTP using a private benchmark fixture set."""

import argparse
import hashlib
from importlib.util import find_spec
import io
import json
import math
from pathlib import Path
import socket
import sys
import threading
import time

import httpx


def check_totals(meal):
    fields = ("calories", "protein_g", "carbs_g", "fat_g")
    for row in meal["items"]:
        assert math.isfinite(row["estimated_weight_g"]) and row["estimated_weight_g"] > 0
        assert all(math.isfinite(row[field]) and row[field] >= 0 for field in fields)
    for field in fields:
        assert abs(meal["totals"][field] - sum(row[field] for row in meal["items"])) < 0.11


def run(url, fixtures, expected_classes, expected_device, *, unified=False):
    api = "/api/food" if unified else "/api"
    manifest = json.loads((fixtures / "fixtures.json").read_text(encoding="utf-8"))
    report = {"cases": [], "checks": {}}
    with httpx.Client(base_url=url, timeout=90, trust_env=False) as client:
        health = client.get(f"{api}/health")
        health.raise_for_status()
        models = health.json()["models"]
        assert models["classification"]["classes"] == expected_classes
        assert models["classification"]["device"] == expected_device
        assert models["detection"]["ready"]
        report["models"] = models
        assets = ("/", "/samples/thali.jpg") if unified else ("/", "/src/main.js", "/src/styles/base.css", "/samples/thali.jpg")
        for asset in assets:
            client.get(asset).raise_for_status()
        report["checks"]["frontend_assets"] = True
        catalog = client.get(f"{api}/nutrition/catalog")
        catalog.raise_for_status()
        rows = {row["label"]: row for row in catalog.json()}
        labels = models["classification"]["supported_classes"]
        assert all(label in rows for label in labels)
        report["checks"]["nutrition_catalog_classes"] = len(labels)
        for label in labels:
            reference = client.get(f"{api}/nutrition/lookup", params={"food": label})
            reference.raise_for_status()
            nutrients = reference.json()["per_100g"]
            assert float(nutrients["kcal"]) > 0
            assert all(float(nutrients[key]) >= 0 for key in ("protein_g", "carbs_g", "fat_g"))
            assert "category-average" not in reference.json()["source"]
        report["checks"]["dish_specific_references"] = len(labels)

        for fixture in manifest["cases"]:
            path = fixtures / fixture["file"]
            content = path.read_bytes()
            assert hashlib.sha256(content).hexdigest() == fixture["sha256"]
            upload = {"image": (path.name, content, "image/jpeg")}
            clock = time.perf_counter()
            prediction = client.post(f"{api}/classify/indian", files=upload)
            prediction.raise_for_status()
            guess = prediction.json()
            if guess["nutrition"] is not None and guess["class"] in labels:
                reference = client.get(f"{api}/nutrition/lookup", params={"food": guess["class"]})
                reference.raise_for_status()
                serving = guess["nutrition"]
                row = reference.json()["per_100g"]
                assert abs(float(row["kcal"]) * serving["serving_g"] / 100 - serving["calories"]) < 0.11
            mode = "mixed" if fixture["kind"] == "mixed" else "single"
            scan = client.post(f"{api}/meals/scan", files=upload, data={"mode": mode})
            case = {"name": fixture["name"], "kind": fixture["kind"],
                    "expected_label": fixture.get("label"), "standalone_label": guess["class"],
                    "confidence": guess["confidence"], "reference": guess["nutrition"],
                    "scan_status": scan.status_code, "mode": mode}
            if scan.status_code == 200:
                draft = scan.json()
                headers = {"Authorization": "Bearer " + draft["token"]}
                case["scan_labels"] = [row["label"] for row in draft["items"]]
                if mode == "single":
                    assert len(draft["items"]) == 1
                    assert not draft["items"][0]["bbox"] and draft["items"][0]["piece_count"] is None
                if fixture["kind"] in {"single", "mixed"}:
                    edits = []
                    if fixture["name"] == "mixed-29" and len(draft["items"]) > 1:
                        edits = [{"index": draft["items"][-1]["index"], "removed": True}]
                    response = client.post(
                        f"{api}/meals/{draft['draft_id']}/analyze",
                        json={"plate_diameter_cm": 26, "items": edits}, headers=headers,
                    )
                    response.raise_for_status()
                    meal = response.json()
                    check_totals(meal)
                    if edits:
                        assert len(meal["items"]) == len(draft["items"]) - 1
                        report["checks"]["review_removal"] = True
                    if mode == "single":
                        assert meal["items"][0]["geometry"]["method"] == "nominal-portion"
                        report["checks"]["single_reference_portion"] = True
                    case["items"] = [
                        {"label": row["classified_label"], "estimated_g": row["estimated_weight_g"],
                         "source": row["nutrition_source"]} for row in meal["items"]
                    ]
                    case["totals"] = meal["totals"]
                    if not report["checks"].get("manual_correction"):
                        item = meal["items"][0]
                        changed = client.patch(
                            f"{api}/meals/{meal['meal_id']}/items/{item['id']}",
                            json={"classified_label": "jalebi", "estimated_weight_g": 30}, headers=headers,
                        )
                        changed.raise_for_status()
                        corrected = changed.json()
                        check_totals(corrected)
                        row = next(row for row in corrected["items"] if row["id"] == item["id"])
                        assert (row["estimated_weight_g"], row["calories"], row["protein_g"],
                                row["carbs_g"], row["fat_g"]) == (30, 99, 0.8, 15, 4.1)
                        assert not row["weight_estimated"]
                        report["checks"]["manual_correction"] = True
            elif scan.status_code != 422:
                scan.raise_for_status()
            if fixture["kind"] in {"unsupported", "non-food", "non_food"}:
                mixed = client.post(f"{api}/meals/scan", files=upload, data={"mode": "mixed"})
                case["mixed_scan_status"] = mixed.status_code
                if mixed.status_code == 200:
                    case["mixed_scan_labels"] = [row["label"] for row in mixed.json()["items"]]
                elif mixed.status_code != 422:
                    mixed.raise_for_status()
            case["workflow_seconds"] = round(time.perf_counter() - clock, 3)
            report["cases"].append(case)
        bad = client.post(f"{api}/classify/indian", files={"image": ("bad.jpg", b"bad", "image/jpeg")})
        assert bad.status_code == 400
        report["checks"]["malformed_upload_400"] = True
        if find_spec("pillow_heif") is not None:
            from PIL import Image
            from pillow_heif import from_pillow

            sample = next(fixture for fixture in manifest["cases"] if fixture["label"] == "idli")
            heic = io.BytesIO()
            with Image.open(fixtures / sample["file"]) as image:
                from_pillow(image.convert("RGB")).save(heic, quality=95)
            converted = client.post(f"{api}/meals/scan", data={"mode": "single"},
                                    files={"image": ("idli.heic", heic.getvalue(), "image/heic")})
            converted.raise_for_status()
            assert [row["label"] for row in converted.json()["items"]] == ["idli"]
            report["checks"]["heic_upload"] = True
        assert report["checks"].get("manual_correction")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unified", action="store_true", help="Use the LabelLens gateway routes.")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--fixtures", required=True, type=Path)
    parser.add_argument("--classes", required=True, type=int)
    parser.add_argument("--device", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--local-profile", choices=("default", "expanded", "original", "rollback"))
    parser.add_argument("--state-dir", type=Path)
    args = parser.parse_args()
    if args.local_profile:
        report = run_local(args)
    else:
        report = run(args.url, args.fixtures, args.classes, args.device, unified=args.unified)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def run_local(args):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/tools"))
    from start_release import configure
    configure(args.local_profile, args.device, args.state_dir)
    denied_hosts = []

    def require_loopback(event, arguments):
        if event == "socket.getaddrinfo":
            host = arguments[0]
        elif event == "socket.connect" and isinstance(arguments[1], tuple):
            host = arguments[1][0]
        else:
            return
        if host not in {"127.0.0.1", "::1", "localhost", None}:
            denied_hosts.append(host)
            raise OSError(f"Outbound networking is disabled for the offline benchmark: {host}")

    sys.addaudithook(require_loopback)
    import torch
    import uvicorn

    torch.set_num_threads(2)
    server = uvicorn.Server(uvicorn.Config("main:app", log_level="warning"))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        address = f"http://127.0.0.1:{listener.getsockname()[1]}"
        worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 90
            while not server.started and worker.is_alive() and time.monotonic() < deadline:
                time.sleep(0.2)
            if not server.started:
                raise RuntimeError("The release API failed to start")
            report = run(address, args.fixtures, args.classes, args.device)
            report["checks"]["external_network_attempts"] = [str(host) for host in denied_hosts]
            return report
        finally:
            server.should_exit = True
            worker.join(15)


if __name__ == "__main__":
    main()
