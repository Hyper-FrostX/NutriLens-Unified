"""Identify comparable food categories from product identity evidence."""

import re

from app.schemas.catalog import canonical_gtin

# The order matters when a product name includes flavor or ingredient words.
_CATEGORIES = {
    "protein bars": r"protein\s+(?:\w+\s+){0,2}bars?|(?:quest|rx)\b.*\bbars?",
    "protein powder": r"protein\s+powder|whey\s+(?:protein|isolate)",
    "biscuits": r"biscuits?|cookies?|shortbread|digestives?",
    "potato chips": r"crisps?|potato\s+chips?|lay['’]?s|walkers",
    "instant noodles": r"noodles?|ramen",
    "instant pasta": r"instant (?:pasta|penne|macaroni)|pazzta",
    "table sauces": r"table sauces?|ketchup|tomato (?:chilli )?sauce",
    "breakfast cereals": r"cereals?|oats?|corn\s*flakes?|bran\s*flakes?|cheerios|muesli|museli|musli|granola",
    "soft drinks": r"soft\s+drinks?|soda|cola|coke|coca[ -]cola|pepsi|carbonated\s+(?:drink|beverage)",
    "juice": r"juices?|nectar",
    "yogurt": r"yogh?urts?|dahi|curd",
    "lassi": r"lassi",
    "buttermilk": r"buttermilk|chaas|chhaas",
    "milk": r"milk|taaza",
    "paneer": r"(?:fresh|malai|frozen|high protein) paneer|paneer",
    "flatbread": r"flatbreads?|naan|parathas?|rotis?",
    "bread": r"breads?|loaf",
    "biryani": r"biryani",
    "lentil meals": r"(?:ready.to.eat )?(?:dal|daal)|lentil meals?",
    "paneer meals": r"(?:palak|matar|tikka|shahi) paneer|paneer meals?",
    "samosas": r"samosas?",
    "chana masala": r"chana masala",
    "tikka masala": r"tikka masala",
    "chocolate": r"chocolate",
    "crackers": r"crackers?",
    "savory snacks": r"namkeen|bhujia|sev|chivda|chakli|murukku|savou?ry\s+snacks?|snack\s+mix",
}
_PATTERNS = {key: re.compile(rf"\b(?:{pattern})\b", re.I) for key, pattern in _CATEGORIES.items()}

_CHOICES = {
    "biscuits": "Compare biscuits of the same style. Look for lower total sugar, sodium or saturated fat per 100 g.",
    "potato chips": "Compare plain or lightly salted potato chips per 100 g. Check sodium and saturated fat.",
    "chocolate": "Compare chocolate bars per 100 g. Check both total sugar and saturated fat.",
    "instant noodles": "Compare instant noodles with seasoning included, on the same dry or prepared basis. Look for lower sodium and saturated fat.",
    "breakfast cereals": "Compare cereals before adding milk. Check total or added sugar, sodium and fibre per 100 g.",
    "milk": "Compare plain milk on the same volume or weight basis. Check saturated fat and protein.",
    "soft drinks": "Compare similar drinks per 100 mL. Check total sugar and ingredients, including sweeteners.",
    "protein bars": "Compare protein bars per 100 g. Check total or added sugar, saturated fat, sodium and protein.",
}

_DECLARED_CATEGORY_ALIASES = {
    "biscuits": (r"biscuits?|cookies?|sweet biscuits?",),
    "potato chips": (r"potato (?:chips?|crisps?)", r"crisps?"),
    "soft drinks": (r"(?:diet )?soft drinks?|(?:diet )?carbonated (?:beverages?|drinks?)",),
    "instant noodles": (r"instant noodles?(?: products?)?|noodles?",),
    "chocolate": (r"chocolates?|cocoa and chocolate products?",),
    "milk": (r"milk|pasteuri[sz]ed (?:toned )?milk",),
    "yogurt": (r"curd|plain yogurt|plain yoghurt|yogurts?|yoghurts?",),
    "paneer": (r"paneer",),
    "breakfast cereals": (r"breakfast cereals?|oats?|muesli",),
    "protein bars": (r"protein bars?",),
    "protein powder": (r"protein powders?|whey powders?",),
    "savory snacks": (r"savou?ry snacks?|namkeen|ready to eat savouries?",),
    "juice": (r"fruit (?:juices?|beverages?|drinks?)|juices?|nectars?",),
    "table sauces": (r"ketchup|tomato sauces?|table sauces?",),
}
_GENERIC_DECLARATIONS = re.compile(
    r"^(?:proprietary food|ready to eat|lemon lime flavou?red|food product|snack food)$", re.I,
)


