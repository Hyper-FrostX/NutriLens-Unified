import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Product, ProductNutrient
from app.schemas.catalog import ProductImportInput, canonical_gtin


class ProductImportConflict(Exception):
    """Raised when source identity or barcode matches conflicting catalog rows."""


def _reference_verification_level(data: ProductImportInput) -> str:
    """Classify bundled reference rows by the evidence provider recorded on them."""
    explicit = data.verification_level
    if explicit:
        return explicit
    source_license = (data.source_license or "").casefold()
    source_host = (urlparse(str(data.source_url)).hostname or "").casefold()
    if "manufacturer label facts" in source_license and "openfoodfacts" not in source_host:
        return "manufacturer"
    if "openfoodfacts" in source_host or "open food facts" in source_license:
        return "community"
    return "curated"


@dataclass(frozen=True)
class ProductImportResult:
    product: Product
    status: str


def _barcode_matches(session: Session, barcode: str) -> list[Product]:
    return list(session.scalars(
        select(Product).where(func.ltrim(Product.barcode, "0") == barcode.lstrip("0")).limit(2)
    ))


def import_product_record(
    session: Session,
    data: ProductImportInput,
) -> ProductImportResult:
    """Persist a provider-supplied record while retaining source and license metadata."""
    source_match = session.scalar(
        select(Product).where(
            Product.source_name == data.source_name,
            Product.source_product_id == data.source_product_id,
        )
    )
    barcode_matches = _barcode_matches(session, data.barcode) if data.barcode else []
    if len(barcode_matches) > 1:
        raise ProductImportConflict("Several catalog records have equivalent GTINs.")
    barcode_match = next(iter(barcode_matches), None)
    brand_condition = (
        func.lower(Product.brand) == data.brand.casefold()
        if data.brand
        else Product.brand.is_(None)
    )
    name_match = session.scalar(
        select(Product).where(
            func.lower(Product.product_name) == data.product_name.casefold(),
            brand_condition,
            Product.category == data.category,
        )
    )
    if (
        name_match is not None
        and (source_match is None or name_match.id != source_match.id)
        and (barcode_match is None or name_match.id != barcode_match.id)
    ):
        raise ProductImportConflict(
            "A product with the same name and brand exists without a matching source identity; review before importing."
        )
    if (
        source_match is not None
        and barcode_match is not None
        and source_match.id != barcode_match.id
    ):
        raise ProductImportConflict(
            "Source identity and barcode refer to different catalog products."
        )
    product = source_match or barcode_match
    if product is not None and (
        product.source_name != data.source_name
        or product.source_product_id != data.source_product_id
    ):
        raise ProductImportConflict(
            "The barcode already belongs to a different source record; review before merging."
        )
    status = "UPDATED" if product is not None else "CREATED"
    if product is None:
        product = Product(
            product_name=data.product_name,
            source_name=data.source_name,
            source_product_id=data.source_product_id,
        )
        session.add(product)

    product.product_name = data.product_name
    product.brand = data.brand
    product.barcode = data.barcode
    product.barcode_source_url = str(data.barcode_source_url) if data.barcode_source_url else None
    product.category = data.category
    product.image_url = str(data.image_url) if data.image_url else None
    product.serving_size_text = data.serving_size_text
    product.ingredients_text = data.ingredients_text
    product.declared_allergens = data.declared_allergens
    product.may_contain = data.may_contain
    product.source_name = data.source_name
    product.source_product_id = data.source_product_id
    product.source_url = str(data.source_url)
    product.source_license = data.source_license
    product.source_updated_at = data.source_updated_at
    product.verified_on = data.verified_on
    product.verification_level = data.verification_level
    product.source_metadata = data.source_metadata
    session.flush()

    session.execute(
        delete(ProductNutrient).where(
            ProductNutrient.product_id == product.id
        )
    )
    session.flush()
    session.expire(product, ["nutrients"])
    product.nutrients.extend(
        ProductNutrient(
            nutrient_name=item.nutrient_name,
            amount=item.amount,
            unit=item.unit,
            basis=item.basis,
        )
        for item in data.nutrients
    )
    session.flush()
    return ProductImportResult(product=product, status=status)



def seed_reference_products(session: Session) -> int:
    """Insert the bundled labels while retaining existing product records."""
    from app.data.reference_products import REFERENCE_PRODUCTS

    sources = {item.source_name for item in REFERENCE_PRODUCTS}
    existing = {
        (product.source_name, product.source_product_id): product
        for product in session.scalars(select(Product).where(Product.source_name.in_(sources)))
    }
    inserted = 0
    for record in REFERENCE_PRODUCTS:
        previous = existing.get((record.source_name, record.source_product_id))
        if previous is not None:
            if previous.barcode is None and record.barcode and not _barcode_matches(session, record.barcode):
                previous.barcode = record.barcode
            if previous.barcode_source_url is None and record.barcode_source_url and (
                canonical_gtin(previous.barcode) == canonical_gtin(record.barcode)
            ):
                previous.barcode_source_url = str(record.barcode_source_url)
            if previous.verified_on is None:
                previous.verified_on = record.verified_on
            if previous.verification_level is None:
                previous.verification_level = _reference_verification_level(record)
            continue
        try:
            with session.begin_nested():
                import_product_record(
                    session,
                    record.model_copy(update={
                        "verification_level": _reference_verification_level(record),
                    }),
                )
        except ProductImportConflict:
            # The database may already contain a separately imported version of this label.
            continue
        except IntegrityError:
            if session.scalar(select(Product.id).where(
                Product.source_name == record.source_name,
                Product.source_product_id == record.source_product_id,
            )) is None:
                raise
            continue
        inserted += 1
    session.commit()
    return inserted


def seed_community_products(session: Session) -> int:
    """Idempotently load the bundled, clearly labeled community catalog."""
    from app.schemas.catalog import ProductImportInput

    path = Path(__file__).resolve().parents[1] / "data" / "open_food_facts_community.jsonl"
    if not path.is_file():
        return 0
    inserted = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = ProductImportInput.model_validate(json.loads(line))
        try:
            with session.begin_nested():
                result = import_product_record(session, record)
                inserted += result.status == "CREATED"
        except ProductImportConflict:
            continue
        except IntegrityError:
            if session.scalar(select(Product.id).where(
                Product.source_name == record.source_name,
                Product.source_product_id == record.source_product_id,
            )) is None:
                raise
    session.commit()
    return inserted
