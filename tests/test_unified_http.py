"""Exercise the running LabelLens release over its public URL."""

import os
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from PIL import Image, ImageDraw, ImageFont

LABEL_PNG = Path(__file__).parent / "fixtures" / "packaged-label.png"
BASE = os.environ.get("LABELLENS_TEST_URL", "http://127.0.0.1:8000")


@pytest.fixture
def client():
    with httpx.Client(base_url=BASE, timeout=90, trust_env=False) as session:
        yield session


def test_public_homepage_and_spa_routes(client):
    home = client.get("/")
    assert home.status_code == 200 and "<title>NutriLens</title>" in home.text
    assert home.headers["content-type"].startswith("text/html")
    assert home.headers["cache-control"] == "no-cache"
    assert "data-unified" in home.text
    assert client.head("/").status_code == 200
    for path in ("/label-scanning", "/review", "/meal/demo"):
        page = client.get(path)
        assert page.status_code == 200 and page.content == home.content


def test_frontend_assets_and_favicon(client):
    home = client.get("/").text
    assets = set(re.findall(r'["\'](/assets/[^"\']+)', home))
    assert {Path(asset).suffix for asset in assets} >= {".js", ".css"}
    for asset in assets:
        response = client.get(asset)
        assert response.is_success and "text/html" not in response.headers["content-type"]
        assert response.content
        if asset.endswith(".css"):
            assert response.headers["content-type"].startswith("text/css")
        if asset.endswith(".js"):
            assert "javascript" in response.headers["content-type"]
    icon = client.get("/favicon.svg")
    assert icon.status_code == 200 and icon.headers["content-type"] == "image/svg+xml"
    legacy = client.get("/favicon.ico", follow_redirects=True)
    assert legacy.status_code == 200 and legacy.content == icon.content
    assert legacy.history and legacy.history[-1].headers["location"] == "/favicon.svg"
    assert client.head("/favicon.ico", follow_redirects=True).status_code == 200
    assert client.get("/samples/thali.jpg").headers["content-type"] == "image/jpeg"
    manifest = client.get("/manifest.webmanifest")
    assert manifest.json()["name"] == "NutriLens"
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    worker = client.get("/sw.js")
    assert worker.is_success and worker.headers["service-worker-allowed"] == "/"
    for missing in ("/assets", "/assets/missing.js", "/samples/missing.jpg", "/missing.css"):
        assert client.get(missing).status_code == 404


def test_backend_namespaces(client):
    assert client.get("/api/unknown").status_code == 404
    assert client.get("/api/food/unknown").status_code == 404
    assert client.get("/api/label/unknown").status_code == 404
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/label/health").is_success
    health = client.get("/api/food/health").json()
    assert health["models"]["classification"]["classes"] == 36
    assert health["models"]["classification"]["trained_model"]
    assert health["models"]["classification"]["confidence_calibrated"]
    assert health["models"]["detection"]["backend"] == "yolov8"
    assert health["models"]["detection"]["version"].endswith("food-region-yolov8n.pt")
    assert health["models"]["classification"]["device"] == os.environ.get(
        "LABELLENS_TEST_DEVICE", health["models"]["classification"]["device"]
    )


def test_upload_errors_keep_service_validation(client):
    for route in ("/api/food/meals/scan", "/api/label/extract/label"):
        assert client.post(route).status_code == 422
    damaged = ("broken.png", b"invalid image", "image/png")
    assert client.post("/api/food/meals/scan", files={"image": damaged}).status_code == 400
    assert client.post("/api/label/extract/label", files={"file": damaged}).status_code == 400
    for route, field, limit, status in (
        ("/api/food/meals/scan", "image", 10, 400),
        ("/api/label/extract/label", "file", 15, 413),
    ):
        upload = ("oversized.png", b"x" * (limit * 1024 * 1024 + 1), "image/png")
        response = client.post(route, files={field: upload})
        assert response.status_code == status
        assert f"{limit} MB" in response.json()["detail"]


def test_label_preflight_uses_configured_origin(client):
    route = "/api/label/extract/label"
    headers = {"Origin": BASE, "Access-Control-Request-Method": "POST"}
    allowed = client.options(route, headers=headers)
    assert allowed.is_success and allowed.headers["access-control-allow-origin"] == BASE
    rejected = client.options(route, headers={**headers, "Origin": "https://example.com"})
    assert "access-control-allow-origin" not in rejected.headers


