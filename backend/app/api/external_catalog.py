from fastapi import APIRouter, HTTPException

from app.services.open_food_facts import lookup_barcode

router = APIRouter(prefix="/catalog", tags=["supplementary catalog"])


@router.get("/barcode/{barcode}")
async def get_external_product(barcode: str):
    """Optional external suggestion. Data is never merged into scan evidence."""
    try:
        product = await lookup_barcode(barcode)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"provider": "open_food_facts", "available": product is not None, "product": product}
