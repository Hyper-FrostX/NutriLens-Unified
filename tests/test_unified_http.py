"""Exercise the running LabelLens release over its public URL."""

import os
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest
from PIL import Image, ImageDraw, ImageFont

LABEL_PNG = Path(__file__).parent / "fixtures" / "packaged-label.png"
BASE = os.environ.get("LABELLENS_TEST_URL", "").rstrip("/")


@pytest.fixture(scope="module", autouse=True)
def require_verification_gateway():
    url = urlsplit(BASE)
    if (url.scheme != "http" or url.hostname != "127.0.0.1" or not url.port
            or url.username is not None or url.path or url.query or url.fragment):
        pytest.exit("Set LABELLENS_TEST_URL to a local gateway started with --verification-state.", returncode=2)
    with httpx.Client(base_url=BASE, timeout=5, trust_env=False) as client:
        response = client.get("/api/health")
        if (not response.is_success
                or response.json().get("verification") is not True
                or response.json().get("runtime_mode") != "verification"):
            pytest.exit("HTTP tests require a gateway started with --verification-state.", returncode=2)


@pytest.fixture
def client():
    with httpx.Client(base_url=BASE, timeout=90, trust_env=False) as session:
        yield session


def test_public_homepage_and_spa_routes(client):
    home = client.get("/")
    assert home.status_code == 200 and "<title>LabelLens</title>" in home.text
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
    assert manifest.json()["name"] == "LabelLens"
    assert any(shortcut["url"] == "/label-scanning" for shortcut in manifest.json()["shortcuts"])
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    worker = client.get("/sw.js")
    assert worker.is_success and worker.headers["service-worker-allowed"] == "/"
    for missing in ("/assets", "/assets/missing.js", "/samples/missing.jpg", "/missing.css"):
        assert client.get(missing).status_code == 404


def test_backend_namespaces(client):
    assert client.get("/api/unknown").status_code == 404
    assert client.get("/api/food/unknown").status_code == 404
    assert client.get("/api/label/unknown").status_code == 404
    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["runtime_mode"] == "verification"
    assert health["verification"] is True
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

    # Use a distinct goal and amount so catalog additions cannot displace the saved candidate.
    criteria = {
        "sugar_g": 9, "sugar_unit": "g", "sodium_mg": 100, "sodium_unit": "mg",
        "additional_nutrients": {"protein_g": {"value": 30, "unit": "g"}},
    }
    for name, basis in (("Lower sugar wheat biscuits", "per_100g"), ("Noncomparable drink", "per_100ml")):
        stored = client.post("/api/label/analyze/product", headers=headers, json={
            **criteria, "product_name": name, "basis": basis, "save_to_history": True, "corrections_confirmed": True,
        })
        stored.raise_for_status()
        assert stored.json()["saved_scan_id"]
    compared = client.post("/api/label/analyze/product", headers=headers, json={
        "product_name": payload["product_name"], "basis": "per_100g",
        "sugar_g": 28, "sugar_unit": "g", "sodium_mg": 820, "sodium_unit": "mg",
        "recommendation_goal": "higher_protein",
        "additional_nutrients": {"protein_g": {"value": 20, "unit": "g"}},
    })
    compared.raise_for_status()
    alternatives = compared.json()["alternatives"]
    assert alternatives["status"] == "POTENTIAL_ALTERNATIVES"
    names = [item["product"] for item in alternatives["items"]]
    assert "Lower sugar wheat biscuits" in names
    assert any(item["source_provenance"] != "user_saved_analysis" for item in alternatives["items"])
    assert "Noncomparable drink" not in names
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
    partial_score = analysis.json()["nutrition"]["health_score"]
    assert partial_score["score"] == 65
    assert partial_score["missing_categories"] == ["sodium or salt"]
    evidence.update(
        sodium_mg=120, sodium_unit="mg", sugar_g=28, sugar_unit="g",
        saturated_fat_g=11, saturated_fat_unit="g", corrections_confirmed=True,
    )
    corrected = client.post("/api/label/analyze/product", json=evidence)
    corrected.raise_for_status()
    assert corrected.json()["nutrition"]["health_score"]["score"] is not None



