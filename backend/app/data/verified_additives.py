"""Codex additive identities and narrowly scoped functions checked on 2026-12-10."""

from datetime import date
from typing import NamedTuple


class CodexAdditive(NamedTuple):
    id: str
    name: str
    ins: str
    e_number: str | None
    category: str
    function: str
    aliases: tuple[str, ...]
    source_url: str


CODEX_REVIEW_DATE = date(2026, 12, 10)
CODEX_SOURCE_NAME = "Codex Alimentarius, General Standard for Food Additives"
CODEX_SCOPE = "Codex identity and food function. Permitted uses depend on the food category and applicable local rules."
_CATEGORY = "https://codex.fao.org/codex-texts/codex-online-databases/gsfa/food-categories/food-category-details?categoryId="
_DETAIL = "https://codex.fao.org/codex-texts/codex-online-databases/gsfa/food-additives-list/food-additive-details?additiveId="
_THICKENERS = _CATEGORY + "b172ded6-249a-f111-b8dc-70a8a5613865"
_ICE_DESSERTS = "https://www.fao.org/gsfaonline/foods/details.html?id=52"

VERIFIED_CODEX_ADDITIVES = (
    CodexAdditive(
        "acacia-gum", "Gum arabic", "414", "E414", "Stabilizers", "Stabilizer and thickener",
        ("gum acacia", "acacia gum"), _ICE_DESSERTS,
    ),
    CodexAdditive(
        "gellan-gum", "Gellan gum", "418(i)", "E418", "Stabilizers", "Stabilizer and thickener",
        ("INS 418",), _ICE_DESSERTS,
    ),
    CodexAdditive(
        "lactic-acid", "Lactic acid", "270", "E270", "Acidity regulators", "Acidity regulator",
        (), _CATEGORY + "9b73ded6-249a-f111-b8dc-70a8a5613865",
    ),
    CodexAdditive(
        "carrageenan", "Carrageenan", "407", "E407", "Stabilizers", "Stabilizer and thickener",
        (), "https://www.fao.org/gsfaonline/foods/details.html?id=31",
    ),
    CodexAdditive(
        "guar-gum", "Guar gum", "412", "E412", "Thickeners", "Thickener",
        (), _THICKENERS,
    ),
    CodexAdditive(
        "xanthan-gum", "Xanthan gum", "415", "E415", "Thickeners", "Thickener",
        (), _THICKENERS,
    ),
    CodexAdditive(
        "pectin", "Pectin", "440", "E440", "Gelling agents", "Gelling agent and thickener",
        ("pectins", "fruit pectin", "citrus pectin", "apple pectin"), _THICKENERS,
    ),
    CodexAdditive(
        "soy-lecithin", "Lecithin", "322(i)", "E322", "Emulsifiers", "Emulsifier",
        ("soy lecithin", "soya lecithin", "sunflower lecithin"),
        _CATEGORY + "9773ded6-249a-f111-b8dc-70a8a5613865",
    ),
    CodexAdditive(
        "fatty-acid-glycerides", "Mono- and diglycerides of fatty acids", "471", "E471",
        "Emulsifiers", "Emulsifier and stabilizer",
        ("mono and diglycerides of fatty acids", "mono and di-glycerides of fatty acids",
         "mono and diglycerides"), _DETAIL + "d979e6b8-249a-f111-b8dc-70a8a5613865",
    ),
    CodexAdditive(
        "cellulose-gum", "Sodium carboxymethyl cellulose", "466", "E466",
        "Thickeners", "Thickener and stabilizer",
        ("cellulose gum", "carboxymethylcellulose", "sodium carboxymethylcellulose"),
        _DETAIL + "f779e6b8-249a-f111-b8dc-70a8a5613865",
    ),
    CodexAdditive(
        "mixed-tocopherols", "Mixed tocopherol concentrate", "307b", None,
        "Antioxidants", "Antioxidant",
        ("mixed tocopherols", "tocopherol concentrate, mixed"),
        _DETAIL + "a979e6b8-249a-f111-b8dc-70a8a5613865",
    ),
    CodexAdditive(
        "sodium-bicarbonate", "Sodium hydrogen carbonate", "500(ii)", "E500(ii)",
        "Raising agents", "Raising agent and acidity regulator",
        ("sodium bicarbonate", "baking soda"),
        _CATEGORY + "9b73ded6-249a-f111-b8dc-70a8a5613865",
    ),
    CodexAdditive(
        "ammonium-bicarbonate", "Ammonium hydrogen carbonate", "503(ii)", "E503(ii)",
        "Raising agents", "Raising agent",
        ("ammonium bicarbonate",),
        _CATEGORY + "9b73ded6-249a-f111-b8dc-70a8a5613865",
    ),
)
