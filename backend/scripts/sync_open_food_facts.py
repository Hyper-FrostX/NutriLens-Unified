"""Fetch a small, reviewable Open Food Facts category batch as JSONL.

The export stays separate from the curated application catalog. To make a
record recommendable, a curator must add a reviewed_on date and pass the file
through the application's existing product import service.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.schemas.catalog import canonical_gtin

API = "https://world.openfoodfacts.org/api/v2/search"
FIELDS = ",".join((
    "code", "product_name", "brands", "categories_tags", "categories_tags_en",
    "quantity", "serving_size", "countries_tags", "nutriments",
    "ingredients_text", "allergens_tags", "traces_tags", "labels_tags_en", "last_modified_t",
    "completeness", "image_front_url",
))
CATEGORIES = {
    "biscuits": "en:biscuits", "potato chips": "en:potato-chips",
    "savory snacks": "en:appetizers", "chocolate": "en:chocolates",
    "soft drinks": "en:carbonated-drinks", "juice": "en:fruit-juices",
    "milk": "en:milks", "yogurt": "en:yogurts", "paneer": "en:paneer",
    "breakfast cereals": "en:breakfast-cereals", "instant noodles": "en:instant-noodles",
    "protein bars": "en:protein-bars", "protein powder": "en:protein-powders",
    "table sauces": "en:ketchups",
}
NUTRIENTS = {
    "energy": ("energy-kcal", "kcal", 950),
    "carbohydrates": ("carbohydrates", "g", 100),
    "sugar": ("sugars", "g", 100), "added_sugar": ("added-sugars", "g", 100),
    "sodium": ("sodium", "g", 100), "salt": ("salt", "g", 100),
    "saturated_fat": ("saturated-fat", "g", 100), "trans_fat": ("trans-fat", "g", 100),
    "total_fat": ("fat", "g", 100), "protein": ("proteins", "g", 100),
    "fiber": ("fiber", "g", 100),
}


def _amount(value, maximum):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return amount if amount.is_finite() and 0 <= amount <= maximum else None


def normalize_product(product: dict, category: str, *, api_environment: str = "production") -> dict | None:
    """Return one provenance-rich review record; incomplete data remains absent."""
    name = re.sub(r"\s+", " ", str(product.get("product_name") or "")).strip()
    barcode = str(product.get("code") or "").strip()
    if not name or canonical_gtin(barcode) is None:
        return None
    markets = product.get("countries_tags") or []
    if not any(str(tag).casefold().split(":")[-1] == "india" for tag in markets):
        return None
    raw = product.get("nutriments") if isinstance(product.get("nutriments"), dict) else {}
    metrics = {}
    for key, (field, unit, maximum) in NUTRIENTS.items():
        source_unit = str(raw.get(f"{field}_unit") or unit).casefold()
        unit = source_unit if source_unit in {"g", "mg", "kcal", "kj"} else unit
        field_max = 100_000 if key == "sodium" and unit == "mg" else maximum
        amount = _amount(raw.get(f"{field}_100g"), field_max)
        basis = "per_100g"
        if amount is None and category in {"soft drinks", "juice", "milk"}:
            amount = _amount(raw.get(f"{field}_100ml"), field_max)
            basis = "per_100ml"
        if amount is not None:
            metrics[key] = {"amount": str(amount), "unit": unit, "basis": basis}
    # Recommendation candidates need multiple comparable values, including a
    # priority nutrient, before a curator should spend time reviewing them.
    if len(metrics) < 4 or not set(metrics).intersection({"sugar", "sodium", "saturated_fat", "protein"}):
        return None
    completeness = _amount(product.get("completeness"), 1)
    if completeness is None or completeness < Decimal("0.70"):
        return None
    updated = product.get("last_modified_t")
    retrieved = datetime.now(UTC).date().isoformat()
    def tags(key):
        return [
            re.sub(r"[-_]+", " ", str(tag).split(":", 1)[-1]).strip().title()
            for tag in product.get(key, []) if isinstance(tag, str)
        ]
    return {
        "product_name": name, "brand": product.get("brands") or None,
        "barcode": barcode, "category": category,
        "quantity": product.get("quantity") or None,
        "serving_size": product.get("serving_size") or None,
        "markets": markets,
        "category_tags": product.get("categories_tags_en") or [],
        "nutrients": metrics,
        "ingredients": product.get("ingredients_text") or None,
        # Empty community declarations mean "not recorded", not "free of".
        "allergens": tags("allergens_tags") or None,
        "may_contain": tags("traces_tags") or None,
        "image_url": product.get("image_front_url") or None,
        "source_name": "Open Food Facts (India community data)",
        "source_product_id": barcode,
        "source_url": f"https://world.openfoodfacts.org/product/{barcode}",
        "source_license": "Open Food Facts: ODbL (database); DbCL (contents)",
        "data_license": "Open Database License (ODbL)",
        "image_license": "CC BY-SA; attribution and share-alike apply",
        "verification_level": "community",
        "retrieved_on": retrieved,
        "source_metadata": {
            "provider": "Open Food Facts", "markets": markets,
            "category_tags": product.get("categories_tags_en") or [],
            "dietary_label_tags": product.get("labels_tags_en") or [],
            "package_quantity": product.get("quantity") or None,
            "variant": name, "completeness": float(completeness),
            "retrieved_on": retrieved, "image_url_withheld_from_display": product.get("image_front_url") or None,
            "api_environment": api_environment,
            "data_license": "ODbL / Database Contents License", "image_license": "CC BY-SA",
        },
        "source_updated_at": datetime.fromtimestamp(int(updated), UTC).isoformat() if str(updated or "").isdigit() else None,
        "completeness": product.get("completeness"),
        "reviewed_on": None,
        "record_state": "review_required",
    }


def fetch_category(client: httpx.Client, category: str, limit: int, *, api_url: str = API, delay: float = 6.2):
    """Fetch one category with a conservative gap between rate-limited searches."""
    products, seen, scanned = [], set(), 0
    page_size = min(100, max(limit, 20))
    page = 1
    while len(products) < limit:
        if page > 1:
            time.sleep(delay)
        response = client.get(api_url, params={
            "categories_tags_en": CATEGORIES[category], "countries_tags_en": "india",
            "fields": FIELDS, "page": page, "page_size": page_size,
        })
        response.raise_for_status()
        payload = response.json()
        batch = payload.get("products", [])
        scanned += len(batch)
        if not batch:
            break
        for item in batch:
            environment = "staging" if ".net/" in api_url else "production"
            candidate = normalize_product(item, category, api_environment=environment)
            if candidate and candidate["barcode"] not in seen:
                seen.add(candidate["barcode"])
                products.append(candidate)
                if len(products) >= limit:
                    break
        if len(batch) < page_size:
            break
        page += 1
    return products, scanned


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--category", choices=sorted(CATEGORIES), action="append")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--limit-per-category", type=int, default=25)
    parser.add_argument("--user-agent", help="AppName/version (contact email)")
    parser.add_argument("--api-base", default="https://world.openfoodfacts.org",
                        choices=("https://world.openfoodfacts.org", "https://world.openfoodfacts.net"))
    parser.add_argument("--staging-auth", action="store_true",
                        help="Use documented staging credentials with the official .net staging API")
    parser.add_argument("--apply-file", type=Path, help="Import a curator-reviewed JSONL export")
    parser.add_argument("--database-url", help="Explicit target SQLAlchemy URL; never defaults to user state")
    parser.add_argument("--reviewed-on", help="Optional human verification date; omitted for community records")
    args = parser.parse_args()
    if args.apply_file:
        if not args.database_url:
            parser.error("--apply-file requires an explicit --database-url")
        from datetime import date

        from sqlalchemy.orm import Session, sessionmaker

        from app.database.config import build_engine
        from app.schemas.catalog import ProductImportInput, ProductImportNutrient
        from app.services.product_import import import_product_record

        engine = build_engine(args.database_url)
        factory = sessionmaker(bind=engine, class_=Session, expire_on_commit=False)
        reviewed_on = date.fromisoformat(args.reviewed_on) if args.reviewed_on else None
        created = updated = rejected = 0
        try:
            with factory() as session:
                for line in args.apply_file.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    if row.get("record_state") != "review_required":
                        rejected += 1
                        continue
                    try:
                        imported = ProductImportInput(
                            product_name=row["product_name"], brand=row.get("brand"),
                            barcode=row["barcode"], category=row["category"],
                            barcode_source_url=row["source_url"],
                            serving_size_text=row.get("serving_size"),
                            ingredients_text=row.get("ingredients"),
                            declared_allergens=row.get("allergens") or None,
                            may_contain=row.get("may_contain") or None,
                            nutrients=[ProductImportNutrient(
                                nutrient_name=name, amount=value["amount"], unit=value["unit"], basis=value["basis"],
                            ) for name, value in row["nutrients"].items()],
                            source_name=row["source_name"], source_product_id=row["source_product_id"],
                            source_url=row["source_url"], source_license=row["source_license"],
                            source_updated_at=row.get("source_updated_at"), verified_on=reviewed_on,
                            verification_level=row.get("verification_level", "community"),
                            source_metadata=row.get("source_metadata"),
                        )
                        result = import_product_record(session, imported)
                        created += result.status == "CREATED"
                        updated += result.status == "UPDATED"
                    except (KeyError, ValueError, TypeError):
                        rejected += 1
                session.commit()
        finally:
            engine.dispose()
        print(f"Imported {created} new and updated {updated}; rejected {rejected} review records.")
        return
    if not args.category or not args.output or not args.user_agent:
        parser.error("export requires --category, --output, and a contactable --user-agent")
    if args.staging_auth and args.api_base != "https://world.openfoodfacts.net":
        parser.error("--staging-auth is valid only with the official .net staging API")
    if not 1 <= args.limit_per_category <= 100:
        parser.error("--limit-per-category must be between 1 and 100")
    if not re.match(r"^.+/\S+\s+\([^()@\s]+@[^()\s]+\)$", args.user_agent):
        parser.error("--user-agent must include a version and contact email")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    provider_records = 0
    with httpx.Client(timeout=20, headers={"User-Agent": args.user_agent},
                      auth=("off", "off") if args.staging_auth else None, trust_env=False) as client:
        for index, category in enumerate(dict.fromkeys(args.category)):
            if index:
                time.sleep(6.2)
            category_rows, scanned = fetch_category(client, category, args.limit_per_category,
                                                    api_url=args.api_base + "/api/v2/search", delay=6.2)
            rows.extend(category_rows)
            provider_records += scanned
    from collections import defaultdict

    from app.services.product_categories import identify_product_category

    grouped = defaultdict(list)
    for row in rows:
        grouped[row["barcode"]].append(row)
    unique, collisions, duplicate_count = [], [], 0
    for code, records in grouped.items():
        # Category searches overlap (for example, "snacks" and "potato chips").
        # Keep a repeated GTIN only when its printed identity selects one type.
        inferred = identify_product_category(None, records[0]["product_name"])
        compatible = [row for row in records if row["category"] == inferred] if inferred else records
        identities = {
            (row["product_name"].casefold(), (row["brand"] or "").casefold())
            for row in compatible
        }
        categories = {row["category"] for row in compatible}
        if not compatible or len(identities) > 1 or len(categories) > 1:
            collisions.append({"barcode": code, "records": records})
            continue
        unique.append(compatible[0])
        duplicate_count += len(records) - 1
    rows = unique
    with args.output.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    summary = {
        "provider": "Open Food Facts", "api_environment": "staging" if ".net" in args.api_base else "production",
        "categories_requested": list(dict.fromkeys(args.category)), "provider_records_seen": provider_records,
        "quality_accepted_before_deduplication": len(rows) + duplicate_count + sum(
            len(collision["records"]) for collision in collisions
        ),
        "duplicate_records_removed": duplicate_count,
        "conflicting_barcode_groups_quarantined": len(collisions),
        "conflicting_records_quarantined": sum(len(collision["records"]) for collision in collisions),
        "exported_unique_records": len(rows), "export_path": str(args.output),
    }
    args.output.with_suffix(args.output.suffix + ".summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8",
    )
    print(json.dumps(summary))
    print("Records remain outside the recommendation catalog until reviewed and imported.")


if __name__ == "__main__":
    main()
