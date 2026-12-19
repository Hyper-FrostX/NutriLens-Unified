import json
import math
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.schemas.catalog import validated_gtin
from app.schemas.personalized_analysis import PersonalizedAnalysisInput
from app.schemas.profile import (
    AllergenChoice,
    DietaryPreference,
    HealthConditionChoice,
    NutritionGoal,
)


class AdditionalNutrientInput(BaseModel):
    value: float | None = Field(default=None, ge=0)
    unit: str = Field(min_length=1, max_length=20)

    @field_validator("value")
    @classmethod
    def validate_finite_value(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("Additional nutrient values must be finite.")
        return value


class ScanPreferences(BaseModel):
    health_conditions: list[HealthConditionChoice] = Field(default_factory=list, max_length=15)
    allergens: list[AllergenChoice] = Field(default_factory=list, max_length=10)
    dietary_preferences: list[DietaryPreference] = Field(default_factory=list, max_length=4)
    nutrition_goals: list[NutritionGoal] = Field(default_factory=list, max_length=6)


class ProductAnalysisInput(PersonalizedAnalysisInput):
    product_name: str | None = Field(default=None, max_length=200)
    brand: str | None = Field(default=None, max_length=120)
    barcode: str | None = Field(default=None, max_length=20)
    dietary_declaration: str | None = Field(default=None, max_length=100)
    net_quantity: str | None = Field(default=None, max_length=60)
    servings_per_package: str | None = Field(default=None, max_length=60)
    product_category: str | None = Field(default=None, max_length=120)
    additive_identifiers: list[Annotated[str, StringConstraints(
        max_length=30,
        pattern=r"(?i)^(?:INS\s*[-:]?\s*|E\s*[- ]?)?[0-9]{3,4}[a-z]?(?:\s*\([ivx]+\))?$",
    )]] = Field(default_factory=list, max_length=100)
    label_text: str | None = Field(default=None, max_length=20000)
    label_corrections: dict[str, Any] = Field(default_factory=dict, max_length=100)
    corrections_confirmed: bool = False
    extraction_metadata: dict[str, Any] | None = None
    symbol_review: Literal[
        "VEGETARIAN",
        "NON_VEGETARIAN",
        "REJECTED",
        "NEEDS_MANUAL_REVIEW",
    ] | None = None
    explanation_level: Literal["brief", "standard", "detailed"] = "standard"
    recommendation_goal: Literal[
        "balanced",
        "lower_sugar",
        "lower_sodium",
        "lower_saturated_fat",
        "higher_protein",
        "higher_fiber",
        "lower_calories",
    ] = "balanced"
    save_to_history: bool = False
    scan_preferences: ScanPreferences | None = None
    additional_nutrients: dict[str, AdditionalNutrientInput] = Field(
        default_factory=dict,
        max_length=50,
    )

    @model_validator(mode="before")
    @classmethod
    def use_structured_label_fields(cls, value):
        if not isinstance(value, dict):
            return value
        data = dict(value)
        for name in ("brand", "barcode", "net_quantity", "servings_per_package", "dietary_declaration"):
            if isinstance(data.get(name), dict):
                data[name] = data[name].get("value")
        if isinstance(data.get("additive_identifiers"), dict):
            data["additive_identifiers"] = data["additive_identifiers"].get("value") or []
        if isinstance(data.get("validation"), dict):
            data.setdefault("extraction_metadata", {
                key: data[key] for key in ("validation", "processing", "ocr_quality") if isinstance(data.get(key), dict)
            })
        if "additional_nutrients" not in data and isinstance(data.get("nutrients"), dict):
            primary = {"sugar_g", "added_sugar_g", "sodium_mg", "saturated_fat_g"}
            data["additional_nutrients"] = {
                key: {"value": item["value"], "unit": item["unit"]}
                for key, item in data["nutrients"].items()
                if key not in primary and isinstance(item, dict) and item.get("value") is not None and item.get("unit")
            }
        return data

    @field_validator("product_name")
    @classmethod
    def normalize_product_name(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @field_validator("barcode")
    @classmethod
    def validate_barcode(cls, value: str | None) -> str | None:
        return validated_gtin(value) if value is not None else None

    @field_validator("additional_nutrients")
    @classmethod
    def validate_additional_nutrient_names(
        cls,
        value: dict[str, AdditionalNutrientInput],
    ) -> dict[str, AdditionalNutrientInput]:
        if any(not name.strip() or len(name) > 80 for name in value):
            raise ValueError("Additional nutrient names must be 1-80 characters.")
        return value

    @field_validator("label_corrections", "extraction_metadata")
    @classmethod
    def validate_label_metadata_size(cls, value):
        if value is None:
            return value
        try:
            serialized = json.dumps(value, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as error:
            raise ValueError("Label correction metadata must contain JSON values.") from error
        if len(serialized) > 50_000:
            raise ValueError("Label correction metadata must be no larger than 50,000 characters.")
        return value


class ProductQuestionInput(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    context: dict[str, Any] = Field(default_factory=dict)
    explanation_level: Literal["brief", "standard", "detailed"] = "standard"
    allow_external: bool = False

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Question must not be blank.")
        return value

    @field_validator("context")
    @classmethod
    def limit_context_size(cls, value: dict[str, Any]) -> dict[str, Any]:
        try:
            serialized = json.dumps(value, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as error:
            raise ValueError("Context must contain JSON-compatible values.") from error
        if len(serialized) > 50_000:
            raise ValueError("Context must be no larger than 50,000 characters.")
        return value