def identify_product_category(declared=None, product_name=None, *, ingredients=None, label_text=None):
    if declared and declared.strip():
        normalized = re.sub(r"[-_]+", " ", declared.strip().casefold())
        normalized = re.sub(r"\s*\(proprietary food\)$", "", normalized)
        for label, category in ((r"(?:filled|dark|milk|white) chocolate", "chocolate"), (r"sandwich biscuits?", "biscuits")):
            if re.fullmatch(label, normalized):
                return category
        canonical = next((key for key, pattern in _PATTERNS.items() if pattern.fullmatch(normalized)), None)
        if canonical:
            return canonical
        for category, aliases in _DECLARED_CATEGORY_ALIASES.items():
            if any(re.fullmatch(alias, normalized) for alias in aliases):
                return category
        # Generic legal/package classifications are not product categories.
        if not _GENERIC_DECLARATIONS.fullmatch(normalized):
            return normalized
    name = product_name or ""
    # Chocolate bars with milk or cookie flavors are still chocolate bars.
    if re.search(r"\b(?:milk|dark|white) chocolate\b", name, re.I) and not re.search(
        r"\b(?:biscuits?|cookies?|protein|drinks?|cereals?)\b", name, re.I
    ):
        return "chocolate"
    for key, pattern in _PATTERNS.items():
        if pattern.search(name):
            return key
    if ingredients and len(ingredients) == 1 and re.fullmatch(
        r"(?:(?:toned|whole|skimmed|pasteuri[sz]ed|homogeni[sz]ed|cow'?s)\s+)*milk\.?",
        ingredients[0].strip(), re.I,
    ):
        return "milk"
    if ingredients and re.fullmatch(r"carbonated water[.!]?", ingredients[0].strip(), re.I) and any(
        re.search(r"\b(?:sugars?|caffeine|sweeteners?|aspartame|sucralose|acesulfame)\b", item, re.I)
        for item in ingredients[1:]
    ):
        return "soft drinks"
    # Additional category signals are specific package language. Single words
    # from ingredient/allergen text (such as milk or chocolate) cannot identify a product.
    signatures = {
        "potato chips": r"\b(?:potato (?:chips|crisps)|lay['’]?s(?:\s+india['’]?s)?\s+magic masala)\b",
        "instant noodles": r"\b(?:instant noodles?|(?:masala|veg|chicken) noodles?|noodle cake|tastemaker|ramen noodle)\b",
        "milk": r"\b(?:toned|skimmed|semi.skimmed|full.cream|pasteuri[sz]ed|homogeni[sz]ed) milk\b|\bamul\s+taaza\b",
        "chocolate": r"(?:^|\n)\s*(?:(?:extra )?fine )?(?:milk|dark|white) chocolate\b",
        "breakfast cereals": r"\b(?:corn\s*flakes?|(?:whole\s+grain\s+)?oat\s+cereals?|ready.to.eat\s+cereal)\b",
        "soft drinks": r"\b(?:coca[ -]?cola|diet coke|coke|pepsi|carbonated water)\b",
        "savory snacks": r"\b(?:aloo\s+bhujia|navratan\s+mix(?:ture)?|savou?ry\s+snack|namkeen)\b",
        "juice": r"\b(?:mango|orange|apple|pineapple|fruit) (?:juice|nectar|drink)\b",
        "biscuits": r"(?:^|\n)\s*(?:[a-z'’-]+\s+){0,4}(?:biscuits|cookies)(?=$|[.:\s])",
    }
    evidence = label_text or ""
    if (
        re.search(r"\b(?:whey protein (?:concentrate|isolate)|protein powder)\b", evidence, re.I)
        and re.search(r"\b(?:rounded )?scoops?\b", evidence, re.I)
    ):
        return "protein powder"
    matched = [category for category, pattern in signatures.items() if re.search(pattern, evidence, re.I)]
    if len(matched) == 1:
        return matched[0]
    if ingredients and len(ingredients) >= 2 and re.match(r"^potatoes?\b", ingredients[0], re.I) and any(
        re.search(r"\b(?:oil|palmolein)\b", item, re.I) for item in ingredients[1:3]
    ) and re.search(r"\b(?:chip|crisp|snack)\w*\b", evidence, re.I):
        return "potato chips"
    return None


