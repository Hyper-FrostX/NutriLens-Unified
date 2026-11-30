"""Identify comparable food categories from product identity evidence."""

import re

# The order matters when a product name includes flavor or ingredient words.
_CATEGORIES = {
    "protein bars": r"protein\s+(?:\w+\s+){0,2}bars?|(?:quest|rx)\b.*\bbars?",
    "protein powder": r"protein\s+powder|whey\s+(?:protein|isolate)",
    "biscuits": r"biscuits?|cookies?|shortbread|digestives?",
    "potato chips": r"crisps?|potato\s+chips?|lay['’]?s|walkers",
    "instant noodles": r"noodles?|ramen",
    "breakfast cereals": r"cereals?|corn\s*flakes?|bran\s*flakes?|cheerios|muesli|granola",
    "soft drinks": r"soft\s+drinks?|soda|cola|coke|coca[ -]cola|pepsi|carbonated\s+(?:drink|beverage)",
    "juice": r"juices?|nectar",
    "yogurt": r"yogh?urts?|dahi",
    "lassi": r"lassi",
    "milk": r"milk|taaza",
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
    "savory snacks": r"namkeen|savou?ry\s+snacks?|snack\s+mix",
}
_PATTERNS = {key: re.compile(rf"\b(?:{pattern})\b", re.I) for key, pattern in _CATEGORIES.items()}

_CHOICES = {
    "biscuits": "Compare biscuits of the same style. Look for lower total sugar, sodium or saturated fat per 100 g.",
    "potato chips": "Compare plain or lightly salted potato chips per 100 g. Check sodium and saturated fat.",
    "chocolate": "Compare chocolate bars per 100 g. Check both total sugar and saturated fat.",
    "instant noodles": "Compare instant noodles with seasoning included, on the same dry or prepared basis. Look for lower sodium and saturated fat.",
    "breakfast cereals": "Compare cereals before adding milk. Check total or added sugar, sodium and fibre per 100 g.",
    "milk": "Compare plain milk on the same volume or weight basis. Check saturated fat and protein.",
    "soft drinks": "Compare similar drinks per 100 ml. Check total sugar and ingredients, including sweeteners.",
    "protein bars": "Compare protein bars per 100 g. Check total or added sugar, saturated fat, sodium and protein.",
}


def identify_product_category(declared=None, product_name=None, *, ingredients=None, label_text=None):
    if declared and declared.strip():
        normalized = re.sub(r"[-_]+", " ", declared.strip().casefold())
        return next((key for key, pattern in _PATTERNS.items() if pattern.fullmatch(normalized)), normalized)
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
    # Additional category signals are specific package language. Single words
    # from ingredient/allergen text (such as milk or chocolate) cannot identify a product.
    signatures = {
        "potato chips": r"\b(?:potato (?:chips|crisps)|lay['’]?s(?:\s+india['’]?s)?\s+magic masala)\b",
        "instant noodles": r"\b(?:instant noodles?|(?:masala|veg|chicken) noodles?|noodle cake|tastemaker|ramen noodle)\b",
        "milk": r"\b(?:toned|skimmed|semi.skimmed|full.cream|pasteuri[sz]ed|homogeni[sz]ed) milk\b|\bamul\s+taaza\b",
        "chocolate": r"(?:^|\n)\s*(?:fine )?(?:milk|dark|white) chocolate[.\s]",
        "juice": r"\b(?:mango|orange|apple|pineapple|fruit) (?:juice|nectar|drink)\b",
        "biscuits": r"(?:^|\n)\s*(?:[a-z'’-]+\s+){0,4}(?:biscuits|cookies)(?=$|[.:\s])",
    }
    evidence = label_text or ""
    matched = [category for category, pattern in signatures.items() if re.search(pattern, evidence, re.I)]
    if len(matched) == 1:
        return matched[0]
    if ingredients and len(ingredients) >= 2 and re.match(r"^potatoes?\b", ingredients[0], re.I) and any(
        re.search(r"\b(?:oil|palmolein)\b", item, re.I) for item in ingredients[1:3]
    ) and re.search(r"\b(?:chip|crisp|snack)\w*\b", evidence, re.I):
        return "potato chips"
    return None


def comparison_guidance(category):
    return _CHOICES.get(category, (
        "Choose a product in the same category and compare total sugar, sodium and saturated fat on the same per-100 g or per-100 ml basis."
    ))



def match_catalog_identity(products, *, product_name, brand, label_text):
    """Match a full printed name and brand, with no fuzzy substitution."""
    def normalize(value):
        return " ".join(re.findall(r"[^\W_]+", (value or "").casefold()))

    lines = {normalize(line) for line in (label_text or "").splitlines() if 3 <= len(line.split()) <= 14}
    matches = {}
    for product in products:
        if isinstance(product, dict) or not product.source_url:
            continue
        name, maker = normalize(product.product_name), normalize(product.brand)
        if len(name.split()) < 2 or not maker:
            continue
        branded_name = name if name.startswith(maker + " ") else f"{maker} {name}"
        input_name = normalize(product_name)
        if (input_name == name and normalize(brand) == maker) or input_name == branded_name or (
            branded_name in lines and not (product_name or brand)
        ):
            matches[(name, maker, product.category)] = product
    return next(iter(matches.values())) if len(matches) == 1 else None



def comparison_style(category, name):
    """Prefer products with the same functional style inside broad categories."""
    if category != "biscuits":
        return None
    styles = {
        "protein": r"\bprotein\b",
        "filled": r"\b(?:sandwich|filled|creme|cream)\b",
        "plain_wheat": r"\b(?:digestives?|wheat|wholemeal|gluco|marie|rich tea|shortbread)\b",
        "butter": r"\b(?:butter|chessmen)\b",
    }
    return next((style for style, pattern in styles.items() if re.search(pattern, name or "", re.I)), None)