def test_guest_gets_partial_score_allergen_evidence_and_reference_labels(client):
    payload = {
        "product_name": "Crunchy Wheat Biscuits",
        "label_text": (
            "Ingredients: wheat flour, cocoa butter, whey powder. Contains: Milk. "
            "May contain sesame. Made on shared equipment that also processes peanuts."
        ),
        "basis": "per_100g",
        "sugar_g": 28,
        "sugar_unit": "g",
        "additional_nutrients": {"salt_g": {"value": 2.05, "unit": "g"}},
        "extraction_metadata": {"validation": {"score_ready": False}},
        "scan_preferences": {"allergens": ["Peanuts"], "nutrition_goals": ["lower_sodium"]},
    }
    response = client.post("/api/label/analyze/product", json=payload)
    response.raise_for_status()
    report = response.json()
    score = report["nutrition"]["health_score"]
    assert score["score"] == 66
    assert score["data_completeness"]["assessed"] == 2
    assert score["missing_categories"] == ["saturated fat"]
    assert score["factors"][1]["source"] == "derived_from_declared_salt"
    evidence = report["allergen_analysis"]
    assert evidence["declared_allergens"]["matches"][0]["allergen"] == "Dairy"
    assert evidence["may_contain"]["matches"][0]["allergen"] == "Sesame"
    assert evidence["cross_contact"]["matches"][0]["allergen"] == "Peanuts"
    personalized = report["food_intelligence"]["personal_suitability"]["assessments"]
    assert any(item["factor"] == "allergen:Peanuts" and item["status"] == "potential_conflict" for item in personalized)
    alternatives = report["alternatives"]
    assert alternatives["status"] == "POTENTIAL_ALTERNATIVES"
    assert 1 <= len(alternatives["items"]) <= 3
    for candidate in alternatives["items"]:
        assert candidate["source_provenance"]["source_url"].startswith("https://")
        sodium = next(item for item in candidate["improvements"] if item["nutrient"] == "sodium_mg")
        assert sodium["alternative_value"] < sodium["current_value"] == 820
    assert score["coverage"] == "partial"
    assert score["classification"] is None
    assert score["score_interval"] == {"min": 36, "max": 66}

    corrected = client.post("/api/label/analyze/product", json={
        **payload,
        "corrections_confirmed": True,
        "sugar_g": 0, "sodium_mg": 120, "sodium_unit": "mg",
        "ingredients_text": "oats, cocoa butter",
        "allergens": [], "may_contain": [], "cross_contact": [],
    }).json()
    assert corrected["nutrition"]["health_score"]["score"] == 98
    assert corrected["allergen_analysis"]["status"] == "no_findings"
    assert corrected["alternatives"]["status"] == "POTENTIAL_ALTERNATIVES"
    assert corrected["alternatives"]["items"]
    assert all(item["source_provenance"]["source_url"].startswith("https://")
               for item in corrected["alternatives"]["items"])
    assert all(item["profile_compatibility"] == "NEEDS_REVIEW"
               for item in corrected["alternatives"]["items"])
    assert "Compare biscuits" in corrected["alternatives"]["general_guidance"]



