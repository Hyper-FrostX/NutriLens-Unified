"""Optional, provenance-preserving Open Food Facts barcode lookups."""
from __future__ import annotations

import asyncio
import os
import re
import time
from collections import OrderedDict
from typing import Any

import httpx

_FIELDS = "code,product_name,brands,categories,quantity,serving_size,countries_tags,nutriments,ingredients_text,allergens,allergens_tags,traces,additives_tags,image_front_url,last_modified_t,completeness"
_cache: OrderedDict[str, tuple[float, dict[str, Any] | None]] = OrderedDict()
_locks: dict[str, asyncio.Lock] = {}


def _valid_gtin(value: str) -> bool:
    if not re.fullmatch(r"\d{8}|\d{12,14}", value):
        return False
    digits = [int(char) for char in value]
    check = digits.pop()
    total = sum(d * (3 if (len(digits) - i) % 2 else 1) for i, d in enumerate(digits))
    return (10 - total % 10) % 10 == check


def _normalize(product: dict[str, Any]) -> dict[str, Any]:
    return {
        "barcode": product.get("code"), "name": product.get("product_name"),
        "brand": product.get("brands"), "category": product.get("categories"),
        "quantity": product.get("quantity"), "serving_size": product.get("serving_size"),
        "markets": product.get("countries_tags", []), "nutrition": product.get("nutriments", {}),
        "ingredients": product.get("ingredients_text"), "allergens": product.get("allergens"),
        "allergen_tags": product.get("allergens_tags", []), "traces": product.get("traces"),
        "additives": product.get("additives_tags", []), "image_url": product.get("image_front_url"),
        "modified_at": product.get("last_modified_t"), "completeness": product.get("completeness"),
        "source": "Open Food Facts", "source_url": f"https://world.openfoodfacts.org/product/{product.get('code')}",
        "data_license": "ODbL / Database Contents License; verify terms before redistribution",
        "image_license": "CC BY-SA; image reuse requires attribution and share-alike compliance",
    }


async def lookup_barcode(barcode: str) -> dict[str, Any] | None:
    """Return supplementary catalog data; unavailable providers fail closed."""
    if not _valid_gtin(barcode):
        raise ValueError("Invalid GTIN barcode")
    if os.getenv("OPEN_FOOD_FACTS_ENABLED", "false").lower() not in {"1", "true", "yes"}:
        return None
    now = time.monotonic()
    cached = _cache.get(barcode)
    if cached and cached[0] > now:
        _cache.move_to_end(barcode)
        return cached[1]
    lock = _locks.setdefault(barcode, asyncio.Lock())
    async with lock:
        cached = _cache.get(barcode)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        timeout = max(1.0, min(float(os.getenv("OPEN_FOOD_FACTS_TIMEOUT_SECONDS", "3")), 10.0))
        headers = {"User-Agent": os.getenv("OPEN_FOOD_FACTS_USER_AGENT", "LabelLens/1.0 (contact: configure OPEN_FOOD_FACTS_USER_AGENT)")}
        result = None
        try:
            async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
                for attempt in range(2):
                    response = await client.get(f"https://world.openfoodfacts.org/api/v3.6/product/{barcode}.json", params={"fields": _FIELDS})
                    if (response.status_code == 429 or response.status_code >= 500) and attempt == 0:
                        retry_after = min(float(response.headers.get("Retry-After", "1")), 2.0)
                        await asyncio.sleep(max(0, retry_after))
                        continue
                    response.raise_for_status()
                    payload = response.json()
                    if (payload.get("status") == 1 or payload.get("status") == "success") and isinstance(payload.get("product"), dict):
                        result = _normalize(payload["product"])
                    break
        except (httpx.HTTPError, ValueError, TypeError):
            return None
        ttl = 3600 if result else 300
        _cache[barcode] = (time.monotonic() + ttl, result)
        _cache.move_to_end(barcode)
        while len(_cache) > 512:
            _cache.popitem(last=False)
        return result