def infer_product_category(
    declared=None,
    product_name=None,
    *,
    ingredients=None,
    label_text=None,
    barcode=None,
    catalog_products=(),
    corrections_confirmed=False,
):
    """Return a category with the evidence strength kept explicit."""
    category = identify_product_category(
        declared, product_name, ingredients=ingredients, label_text=label_text,
    )
    if category:
        return {
            "category": category,
            "confidence": "confirmed" if corrections_confirmed and declared else "strongly_supported",
            "evidence_source": "package_evidence",
        }

    scanned_gtin = canonical_gtin(barcode)
    if scanned_gtin:
        matches = []
        for product in catalog_products:
            if isinstance(product, dict) or not getattr(product, "barcode_source_url", None):
                continue
            if canonical_gtin(getattr(product, "barcode", None)) != scanned_gtin:
                continue
            matched_category = identify_product_category(
                getattr(product, "category", None), getattr(product, "product_name", None),
            )
            if matched_category:
                matches.append((product, matched_category))
        if len(matches) == 1:
            product, category = matches[0]
            level = getattr(product, "verification_level", None)
            return {
                "category": category,
                "confidence": "confirmed" if level in {"manufacturer", "curated", "user_confirmed"} else "suggested",
                "evidence_source": "exact_catalog_barcode",
                "source_name": getattr(product, "source_name", None),
                "source_url": getattr(product, "source_url", None),
                "verification_level": level,
            }
        if len(matches) > 1:
            return {"category": None, "confidence": "unknown", "evidence_source": "ambiguous_barcode"}

    return {"category": None, "confidence": "unknown", "evidence_source": "insufficient_package_identity"}


def comparison_guidance(category):
    return _CHOICES.get(category, (
        "Choose a product in the same category and compare total sugar, sodium and saturated fat on the same per-100 g or per-100 ml basis."
    ))



def _identity_text(value):
    return " ".join(re.findall(r"[^\W_]+", (value or "").casefold()))


def _one_character_ocr_error(left, right):
    if min(len(left), len(right)) < 5 or abs(len(left) - len(right)) > 1:
        return False
    left_index = right_index = errors = 0
    while left_index < len(left) and right_index < len(right):
        if left[left_index] == right[right_index]:
            left_index += 1
            right_index += 1
            continue
        errors += 1
        if errors > 1:
            return False
        if len(left) > len(right):
            left_index += 1
        elif len(right) > len(left):
            right_index += 1
        else:
            left_index += 1
            right_index += 1
    return errors + (len(left) - left_index) + (len(right) - right_index) <= 1


def _probable_name_match(observed, expected):
    observed_tokens = _identity_text(observed).split()
    expected_tokens = _identity_text(expected).split()
    if not observed_tokens or not expected_tokens:
        return False
    if len(observed_tokens) != len(expected_tokens):
        # A missing OCR space is a formatting error, not evidence for a new variant.
        return "".join(observed_tokens) == "".join(expected_tokens)
    differences = [
        (observed_token, expected_token)
        for observed_token, expected_token in zip(observed_tokens, expected_tokens, strict=True)
        if observed_token != expected_token
    ]
    return len(differences) == 1 and _one_character_ocr_error(*differences[0])