def test_label_ocr_rule_analysis_and_history(client):
    account = {"email": f"review-{uuid.uuid4().hex[:10]}@example.com",
               "password": f"Test-{uuid.uuid4().hex}", "name": "Release verification"}
    assert client.post("/api/label/auth/register", json=account).status_code == 201
    login = client.post("/api/label/auth/login", json=account)
    login.raise_for_status()
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    assert client.get("/api/label/profile", headers=headers).is_success
    assert client.get("/api/label/scans", headers=headers).json() == []

    response = client.post("/api/label/extract/label",
                           files={"file": ("label.png", LABEL_PNG.read_bytes(), "image/png")})
    response.raise_for_status()
    extracted = response.json()
    assert "WHEAT BISCUITS" in extracted["ocr_text"]
    assert any("wheat flour" in value.lower() for value in extracted["ingredients"])
    assert extracted["nutrients"]["sugar_g"]["value"] == 28
    assert extracted["nutrients"]["sodium_mg"]["value"] == 820

    payload = {
        "product_name": "Crunchy Wheat Biscuits",
        "basis": "per_100g",
        "nutrients": extracted["nutrients"],
        "ingredients": extracted["ingredients"],
        "allergens": ["Wheat", "Milk"],
        "label_text": extracted["ocr_text"],
        "corrections_confirmed": True,
        "save_to_history": True,
    }
    analysis = client.post("/api/label/analyze/product", json=payload, headers=headers)
    analysis.raise_for_status()
    result = analysis.json()
    assert result["nutrition"]["health_score"]["score"] < 100
    assert result["allergen_analysis"]["declared_allergens"]["matches"]
    assert result["alternatives"]["status"]
    assert "sodium" in str(result["nutrition"]).lower()
    assert client.get("/api/label/additives/knowledge-base").is_success
    question = client.post("/api/label/analyze/product/ask",
                           json={"question": "Does it contain milk?", "context": {
                               "allergen_analysis": result["allergen_analysis"],
                           }})
    question.raise_for_status()
    assert question.json()["status"] == "answered"
    history = client.get("/api/label/scans", params={"limit": 20, "offset": 0}, headers=headers)
    history.raise_for_status()
    assert len(history.json()) == 1
    scan_id = history.json()[0]["id"]
    assert client.get(f"/api/label/scans/{scan_id}", headers=headers).is_success
    assert client.get("/api/label/scans").status_code == 401

    criteria = {"sugar_g": 9, "sugar_unit": "g", "sodium_mg": 100, "sodium_unit": "mg"}
    for name, basis in (("Lower sugar wheat biscuits", "per_100g"), ("Noncomparable drink", "per_100ml")):
        stored = client.post("/api/label/analyze/product", headers=headers, json={
            **criteria, "product_name": name, "basis": basis, "save_to_history": True,
        })
        stored.raise_for_status()
        assert stored.json()["saved_scan_id"]
    compared = client.post("/api/label/analyze/product", headers=headers, json={
        "product_name": payload["product_name"], "basis": "per_100g",
        "sugar_g": 28, "sugar_unit": "g", "sodium_mg": 820, "sodium_unit": "mg",
    })
    compared.raise_for_status()
    alternatives = compared.json()["alternatives"]
    assert alternatives["status"] == "POTENTIAL_ALTERNATIVES"
    assert [item["product"] for item in alternatives["items"]] == ["Lower sugar wheat biscuits"]
    assert {item["basis"] for item in alternatives["items"][0]["improvements"]} == {"per_100g"}
    assert client.get("/api/label/scans", headers=headers).status_code == 200
    assert len(client.get("/api/label/scans", headers=headers).json()) == 3

def test_two_food_scans_can_finish_concurrently(client):
    image = Path(__file__).parents[1] / "food/frontend/samples/thali.jpg"
    payload = image.read_bytes()
    guest = client.post("/api/food/auth/guest")
    guest.raise_for_status()

    def scan(headers):
        response = client.post(
            "/api/food/meals/scan", headers=headers, data={"mode": "mixed"},
            files={"image": ("thali.jpg", payload, "image/jpeg")},
        )
        response.raise_for_status()
        return response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(scan, {"Authorization": "Bearer " + guest.json()["token"]})
        second = executor.submit(scan, {})
        drafts = first.result(), second.result()

    assert drafts[0]["draft_id"] != drafts[1]["draft_id"]
    for draft in drafts:
        assert draft["items"] and client.get(draft["image_url"]).is_success
        assert draft["model_versions"]["classification"].startswith("mobilenet_v3_large:")
        assert draft["model_versions"]["detection"].endswith("food-region-yolov8n.pt")


def test_multiple_label_photos_keep_source_evidence_and_withhold_conflicts(client):
    def encode(image):
        content = BytesIO()
        image.save(content, format="PNG")
        return content.getvalue()

    with Image.open(LABEL_PNG) as fixture:
        ingredients = encode(fixture.crop((45, 132, 1240, 247)))
        panel = encode(fixture.crop((40, 255, 930, 735)).rotate(90, expand=True))

    conflicting_panel = Image.new("RGB", (900, 400), "white")
    ImageDraw.Draw(conflicting_panel).multiline_text(
        (20, 20), "Nutrition Information Per 100 g\nSodium 120 mg\nProtein 6 g\nTotal Sugars 28 g",
        fill="black", font=ImageFont.load_default(size=42), spacing=20,
    )
    files = [("file", (name, image, "image/png")) for name, image in (
        ("ingredients.png", ingredients), ("panel.png", panel), ("duplicate.png", panel),
        ("conflicting.png", encode(conflicting_panel)),
    )]
    response = client.post("/api/label/extract/label", files=files)
    response.raise_for_status()
    evidence = response.json()
    assert evidence["scan_outcome"] == "review_required"
    assert evidence["photos"][1]["rotation"] == 90
    assert evidence["photos"][2]["duplicate_of"] == 2
    assert "wheat flour" in [item.lower() for item in evidence["ingredients"]]
    assert evidence["nutrients"]["sodium_mg"]["value"] is None
    conflict = next(item for item in evidence["conflicts"] if item["field"] == "nutrients.sodium_mg")
    assert conflict["basis"] == "per_100g"
    assert {(item["value"], item["source_image"]) for item in conflict["alternatives"]} == {(820, 2), (120, 4)}
    analysis = client.post("/api/label/analyze/product", json=evidence)
    analysis.raise_for_status()
    assert analysis.json()["nutrition"]["health_score"]["score"] is None
    evidence.update(
        sodium_mg=120, sodium_unit="mg", sugar_g=28, sugar_unit="g",
        saturated_fat_g=11, saturated_fat_unit="g", corrections_confirmed=True,
    )
    corrected = client.post("/api/label/analyze/product", json=evidence)
    corrected.raise_for_status()
    assert corrected.json()["nutrition"]["health_score"]["score"] is not None