@pytest.mark.parametrize(
    ("title", "category", "basis", "serving", "rows", "expected", "ingredients"),
    [
        ("Rich Tea Classic Biscuits", "biscuits", "per_100g", None,
         ("Energy 1934 kJ / 460 kcal", "Total Fat 15.7 g", "Saturates 7.4 g", "Sugars 18.6 g", "Salt 0.81 g"),
         ("energy_kcal", 460, "kcal"), "Wheat flour, sugar, barley malt extract"),
        ("Lightly Salted Potato Crisps", "potato chips", "per_100g", None,
         ("Energy 526 kcal", "Total Fat 31 g", "Saturates 2.5 g", "Total Sugars 0.4 g", "Salt 0.67 g"),
         ("salt_g", 0.67, "g"), "Potatoes, sunflower oil, rapeseed oil, salt"),
        ("Excellence Dark Chocolate", "chocolate", "per_100g", None,
         ("Energy 584 kcal", "Total Fat 46 g", "Saturates 27 g", "Total Sugars 15 g", "Salt 0.02 g"),
         ("saturated_fat_g", 27, "g"), "Cocoa mass, cocoa butter, demerara sugar"),
        ("Asian Vegetable Ramen", "instant noodles", "per_serving", "1 package (60 g)",
         ("Calories 210", "Total Fat 1 g", "Saturated Fat 0 g", "Total Sugars 2 g", "Sodium 490 mg"),
         ("saturated_fat_g", 0, "g"), "Wheat flour, sea salt, mushroom powder"),
        ("Original Cheerios Cereal", "breakfast cereals", "per_serving", "39 g",
         ("Calories 140", "Total Fat 2.5 g", "Saturated Fat 0.5 g", "Total Sugars 2 g", "Sodium 190 mg"),
         ("sodium_mg", 190, "mg"), "Whole grain oats, corn starch, sugar, salt"),
        ("Cravendale Semi-Skimmed Milk", "milk", "per_100ml", None,
         ("Energy 49 kcal", "Total Fat 1.7 g", "Saturates 1 g", "Total Sugars 4.8 g", "Protein 3.6 g"),
         ("sugar_g", 4.8, "g"), "Milk"),
        ("Coca-Cola Zero Sugar", "soft drinks", "per_100ml", None,
         ("Energy 0.3 kcal", "Total Fat 0 g", "Saturates 0 g", "Total Sugars 0 g", "Salt 0.005 g"),
         ("sugar_g", 0, "g"), "Carbonated water, caramel colour, phosphoric acid, aspartame"),
        ("Cookie Dough Protein Bar", "protein bars", "per_serving", "1 bar (60 g)",
         ("Calories 190", "Total Fat 9 g", "Saturated Fat 3 g", "Total Sugars 1 g", "Sodium 220 mg"),
         ("total_fat_g", 9, "g"), "Milk protein, whey protein, almonds, soy lecithin"),
    ],
)
def test_packaged_food_panel_formats(client, title, category, basis, serving, rows, expected, ingredients):
    """Render transcribed reference label values, then check OCR against the source values."""
    headings = {"per_100g": "Per 100 g", "per_100ml": "Per 100 ml", "per_serving": "Per Serving"}
    lines = [f"Product Name: {title}", f"Ingredients: {ingredients}", "Nutrition Facts"]
    if serving:
        lines.append(f"Serving Size: {serving}")
    lines.extend((headings[basis], *rows))
    image = Image.new("RGB", (1450, 720), "white")
    ImageDraw.Draw(image).multiline_text(
        (30, 25), "\n".join(lines), fill="black", font=ImageFont.load_default(size=35), spacing=16,
    )
    content = BytesIO()
    image.save(content, format="PNG")
    extracted = client.post("/api/label/extract/label", files={"file": ("panel.png", content.getvalue(), "image/png")})
    extracted.raise_for_status()
    label = extracted.json()
    assert label["basis"] == basis
    field, value, unit = expected
    assert (label["nutrients"][field]["value"], label["nutrients"][field]["unit"]) == (value, unit)
    result = client.post("/api/label/analyze/product", json=label)
    result.raise_for_status()
    report = result.json()
    assert report["product"]["category"] == category
    assert report["nutrition"]["health_score"]["status"] == "available"
    assert report["allergen_analysis"]["status"] in {"findings", "no_findings"}



def test_catalog_identification_requires_the_printed_name_and_brand(client):
    exact = client.post("/api/label/analyze/product", json={"label_text": "McVitie's Rich Tea Classic"})
    exact.raise_for_status()
    result = exact.json()
    assert result["product"]["identity_source"] == "catalog_exact_label_match"
    assert result["product"]["category"] == "biscuits"
    assert result["nutrition"]["health_score"]["score"] is None

    partial = client.post("/api/label/analyze/product", json={"label_text": "Rich Tea Classic"})
    partial.raise_for_status()
    assert partial.json()["product"]["identity_source"] is None

    category = client.post("/api/label/analyze/product", json={"label_text": "Tastemaker sachet. Instant noodles."})
    category.raise_for_status()
    assert category.json()["product"]["name"] is None
    assert category.json()["product"]["category"] == "instant noodles"
