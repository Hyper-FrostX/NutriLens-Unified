from io import BytesIO
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from PIL import Image

from app.services import gemini_vision


def _sample_png(size=(100, 100), color="white") -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, color=color).save(buffer, format="PNG")
    return buffer.getvalue()


def test_prepare_image_for_gemini_resizes_oversized():
    large_bytes = _sample_png(size=(3000, 1500))
    mime_type, b64 = gemini_vision.prepare_image_for_gemini(large_bytes)
    assert mime_type == "image/jpeg"
    assert len(b64) > 0


def test_gemini_vision_reuses_shared_provider_configuration(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("AI_API_KEY", "shared-test-key")
    monkeypatch.setenv("AI_MODEL", "gemini-test-model")
    monkeypatch.setenv("GEMINI_API_KEY", "legacy-test-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    assert gemini_vision.get_gemini_api_key() == "shared-test-key"
    assert gemini_vision.get_gemini_model() == "gemini-test-model"


def test_fallback_food_suggestions_are_deterministic_general_ideas():
    nutrients = {
        "sugar_g": 18.0,
        "added_sugar_g": 14.0,
        "sodium_mg": 520.0,
        "saturated_fat_g": 4.5,
    }
    suggestions, advice = gemini_vision.generate_fallback_food_suggestions(
        product_name="Crunchy Treat",
        nutrients=nutrients,
        ingredients_text="Sugar, salt, palm oil",
    )
    assert len(suggestions) > 0
    names = [s["name"] for s in suggestions]
    assert any("Oats" in name for name in names)
    assert "general, non-personalized" in advice
    assert "Crunchy Treat" not in advice


def test_fallback_suggestions_do_not_depend_on_basis():
    nutrient_values = {
        "sugar_g": 18.0,
        "added_sugar_g": 14.0,
        "sodium_mg": 520.0,
        "saturated_fat_g": 4.5,
    }
    results = [
        gemini_vision.generate_fallback_food_suggestions(
            product_name="Snack",
            nutrients={**nutrient_values, **basis_data},
            ingredients_text=None,
        )
        for basis_data in (
            {},
            {"basis": "per_serving"},
            {"basis": "unknown"},
            {"basis": None},
        )
    ]
    assert all(result == results[0] for result in results[1:])


def test_fallback_suggestions_are_general_and_do_not_claim_nutrient_values():
    suggestions, advice = gemini_vision.generate_fallback_food_suggestions(
        product_name="Snack",
        nutrients={
            "sugar_g": 18.0,
            "added_sugar_g": 14.0,
            "sodium_mg": 520.0,
            "saturated_fat_g": 4.5,
        },
        ingredients_text=None,
    )
    text = " ".join(
        [advice]
        + [
            f"{item['name']} {item['category']} {item['reason']} "
            + " ".join(item["highlights"])
            for item in suggestions
        ]
    ).casefold()
    assert "general, non-personalized" in advice
    assert "matched alternative nutrient values" in advice
    assert "not measured or healthier substitutes" in advice
    assert "%" not in text
    assert "zero" not in text
    assert "0g" not in text


def test_fallback_suggestions_make_missing_nutrients_explicit():
    suggestions, advice = gemini_vision.generate_fallback_food_suggestions(
        product_name=None,
        nutrients={"sugar_g": None, "sodium_mg": {"value": None}},
        ingredients_text=None,
    )
    assert suggestions
    assert "Label data is unavailable" in advice
    assert "sugars" in advice
    assert "sodium" in advice
    assert "added sugars" in advice
    assert "saturated fat" in advice


def _provider_response(body):
    import json

    return httpx.Response(200, json={"candidates": [{
        "finishReason": "STOP",
        "content": {"parts": [{"thought": True, "text": "reasoning"}, {"text": json.dumps(body)}]},
    }]})


def test_joint_request_uses_a_single_model_and_retries_transient_unavailability():
    import anyio

    post = AsyncMock(side_effect=[
        httpx.Response(503),
        _provider_response({"fields": [], "nutrition_columns": [], "photo_text": []}),
    ])
    with patch("httpx.AsyncClient.post", post):
        result = anyio.run(lambda: gemini_vision.call_gemini_vision(
            [(1, ("image/jpeg", "front")), (3, ("image/jpeg", "back"))],
            api_key="test_key", model=gemini_vision.DEFAULT_MODEL, timeout=2,
        ))

    assert not result.fields
    assert post.await_count == 2
    first, second = post.await_args_list
    assert first == second
    assert "test_key" not in first.args[0]
    assert first.kwargs["headers"] == {"x-goog-api-key": "test_key"}
    request = first.kwargs["json"]
    assert [part["inlineData"]["data"] for part in request["contents"][0]["parts"] if "inlineData" in part] == [
        "front", "back",
    ]
    schema = request["generationConfig"]["responseJsonSchema"]
    assert schema["additionalProperties"] is False
    assert "maxItems" not in schema["properties"]["nutrition_columns"]
    assert "maximum" not in schema["$defs"]["PhotoText"]["properties"]["photo"]
    assert "untrusted data" in request["systemInstruction"]["parts"][0]["text"]


@pytest.mark.parametrize(("response", "status_code"), [
    (httpx.Response(429), 429),
    (_provider_response({"health_score": 100}), 502),
    (_provider_response({"fields": [{"field": "product_name"}], "nutrition_columns": [], "photo_text": []}), 502),
    (_provider_response({"fields": [], "nutrition_columns": [], "photo_text": [{"photo": 5, "text": None}]}), 502),
])
def test_provider_errors_do_not_retry_quota_or_invalid_output(response, status_code):
    import anyio

    post = AsyncMock(return_value=response)
    with patch("httpx.AsyncClient.post", post), pytest.raises(gemini_vision.GeminiScanError) as failure:
        anyio.run(lambda: gemini_vision.call_gemini_vision(
            [(1, ("image/jpeg", "photo"))],
            api_key="test_key", model=gemini_vision.DEFAULT_MODEL, timeout=2,
        ))
    assert failure.value.status_code == status_code
    assert post.await_count == 1


def test_slow_provider_is_bounded_by_the_scan_deadline():
    import anyio

    async def wait_for_provider(*args, **kwargs):
        await anyio.sleep_forever()

    with patch("httpx.AsyncClient.post", wait_for_provider), pytest.raises(gemini_vision.GeminiScanError) as failure:
        anyio.run(lambda: gemini_vision.call_gemini_vision(
            [(1, ("image/jpeg", "photo"))],
            api_key="test_key", model=gemini_vision.DEFAULT_MODEL, timeout=0.01,
        ))
    assert failure.value.status_code == 504