def match_catalog_identity(products, *, product_name, brand, label_text, barcode=None):
    """Return exact matches or a unique, explicitly probable OCR-name match."""
    lines = {_identity_text(line) for line in (label_text or "").splitlines() if 2 <= len(line.split()) <= 14}
    barcode_matches = []
    label_matches = []
    probable_matches = []
    searched_gtin = canonical_gtin(barcode)
    input_name, input_brand = _identity_text(product_name), _identity_text(brand)
    for product in products:
        if isinstance(product, dict) or not getattr(product, "source_url", None) or not getattr(product, "verified_on", None):
            continue
        name, maker = _identity_text(product.product_name), _identity_text(product.brand)
        if not name or not maker:
            continue
        branded_name = name if name.startswith(maker + " ") else f"{maker} {name}"
        brand_matches = not input_brand or input_brand == maker
        product_barcode = getattr(product, "barcode", None)
        if searched_gtin and canonical_gtin(product_barcode) == searched_gtin:
            barcode_matches.append(product)
        if brand_matches and (
            (input_name == name and input_brand == maker)
            or input_name == branded_name
            or (branded_name in lines and not input_name)
        ):
            label_matches.append(product)
        if searched_gtin or barcode or not brand_matches:
            continue
        bare_name = name.removeprefix(maker + " ")
        expected_names = (branded_name,) if not input_brand else (name, bare_name, branded_name)
        observed_names = (input_name,) if input_name else tuple(lines)
        if any(
            _probable_name_match(observed, expected)
            for observed in observed_names
            for expected in expected_names
        ):
            probable_matches.append(product)
    if len(barcode_matches) == 1:
        match = barcode_matches[0]
        name = _identity_text(match.product_name)
        maker = _identity_text(match.brand)
        bare_name = name.removeprefix(maker + " ")
        if getattr(match, "barcode_source_url", None) and (
            not input_brand or input_brand == maker
        ) and (not input_name or input_name in {name, bare_name, f"{maker} {bare_name}"}) and all(
            item is match for item in label_matches
        ):
            return match, "catalog_barcode_match"
    if not barcode_matches and len(label_matches) == 1:
        match = label_matches[0]
        if not barcode or not getattr(match, "barcode", None):
            return match, "catalog_exact_label_match"
    if not barcode_matches and not barcode and not label_matches and len(probable_matches) == 1:
        return probable_matches[0], "catalog_probable_label_match"
    return None, None



def comparison_style(category, name):
    """Prefer products with the same functional style inside broad categories."""
    styles = {
        "biscuits": {
            "protein": r"\bprotein\b",
            "filled": r"\b(?:sandwich|filled|creme|cream)\b",
            "plain_wheat": r"\b(?:digestives?|wheat|wholemeal|gluco|marie|rich tea|shortbread)\b",
            "butter": r"\b(?:butter|chessmen)\b",
        },
        "bread": {
            "protein": r"\bprotein\b",
            "whole_grain": r"\b(?:whole wheat|wholemeal|multigrain|whole grain)\b",
            "white": r"\b(?:white|sandwich)\b",
        },
        "chocolate": {
            "dark": r"\b(?:dark|bitter)\b",
            "white": r"\bwhite\b",
            "milk": r"\bmilk\b",
        },
        "breakfast cereals": {
            "corn_flakes": r"\bcorn\s*flakes?\b",
            "muesli": r"\bmuesli\b",
            "granola": r"\bgranola\b",
            "flavored_oats": r"\b(?:flavou?red|masala|fruit|honey|apple|spiced) oats?\b",
            "plain_oats": r"\b(?:plain|rolled|steel.cut|quick|whole) oats?\b|\boatmeal\b",
        },
        "milk": {"flavored": r"\b(?:flavou?red|chocolate|strawberry|mango) milk\b", "plain": r"\b(?:plain|toned|skimmed|whole|full cream) milk\b"},
        "yogurt": {"sweetened": r"\b(?:sweetened|flavou?red|fruit|vanilla|strawberry) yogh?urt\b", "plain": r"\bplain yogh?urt\b|\bcurd\b|\bdahi\b"},
        "instant noodles": {
            "cup": r"\b(?:cuppa|cup)\b",
            "whole_grain": r"\b(?:whole wheat|atta|oats)\b",
        },
        "protein bars": {"wafer": r"\bwafer\b"},
    }.get(category, {})
    return next((style for style, pattern in styles.items() if re.search(pattern, name or "", re.I)), None)
