import re

from app.services.ingredient_allergen_aliases import ALLERGEN_ALIASES
from app.services.nutrition import metric_package_amount, metric_serving_amount

_UNIT_PATTERNS = {
    "g": r"g|gms?|grams?",
    "mg": r"mg|milligrams?",
    "kcal": r"kcal|kilocalories?",
    "kJ": r"kj|kilojoules?",
}
_MASS_UNITS = r"micrograms?|mcg|[µμu]g|milligrams?|mg|grams?|gms?|g"
_MASS_IN_GRAMS = {"g": 1, "mg": .001, "µg": .000001}
_UNIT_NORMALIZATION = {
    "g": "g",
    "gram": "g",
    "grams": "g",
    "gm": "g",
    "gms": "g",
    "kg": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "mg": "mg",
    "milligram": "mg",
    "milligrams": "mg",
    "mcg": "µg",
    "ug": "µg",
    "μg": "µg",
    "µg": "µg",
    "microgram": "µg",
    "micrograms": "µg",
    "ml": "ml",
    "milliliter": "ml",
    "milliliters": "ml",
    "millilitre": "ml",
    "millilitres": "ml",
    "l": "l",
    "liter": "l",
    "liters": "l",
    "litre": "l",
    "litres": "l",
    "oz": "oz",
    "ounce": "oz",
    "ounces": "oz",
    "floz": "fl oz",
    "cup": "cup",
    "cups": "cup",
    "tablespoon": "tbsp",
    "tablespoons": "tbsp",
    "tbsp": "tbsp",
    "teaspoon": "tsp",
    "teaspoons": "tsp",
    "tsp": "tsp",
    "piece": "piece",
    "pieces": "piece",
    "pack": "pack",
    "packs": "pack",
    "kcal": "kcal",
    "kilocalorie": "kcal",
    "kilocalories": "kcal",
    "kj": "kJ",
    "kilojoule": "kJ",
    "kilojoules": "kJ",
}
_ENERGY_UNITS = r"kilocalories?|kcal|kilojoules?|kj"
_NUMBER = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?|\.\d+"
_BOUND = r"<=|>=|[<≤>≥]|less\s+than|not\s+more\s+than|more\s+than|at\s+(?:most|least)"
_NUMERIC_TOKEN = re.compile(
    rf"(?<![\w<>=≤≥,.-])(?:(?P<limit>{_BOUND})\s*)?"
    rf"(?P<value>{_NUMBER})(?:[ \t]*(?P<unit>{_ENERGY_UNITS}|{_MASS_UNITS}))?"
    r"(?![\w,]|\.\d)(?![ \t]*%)", re.IGNORECASE,
)
_PERCENT_TOKEN = re.compile(rf"(?<![\w.,])(?P<value>{_NUMBER})\s*%")
_TRACE_TOKEN = re.compile(r"\btrace(?:s|\s+amounts?)?\b", re.I)


def _qualifier_from_limit(limit):
    normalized = " ".join((limit or "").casefold().split()).strip(" ()")
    if normalized in {"<", "less than"}:
        return "less_than"
    if normalized in {"<=", "≤", "not more than", "at most"}:
        return "at_most"
    if normalized in {">", "more than"}:
        return "greater_than"
    if normalized in {">=", "≥", "at least"}:
        return "at_least"
    return None


class _NutritionRow(str):
    def __new__(cls, text, source_text):
        row = super().__new__(cls, text)
        row.source_text = source_text
        return row

_NUTRIENT_DEFINITIONS = {
    "sugar_g": (r"(?:total[ \t]*)?sugars?", "g"),
    "added_sugar_g": (r"(?:(?:includes?|with)[ \t]+)?added[ \t]*sugars?", "g"),
    "sodium_mg": (r"sod[i1l]um", "mg"),
    "saturated_fat_g": (r"(?:saturated|sat[.,]?)[ \t]*fat(?:ty acids?)?|saturates", "g"),
    "energy_kcal": (r"(?:energy|calories?)", "kcal"),
    "energy_kj": (r"(?:energy|calories?)", "kJ"),
    "total_fat_g": (r"(?:total[ \t]*fat|fat)", "g"),
    "trans_fat_g": (r"trans[ \t]*fat(?:ty acids?)?", "g"),
    "carbohydrates_g": (
        r"(?:total[ \t]*)?(?:carbohydrates?|carbs?\.?)",
        "g",
    ),
    "protein_g": (r"protein", "g"),
    "fiber_g": (r"(?:dietary[ \t]*)?fib(?:er|re)", "g"),
    "salt_g": (r"salt", "g"),
    "cholesterol_mg": (r"cholesterol|cholest[.]?", "mg"),
}
_NUTRIENT_PATTERNS = {
    field: re.compile(
        rf"^[ \t|_'‘’•–—-]*(?:of\s+which\s*:?\s*)?(?P<label>{label})"
        rf"(?=[ \t]*(?:\(|[:\-]|\.|\d|[OoIil][ \t]*(?:mg|g)\b|trace\b|{_BOUND}|$))"
        rf"(?:[ \t]*\([ \t]*(?P<label_unit>{_ENERGY_UNITS if unit in ('kcal', 'kJ') else _MASS_UNITS})"
        rf"[ \t]*\))?(?:[ \t]*\((?P<label_limit>not[ \t]+more[ \t]+than)\))?"
        rf"[ \t]*(?:[:]|[-–](?=[ \t]))?[ \t]*(?P<rest>.*)$",
        re.IGNORECASE,
    )
    for field, (label, unit) in _NUTRIENT_DEFINITIONS.items()
}
_UNSUPPORTED_NUTRIENT_START = re.compile(
    r"^[\W_]*(?:of\s+which\s+)?(?:"
    r"(?:mono|poly)[\s-]*unsaturat\w*|mufa\b|pufa\b|polyols?\b|"
    r"naturally\s+occ\w*\s+sugars?\b|sugar\s+alcohols?\b|"
    r"(?:soluble|insoluble)\s+fib(?:er|re)\b)",
    re.I,
)
_BASIS_PATTERNS = {
    "per_package": re.compile(
        r"(?<!servings )(?<!serving )\b(?:per|por|par)\s+"
        r"(?:(?:single\s+consumption\s+)?pack(?:age|et)?|container|envase|emballage)\b", re.I,
    ),
    "per_serving": re.compile(
        r"\b(?:(?:amount[ \t]*[:\-]?[ \t]*(?:per|por|for)|per)[ \t]+"
        r"(?:serv(?:e|ing)|portion))\b",
        re.IGNORECASE,
    ),
    "per_100g": re.compile(r"\b(?:per|por|par)[ \t]*:?[ \t]*[1lI][0O]{2}[ \t]*(?:g|gms?|grams?)\b", re.IGNORECASE),
    "per_100ml": re.compile(r"\b(?:per|por|par)[ \t]*:?[ \t]*[1lI][0O]{2}[ \t]*(?:m[lI1]|millilit(?:er|re)s?)\b", re.IGNORECASE),
}
_REFERENCE_INTAKE = r"(?:recommended\s+dietary\s+allowance|daily\s+(?:allowance|values?)|reference\s+intake|rda|dv|ri)"
_REFERENCE_INTAKE_HEADER = re.compile(rf"(?:\b{_REFERENCE_INTAKE}\b|%)[^|;\n]*$", re.I)
_REFERENCE_NOTE = re.compile(
    rf"^[\W_]*(?:{_REFERENCE_INTAKE}\b|(?:dietary\s+)?allowance\s+(?:per|for)\b)", re.I,
)
_REFERENCE_AFTER_SERVING = re.compile(rf"\s*%?\s*{_REFERENCE_INTAKE}\b", re.I)
_BASIS_CONTINUATION = re.compile(r"^[\s|:]*[1lI][0O]{2}\s*(?:g|gms?|grams?|m[lI1]|millilit(?:er|re)s?)\b", re.I)
_SERVING_SIZE = re.compile(
    rf"^[ \t]*(?:serv(?:ing|e)[ \t]+size|(?:if[ \t]*a[ \t]*)?(?:1[ \t]+)?serve[ \t]*(?:is|=))"
    rf"(?:[ \t]*\([ \t]*(?P<label_unit>kg|{_UNIT_PATTERNS['g']}|"
    rf"{_UNIT_PATTERNS['mg']}|ml|millilit(?:er|re)s?|"
    rf"l|lit(?:er|re)s?|oz|ounces?|fl\.?\s*oz|"
    rf"cups?|tablespoons?|tbsp|teaspoons?|tsp|pieces?|packs?)[ \t]*\))?"
    rf"[ \t]*[:=]?[ \t]*(?P<size>.*?)"
    r"(?=[ \t]+(?:amount|rda|servings?\s+per)\b|[ \t]+%|$)",
    re.IGNORECASE,
)
_SERVING_UNIT = re.compile(
    r"\b(fl\.?\s*oz|kg|g|gms?|grams?|mg|milligrams?|ml|millilit(?:er|re)s?|"
    r"l|lit(?:er|re)s?|oz|ounces?|cups?|tablespoons?|tbsp|"
    r"teaspoons?|tsp|pieces?|packs?)\b",
    re.IGNORECASE,
)
_PRODUCT_NAME = re.compile(
    r"^[ \t]*(?:"
    r"product(?:[ \t]+name)?|"
    r"(?:name(?:[ \t]+of)?(?:[ \t]+the)?[ \t]+(?:product|food))|"
    r"(?:food(?:[ \t]+name)?)"
    r")[ \t]*[:\-][ \t]*(?P<value>.+?)[ \t]*$",
    re.IGNORECASE,
)
_INGREDIENTS = re.compile(
    r"^[ \t|‘’'\"]*(?:ingredients?\b[ \t]*[:.\-–]?|"
    r"(?:[a-z]{1,3}[ \t|]+)?ingred(?:i)?ents?[ \t]*:)"
    r"[ \t]*(?P<value>.*?)[ \t]*$",
    re.IGNORECASE,
)
_INGREDIENT_STOP = re.compile(
    r"^[ \t]*(?:(?:this\s+product\s+)?contains|may[ \t]+contain|(?:for\s+)?allergen(?:s)?"
    r"(?:[ \t]+(?:information|advice|declaration))?|allergy[ \t]+information\b|"
    r"nutrition(?:al)?[ \t]+(?:facts|information)|vitamins?[ \t]+and[ \t]+minerals?\b|"
    r"warning|storage|(?:keep|store)\s+in\b|gluten[ -]free\b|"
    r"fssai\b|net[ \t]*(?:wt|weight|quantity|contents?)\b|"
    r"(?:manufactured|mfd\.?|marketed|distributed|packed|imported)\s+by\b|"
    r"batch\b|best\s+before\b|country\s+of\s+origin\b|serving\s+size\b|"
    r"(?:for\s+)?(?:consumer|customer)\s+(?:care|service|complaints?)\b|"
    r"(?:www\.|https?://|mrp\b|barcode\b|expiry\b|mfg\.?\b)|"
    r"per[ \t]*100[ \t]*(?:g|ml)|"
    r"(?:(?:total|added|saturated|trans)[ \t]+)?"
    r"(?:fat|sugars?|sodium|protein|energy|calories?|"
    r"carbohydrates?|carbs?|dietary[ \t]+fib(?:er|re)|salt)"
    r"(?:[ \t]*\([ \t]*(?:g|mg|kcal|kj)[ \t]*\))?"
    r"(?:[ \t]*[:\-][ \t]*|[ \t]+\d))",
    re.IGNORECASE,
)
_INLINE_INGREDIENT_STOP = re.compile(
    r"(?<=[.;])\s+(?=(?:allergen(?:s| information)?\s*:|(?:this\s+product\s+)?contains\b|may\s+contain\b|"
    r"(?:manufactured|marketed|distributed|packed|imported)\s+by\b|"
    r"nutrition(?:al)?\s+(?:facts|information)\b|(?:storage|customer care|consumer care)\s*:|"
    r"\(?allergy\s+information\s*:|(?:keep|store)\s+in\b))", re.I,
)
_INGREDIENT_MARGIN = re.compile(r"^(?:\s*[|*:])+\s*|\s+[|*]+\s*$")
_INGREDIENT_NET_WEIGHT = re.compile(r"^[\W_]*(?:[a-z]{1,2}\s+)?net\s*wei[gc]ht\s*:", re.I)
_INGREDIENT_CONJUNCTION = re.compile(r"(?<=[)\]])\s+and\s+(?=[\w -]+[.!]?\s*$)", re.I)
_INGREDIENT_COMPOUND_BREAK = re.compile(r"(?<=[)\]])\.\s+(?=[^\W\d_][\w -]{1,48}\s*\()", re.I)
_ALLERGEN_HEADER = r"allergens?(?:[ \t]+(?:information|advice|declaration|warning|note))?"
_MAY_CONTAIN = r"(?:this[ \t]+product[ \t]+)?may[ \t]+(?:also[ \t]+)?contain(?:[ \t]+traces?[ \t]+of)?"
_CROSS_CONTACT = (
    r"(?:(?:this[ \t]+product[ \t]+(?:is[ \t]+)?)?"
    r"(?:manufactured|made|processed|produced|packed|prepared)[ \t]+(?:in|on|at|using)\b"
    r"[^:.;]{0,140}\b(?:facility|factory|plant|line|equipment|machinery)\b"
    r"(?:[ \t]+(?:that[ \t]+)?(?:also[ \t]+)?(?:handles?|process(?:es|ing)|uses?|manufactures?))?"
    r"|(?:shared[ \t]+(?:facility|equipment|line)|(?:risk[ \t]+of[ \t]+)?cross[- \t](?:contact|contamination))"
    r"(?:[ \t]+with)?)"
)
_DECLARATION = re.compile(
    rf"^[ \t]*(?:{_ALLERGEN_HEADER}[ \t]*[:\-]?[ \t]*)?"
    rf"(?:(?P<cross>{_CROSS_CONTACT})|(?P<potential>{_MAY_CONTAIN})|"
    r"(?P<contains>(?:this[ \t]+product[ \t]+)?contains(?:[ \t]+allergens?)?))"
    r"(?:[ \t]*[:\-][ \t]*|[ \t]+|$)(?P<value>.*)$",
    re.IGNORECASE,
)
_ALLERGEN_HEADING = re.compile(rf"^[ \t]*{_ALLERGEN_HEADER}[ \t]*[:\-][ \t]*(?P<value>.*)$", re.I)
_DECLARATION_BOUNDARY = re.compile(
    rf"(?<=[.;])\s*(?=(?:{_CROSS_CONTACT}|{_ALLERGEN_HEADER}[ \t]*[:\-]|"
    r"(?:this[ \t]+product[ \t]+)?contains\b))"
    rf"|(?:(?<=[.;])\s*|(?<=\s))(?={_MAY_CONTAIN}\b)",
    re.I,
)
_FSSAI_LICENSE = re.compile(
    r"^[ \t]*FSSAI[ \t]+"
    r"(?:(?:license|licence|lic\.?|registration|reg(?:n|istration)?|cert(?:ificate)?|"
    r"no\.?|number)[ \t]*"
    r"(?:(?:no\.?|number)[ \t]*)?|(?:no\.?|number)[ \t]*)"
    r"[:#\-]?[ \t]*(?P<number>[0-9OQILSBGZ](?:[ \t\-/]*[0-9OQILSBGZ]){13}\b)?[ \t]*$",
    re.IGNORECASE,
)
_FSSAI_NUMBER_ONLY = re.compile(
    r"^[ \t]*(?P<number>[0-9OQILSBGZ](?:[ \t\-/]*[0-9OQILSBGZ]){13})[ \t]*$",
    re.IGNORECASE,
)
_FSSAI_CANDIDATE = re.compile(
    r"(?<!\d)(?:[0-9OQILSBGZ](?:[ \t\-/]*[0-9OQILSBGZ]){13})(?!\d)",
    re.IGNORECASE,
)
_FSSAI_LOGO_TEXT = re.compile(r"^\s*(?:fssa[i1t]|sssai)\s*\W*$", re.I)
_LICENSE_LINE = re.compile(r"^\s*lic(?:en[cs]e)?\.?\s*(?:no\.?|number)\s*[:#-]?\s*", re.I)
_INLINE_MAY_CONTAIN = re.compile(r"\bmay[ \t]+contain\b", re.IGNORECASE)
_DECLARED_ALIAS = re.compile(
    r"\b(?:" + "|".join(map(re.escape, {
        alias for aliases in ALLERGEN_ALIASES.values() for alias in aliases
    } | {"nut", "nuts"})) + r")\b",
    re.IGNORECASE,
)


def _field(
    value,
    unit: str | None = None,
    source_text: str | None = None,
) -> dict:
    return {
        "value": value,
        "unit": unit,
        "source_text": source_text,
        "confidence": None,
        "needs_review": True,
    }


def _normalize_unit(unit: str | None) -> str | None:
    if unit is None:
        return None
    normalized = re.sub(r"[ \t.]", "", unit).casefold()
    return _UNIT_NORMALIZATION.get(normalized)


def _normalize_serving_size(value: str) -> str:
    return re.sub(
        r"(?<=\d)[ \t]*(?=(?:kg|g|gms?|grams?|mg|milligrams?|ml|"
        r"millilit(?:er|re)s?|l|lit(?:er|re)s?|oz|ounces?|"
        r"fl\.?\s*oz|cups?|tablespoons?|tbsp|teaspoons?|tsp|"
        r"pieces?|packs?)\b)",
        " ",
        value.strip(),
        flags=re.IGNORECASE,
    )


def _extract_serving_size(lines: list[str]) -> tuple[str | None, str | None, str | None]:
    candidates: list[tuple[str, str, str | None]] = []
    text = "\n".join(lines)
    package_matches = list(re.finditer(
        r"(?P<count>\d+(?:[.,]\d+)?)\s*(?P<unit_name>cookies?|biscuits?|slices?|pieces?|bottles?|cans?)"
        r"\s*\(\s*(?P<amount>\d+(?:[.,]\d+)?)\s*(?P<amount_unit>g|grams?|kg|ml|millilit(?:er|re)s?|l)\s*\)",
        text,
        re.I,
    ))
    for package_serving in package_matches:
        count_unit = package_serving.group("unit_name").title()
        amount = _normalize_serving_size(
            f"{package_serving.group('amount')} {package_serving.group('amount_unit')}"
        )
        candidates.append((
            package_serving.group(0),
            f"{package_serving.group('count')} {count_unit} ({amount})",
            _normalize_unit(package_serving.group("amount_unit")),
        ))
    if len(package_matches) == 1 and any(
        re.search(r"\b(?:serv(?:ing|e)\s*(?:size|per)|per\s+serv(?:ing|e))\b", line, re.I)
        for line in lines
    ):
        package_serving = package_matches[0]
        count_unit = package_serving.group("unit_name").title()
        amount = _normalize_serving_size(
            f"{package_serving.group('amount')} {package_serving.group('amount_unit')}"
        )
        value = f"{package_serving.group('count')} {count_unit} ({amount})"
        source_text = next(
            (
                f"{line}\n{package_serving.group(0)}"
                for line in lines
                if re.search(r"\b(?:serv(?:ing|e)\s*(?:size|per)|per\s+serv(?:ing|e))\b", line, re.I)
            ),
            package_serving.group(0),
        )
        return value, _normalize_unit(package_serving.group("amount_unit")), source_text
    for index, line in enumerate(lines):
        match = _SERVING_SIZE.match(line)
        if match is not None and re.search(r"\d", match.group("size")):
            source_text = line
            value = _normalize_serving_size(match.group("size"))
            label_unit = _normalize_unit(match.group("label_unit"))
            if label_unit and value and not _SERVING_UNIT.search(value):
                value = f"{value} {label_unit}"
            candidates.append((source_text, value, label_unit))
            continue

        if re.search(r"\bserv(?:ing|e)\s*size\b", line, re.I):
            continuation = line
            if not re.search(r"\d", line) and index + 1 < len(lines):
                continuation = f"{line} {lines[index + 1].strip()}"
                source_text = f"{line}\n{lines[index + 1].strip()}"
            else:
                source_text = line
            reading = re.search(
                r"(?:serv(?:ing|e)\s*size\s*(?:[:=]\s*)?)"
                r"(?P<value>[^%|\n]*?(?:\d+(?:[.,]\d+)?\s*(?:kg|g|gms?|grams?|ml|"
                r"millilit(?:er|re)s?|l|lit(?:er|re)s?|oz|ounces?|"
                r"fl\.?\s*oz|cups?|tbsp|tsp|pieces?|packs?|cookies?|biscuits?|slices?|bottles?|cans?)"
                r"|\d+(?:[.,]\d+)?\s*(?:\([^)]*\d+(?:[.,]\d+)?\s*(?:g|ml)[^)]*\))))",
                continuation,
                re.I,
            )
            if reading:
                value = _normalize_serving_size(reading.group("value").strip())
                candidates.append((source_text, value, None))

        cookie_or_biscuit = re.search(
            r"(?P<count>\d+(?:[.,]\d+)?)\s*(?:cookies?|biscuits?)\s*"
            r"\(\s*(?P<amount>\d+(?:[.,]\d+)?)\s*(?P<unit>g|grams?|ml|millilit(?:er|re)s?)\s*\)",
            line,
            re.I,
        )
        if cookie_or_biscuit:
            value = (
                f"{cookie_or_biscuit.group('count')} "
                f"{'cookies' if 'cook' in cookie_or_biscuit.group(0).lower() else 'biscuits'} "
                f"({_normalize_serving_size(cookie_or_biscuit.group('amount') + ' ' + cookie_or_biscuit.group('unit'))})"
            )
            candidates.append((line, value, _normalize_unit(cookie_or_biscuit.group("unit"))))

    unique_by_value: dict[str, tuple[str, str, str | None]] = {}
    for source, value, unit in candidates:
        normalized_value = re.sub(r"\s+", " ", value).strip().casefold()
        if normalized_value not in unique_by_value:
            unique_by_value[normalized_value] = (source, value, unit)
    candidates = list(unique_by_value.values())
    if len(candidates) != 1:
        source_text = "\n".join(source for source, _, _ in candidates) or None
        return None, None, source_text

    source_text, value, label_unit = candidates[0]
    unit_match = _SERVING_UNIT.search(value)
    unit = _normalize_unit(unit_match.group(1)) if unit_match else label_unit
    return value or None, unit, source_text


def _basis_matches(line):
    if _REFERENCE_NOTE.match(line):
        return []
    return sorted(
        (match.start(), match.end(), basis)
        for basis, pattern in _BASIS_PATTERNS.items()
        for match in pattern.finditer(line)
        if not _REFERENCE_INTAKE_HEADER.search(line[:match.start()])
        and not (basis == "per_serving" and _REFERENCE_AFTER_SERVING.match(line[match.end():]))
    )


def _extract_basis(text: str) -> tuple[str | None, str | None]:
    lines = [line for line in text.splitlines() if not re.match(
        r"^[\W_]*(?:mrp|price|cost|ingredients?|(?:about\s+)?(?:\d+(?:[.,]\d+)?\s+)?servings?\s+per)\b", line, re.I,
    )]
    headers = [(line, matches) for line in lines if (matches := _basis_matches(line))]
    found = {basis for _, matches in headers for _, _, basis in matches}
    source_text = "\n".join(line for line, _ in headers) or None
    if len(found) != 1:
        return None, source_text
    return next(iter(found)), source_text


def _number(value: str) -> float:
    if "," in value:
        grouped = value.count(",") > 1 or "." in value or re.fullmatch(r"[1-9]\d{0,2},\d{3}", value)
        value = value.replace(",", "") if grouped else value.replace(",", ".")
    return float(value)


def _table_header(lines: list[str]) -> tuple[tuple[str, ...], int] | None:
    """Accept co-located, explicitly labeled nutrition bases in printed order."""
    for row, line in enumerate(lines):
        columns = _basis_matches(line)
        if not 2 <= len(columns) <= 3:
            continue
        bases = tuple(basis for _, _, basis in columns)
        if len(set(bases)) != len(bases):
            continue
        if all(
            re.fullmatch(r"[\s|/,;]*(?:\([^()]{1,24}\)[\s|/,;]*)?", line[left[1]:right[0]])
            for left, right in zip(columns, columns[1:], strict=False)
        ):
            return bases, row
    return None


def _row_cells(rest: str, expected_unit: str) -> list[re.Match]:
    # Normalize OCR lookalikes only inside tokens already carrying a digit
    # or an explicit decimal point. Keep the original text for review.
    rest = re.sub(
        r"(?<![\w.,])[0-9OoIl]+(?:[.,][0-9OoIl]+)?(?=\s*(?:g|mg|kcal|kj)\b|\s|$)",
        lambda match: match[0].translate(str.maketrans("OoIl", "0011"))
        if re.search(r"[0-9.]", match[0]) else match[0],
        rest,
        flags=re.I,
    )
    rest = re.sub(
        r"(?<!\w)([OoIil])\s*(mg|g)(?=\W|$)",
        lambda match: match[1].translate(str.maketrans("OoIil", "00111")) + match[2],
        rest,
    )
    if expected_unit == "g":
        rest = re.sub(r"(?<=\d)\s*q\b", "g", rest)
    return list(_NUMERIC_TOKEN.finditer(rest))


def _parse_nutrient(
    field: str,
    lines: list[str],
    basis: str | None,
    table: tuple[tuple[str, ...], int] | None = None,
) -> dict:
    pattern = _NUTRIENT_PATTERNS[field]
    expected_unit = _NUTRIENT_DEFINITIONS[field][1]
    candidates = []
    source_lines = []
    observed_units = []
    ambiguous = False
    single_daily_column = bool(
        basis == "per_serving" and not table
        and any(re.search(r"^\s*\W*%\s*daily\s+value\b", line, re.I) for line in lines)
    )

    for index, line in enumerate(lines):
        if table and index <= table[1]:
            continue
        reversed_added_sugar = re.fullmatch(
            rf"\s*includes?\s+((?:{_NUMBER})\s*(?:g|grams?))\s+added\s+sugars?\b(.*)", line, re.I,
        ) if field == "added_sugar_g" else None
        match = pattern.match(f"Added Sugars {reversed_added_sugar[1]}{reversed_added_sugar[2]}" if reversed_added_sugar else line)
        if match is None:
            continue

        source = getattr(line, "source_text", line)
        rest = match["rest"]
        if field in {"energy_kcal", "energy_kj"}:
            rest = re.split(r"\b(?:energy|calories)\s+from\s+fat\b", rest, maxsplit=1, flags=re.I)[0]
            if re.match(r"^\s*from\s+fat\b", rest, re.I):
                continue
        if not rest.strip() and index + 1 < len(lines):
            continuation = lines[index + 1].strip()
            before = lines[index - 1].strip() if index else ""
            after = lines[index + 2] if index + 2 < len(lines) else ""
            # Page OCR can alternate amounts and headings in reading order.
            # A detached amount between a supported heading and the next
            # unsupported row needs physical row evidence if amounts lead.
            ambiguous_order = (
                _UNSUPPORTED_NUTRIENT_START.match(after)
                and re.fullmatch(rf"(?:{_NUMBER})(?:\s*(?:{_MASS_UNITS}|{_ENERGY_UNITS}))?", before, re.I)
            )
            if not ambiguous_order and re.match(rf"^(?:[.\d]|trace\b|{_BOUND})", continuation, re.I):
                rest = continuation
                source = f"{source}\n{getattr(lines[index + 1], 'source_text', continuation)}"

        label_unit = _normalize_unit(match["label_unit"])
        if label_unit and not basis and label_unit != expected_unit:
            continue
        implied_unit = "kcal" if field == "energy_kcal" and match["label"].casefold().startswith("calor") else None
        if label_unit == expected_unit or implied_unit:
            observed_units.append(label_unit or implied_unit)

        source_lines.append(source)
        if re.match(rf"^\s*(?:{_NUMBER})\s*[-–]\s*\d", rest):
            ambiguous = True
            continue
        cells = _row_cells(rest, expected_unit)
        percentages = [_number(cell["value"]) for cell in _PERCENT_TOKEN.finditer(rest)]
        daily_value = percentages[0] if len(percentages) == 1 else None
        if table:
            if field in {"energy_kcal", "energy_kj"} and any(cell["unit"] for cell in cells):
                matching_energy = [cell for cell in cells if _normalize_unit(cell["unit"]) == expected_unit]
                if matching_energy:
                    cells = matching_energy
            if len(cells) != len(table[0]):
                if cells or _TRACE_TOKEN.search(rest):
                    ambiguous = True
                continue
            cells = [cells[table[0].index(basis)]]
        elif len(cells) > 1 and expected_unit in _MASS_IN_GRAMS:
            if single_daily_column and cells[0]["unit"] and all(not cell["unit"] for cell in cells[1:]):
                cells = cells[:1]
            else:
                ambiguous = True
                continue

        if not cells and not table and _TRACE_TOKEN.fullmatch(rest.strip().strip("().")):
            candidates.append({**_field(None, label_unit, source), "qualifier": "trace"})
        for cell in cells:
            cell_unit = _normalize_unit(cell["unit"])
            unit = cell_unit or label_unit or implied_unit
            if cell_unit and label_unit and cell_unit != label_unit:
                ambiguous = True
                continue
            if unit != expected_unit and not (
                basis and expected_unit in _MASS_IN_GRAMS and unit in _MASS_IN_GRAMS
            ):
                continue
            token = cell["value"]
            limit = " ".join((cell["limit"] or "").casefold().split())
            if limit in {">", ">=", "≥", "more than", "at least"}:
                value = _number(token)
                qualifier = _qualifier_from_limit(limit)
                if value != float("inf") and qualifier:
                    candidates.append({**_field(None, unit, source), "limit": value, "qualifier": qualifier})
                    continue
            if len(token) > 1 and token.isdecimal() and int(token[0]) == 0:
                ambiguous = True
                observed_units.append(unit)
                continue
            value = _number(token)
            if value == float("inf"):
                ambiguous = True
                continue
            item = _field(value, unit, source)
            if limit or match["label_limit"]:
                qualifier = _qualifier_from_limit(limit or match["label_limit"])
                if qualifier:
                    item.update(value=None, limit=value, qualifier=qualifier)
                else:
                    item.update(value=None, limit=value, issue="ambiguous_reading")
            if daily_value is not None:
                item["daily_value_percent"] = daily_value
            candidates.append(item)
        if not cells and daily_value is not None and not table:
            candidates.append({**_field(None, label_unit, source), "daily_value_percent": daily_value})

    quantified = [item for item in candidates if item["value"] is not None or item.get("qualifier")]
    if quantified:
        candidates = quantified
    distinct = {
        (item["value"], item["unit"], item.get("limit"), item.get("qualifier"))
        for item in candidates
    }
    if len(distinct) == 1 and not ambiguous:
        return candidates[0]
    result = _field(None, observed_units[0] if len(set(observed_units)) == 1 else None, "\n".join(source_lines) or None)
    if ambiguous or len(distinct) > 1:
        result["issue"] = "ambiguous_reading"
        if len(distinct) > 1:
            result["candidates"] = candidates
    return result


def _extract_labeled_value(
    pattern: re.Pattern[str],
    lines: list[str],
    group: str,
) -> tuple[str | None, str | None]:
    matches = [
        (line, match.group(group).strip())
        for line in lines
        if (match := pattern.match(line)) is not None
        and match.group(group).strip()
    ]
    if len(matches) != 1:
        return None, "\n".join(line for line, _ in matches) or None
    source_text, value = matches[0]
    return value, source_text


def _extract_ingredients(lines: list[str]) -> tuple[str | None, str | None]:
    starts = [
        (index, match.group("value").strip(), line)
        for index, line in enumerate(lines)
        if (match := _INGREDIENTS.match(line))
    ]
    if len(starts) != 1:
        return None, "\n".join(line for _, _, line in starts) or None

    start_index, first_line, source_line = starts[0]
    first_parts = _INLINE_INGREDIENT_STOP.split(first_line, maxsplit=1)
    value_parts = [first_parts[0]] if first_parts[0] else []
    source_parts = [source_line]
    for line in lines[start_index + 1 :] if len(first_parts) == 1 else []:
        content = _INGREDIENT_MARGIN.sub("", line).lstrip(" |‘’'\"[(")
        if (_INGREDIENT_STOP.match(content) or _INGREDIENT_NET_WEIGHT.match(content)
                or _DECLARATION.match(content) or not any(character.isalpha() for character in line)):
            break
        if line.strip():
            parts = _INLINE_INGREDIENT_STOP.split(line, maxsplit=1)
            value_parts.append(parts[0].strip())
            source_parts.append(line)
            if len(parts) > 1:
                break
    cleaned_parts = [_INGREDIENT_MARGIN.sub("", part) for part in value_parts]
    # A symbol at the end of a wrapped line can be an OCR read of the
    # surrounding border. Only remove it when the next line starts a word.
    for index in range(len(cleaned_parts) - 1):
        if re.match(r"[A-Za-z]", cleaned_parts[index + 1]):
            cleaned_parts[index] = re.sub(r"\s+[¥§]\s*$", "", cleaned_parts[index])
    ingredients_text = " ".join(cleaned_parts).strip()
    ingredients_text = re.sub(r"\blodised(?=\s+salt\b)", "Iodised", ingredients_text, flags=re.I)
    source_text = "\n".join(source_parts)
    # A clipped opening square bracket can appear as a vertical stroke at
    # the start of the next printed line. Repair only a balanced list.
    if _split_ingredients(ingredients_text, ocr_layout=True) is None:
        repairs = []
        for index, part in enumerate(value_parts[1:], 1):
            if re.match(r"^\|\s*(?=[A-Za-z])", part):
                candidate = " ".join([*value_parts[:index], "[" + part[1:].lstrip(), *value_parts[index + 1:]])
                if _split_ingredients(candidate, ocr_layout=True):
                    repairs.append(candidate)
        if len(repairs) == 1:
            ingredients_text = repairs[0]
    return ingredients_text or None, source_text


def _split_ingredients(ingredients_text: str, *, ocr_layout=False) -> list[str] | None:
    parts: list[str] = []
    delimiters: list[str] = []
    start = 0
    closing_for = {"(": ")", "[": "]"}
    opening_for = {closing: opening for opening, closing in closing_for.items()}

    for index, character in enumerate(ingredients_text):
        if character in closing_for:
            delimiters.append(closing_for[character])
        elif character in opening_for:
            if not delimiters or delimiters.pop() != character:
                return None
        elif not delimiters:
            conjunction = (_INGREDIENT_CONJUNCTION.match(ingredients_text, index)
                           if ocr_layout and character.isspace() else None)
            compound_break = ocr_layout and character == "." and _INGREDIENT_COMPOUND_BREAK.match(
                ingredients_text, index,
            )
            if character not in ",;" and not conjunction and not compound_break:
                continue
            if character == "," and index > 0 and index + 1 < len(ingredients_text) and (
                ingredients_text[index - 1].isdigit() and ingredients_text[index + 1].isdigit()
            ):
                continue
            parts.append(ingredients_text[start:index].strip())
            start = conjunction.end() if conjunction else index + 1

    if delimiters:
        return None
    parts.append(ingredients_text[start:].strip())
    if not parts or any(not part for part in parts):
        return None
    return parts


def split_ingredients_text(ingredients_text: str) -> list[str] | None:
    """Split a label ingredient list without splitting nested groups."""
    return _split_ingredients(ingredients_text)


def _split_declaration_items(value: str) -> list[str]:
    parts: list[str] = []
    delimiters: list[str] = []
    start = 0
    closing_for = {"(": ")", "[": "]"}
    opening_for = {closing: opening for opening, closing in closing_for.items()}

    for index, character in enumerate(value):
        if character in closing_for:
            delimiters.append(closing_for[character])
        elif character in opening_for:
            if not delimiters or delimiters.pop() != character:
                return [value.strip()] if value.strip() else []
        elif character in ",;" and not delimiters:
            part = value[start:index].strip().rstrip(".")
            if part:
                parts.append(part)
            start = index + 1

    if delimiters:
        return [value.strip()] if value.strip() else []
    final_part = value[start:].strip().rstrip(".")
    if final_part:
        parts.append(final_part)
    return parts


def label_text_lines(text: str) -> list[str]:
    """Separate inline warnings without treating ingredient parentheses as declarations."""
    text = re.sub(r"this[ \t]*\n[ \t]*product[ \t]+contains\b", "this product contains", text, flags=re.I)
    text = re.sub(r"(?<=[.;])\s+(?=ingredients?\s*:)", "\n", text, flags=re.I)
    return [
        part.strip() for line in text.splitlines()
        for part in _DECLARATION_BOUNDARY.split(line) if part.strip()
    ]


def _extract_allergen_declarations(lines: list[str]) -> tuple[dict, dict, dict]:
    collected = {"contains": [], "potential": [], "cross": []}
    sources = {kind: [] for kind in collected}
    for index, line in enumerate(lines):
        match = _DECLARATION.match(line)
        kind = next((key for key in collected if match and match[key]), "contains")
        match = match or _ALLERGEN_HEADING.match(line)
        if not match:
            continue
        value = match["value"].strip(" :;-")
        if kind == "cross":
            value = re.sub(r"^(?:with|that\s+(?:also\s+)?(?:handles?|processes|uses?))\s+", "", value, flags=re.I)
        source = line
        # Continue an explicitly wrapped list, stopping at a new label section.
        while index + 1 < len(lines) and (
            not value or value.endswith((",", ";")) or value.casefold().endswith(" and")
        ):
            continuation = lines[index + 1]
            if _DECLARATION.match(continuation) or _INGREDIENT_STOP.match(continuation) or not _DECLARED_ALIAS.search(continuation):
                break
            value = f"{value} {continuation}".strip()
            source += "\n" + continuation
            index += 1
        if (
            not value
            or re.match(r"(?:less than|a source of|no\b|only\b|\d)", value, re.I)
            or (kind == "contains" and re.match(
                r"(?:added\s+flavou?r|permitted\s+|flavou?ring\b)", value, re.I,
            ))
            or (match.re is _ALLERGEN_HEADING and re.match(r"see\b|for\b|refer\b", value, re.I))
            or (kind == "contains" and match.re is _DECLARATION and ":" not in line
                and not _DECLARED_ALIAS.search(value))
        ):
            continue
        collected[kind].extend(_split_declaration_items(value))
        sources[kind].append(source)
    return tuple(
        _field(list(dict.fromkeys(items)) or None, source_text="\n".join(sources[kind]) or None)
        for kind, items in collected.items()
    )


_OCR_FSSAI_DIGIT_MAP = {
    "O": "0",
    "Q": "0",
    "D": "0",
    "I": "1",
    "L": "1",
    "S": "5",
    "B": "8",
    "G": "6",
    "Z": "2",
    "T": "7",
}


def _normalize_fssai_number(value: str | None) -> str | None:
    if value is None:
        return None
    digits = []
    for character in value.strip():
        if character.isdigit():
            digits.append(character)
            continue
        if character.isalpha():
            digit = _OCR_FSSAI_DIGIT_MAP.get(character.upper())
            if digit is not None:
                digits.append(digit)
            continue
        if character in " -_/|.:\t":
            continue
        if character in ",;":
            continue
    normalized = "".join(digits)
    if len(normalized) != 14:
        return None
    return normalized


def _extract_fssai_license(lines: list[str]) -> dict:
    matches: list[tuple[str, str | None]] = []
    for index, line in enumerate(lines):
        match = _FSSAI_LICENSE.match(line)
        if match is not None:
            number = _normalize_fssai_number(match.group("number"))
            source_text = line
            if number is None and index + 1 < len(lines):
                number_match = _FSSAI_NUMBER_ONLY.match(lines[index + 1])
                if number_match:
                    number = _normalize_fssai_number(number_match.group("number"))
                    source_text = f"{line}\n{lines[index + 1]}"
            matches.append((source_text, number))
            continue

        if "fssai" in line.casefold() or _FSSAI_LOGO_TEXT.fullmatch(line):
            candidate = _FSSAI_CANDIDATE.search(line)
            if candidate is not None:
                number = _normalize_fssai_number(candidate.group(0))
                if number is not None:
                    matches.append((line, number))
                    continue
            following = next((entry for entry in lines[index + 1:index + 3] if entry.strip()), "")
            if following and ("fssai" in line.casefold() or _LICENSE_LINE.match(following)):
                candidate = _FSSAI_CANDIDATE.search(following)
                if candidate is not None:
                    number = _normalize_fssai_number(candidate.group(0))
                    if number is not None:
                        matches.append((f"{line}\n{following}", number))

    if len(matches) != 1 or matches[0][1] is None:
        return _field(
            None,
            source_text="\n".join(line for line, _ in matches) or None,
        )
    source_text, number = matches[0]
    assert number is not None
    return _field(number, source_text=source_text)


_BRAND = re.compile(r"^\s*brand(?: name)?\s*[:–-]\s*(?P<value>[^|]{1,120})$", re.I)
_NET_QUANTITY = re.compile(
    rf"^\s*net\s*(?:wt\.?|weight|quantity|contents?)\s*[:–-]?\s*(?P<value>(?:{_NUMBER})\s*(?:kg|g|ml|l|oz))\b", re.I,
)
_SERVINGS_COUNT = re.compile(
    rf"^\s*servings?\s+per\s+(?:container|pack(?:age)?|packet)[\s:|’‘-]*(?P<value>(?:about\s+)?(?:{_NUMBER}))\b", re.I,
)
_SERVINGS_COUNT_FIRST = re.compile(
    rf"^[\s|]*(?P<value>(?:about\s+)?(?:{_NUMBER}))\s+"
    r"(?:servings?\s+per\s+(?:container|pack(?:age)?|packet)|serves?\s+in\s+this\s+pack)\b", re.I,
)
_DIETARY = re.compile(
    r"^\s*(?:dietary\s+(?:information|declaration)\s*:\s*)?"
    r"(?P<value>suitable for (?:vegetarians|vegans)|vegetarian|non[ -]vegetarian|vegan|gluten[ -]free)\s*[.!]?\s*$", re.I,
)


def _validate_amounts(
    nutrients: dict, basis: str | None, *, serving_size: str | None = None, net_quantity: str | None = None,
) -> None:
    if basis not in {"per_100g", "per_100ml", "per_serving", "per_package"}:
        return
    mass = {
        name: item["value"] * _MASS_IN_GRAMS[item["unit"]]
        for name, item in nutrients.items()
        if item["value"] is not None and item["unit"] in _MASS_IN_GRAMS
    }
    measured = {"per_serving": metric_serving_amount(serving_size),
                "per_package": metric_package_amount(net_quantity)}.get(basis)
    mass_limit = 100 if basis == "per_100g" else measured[0] if measured and measured[1] == "per_100g" else None
    issues = {}
    if mass_limit is not None:
        issues.update((name, "implausible_amount") for name, amount in mass.items() if amount > mass_limit + .5)
        for name, per_gram in (("energy_kcal", 9), ("energy_kj", 37.66)):
            value = nutrients.get(name, {}).get("value")
            if value is not None and value > (mass_limit + .5) * per_gram:
                issues[name] = "implausible_amount"
    for child, parent in (
        ("added_sugar_g", "sugar_g"), ("sugar_g", "carbohydrates_g"),
        ("saturated_fat_g", "total_fat_g"), ("trans_fat_g", "total_fat_g"),
    ):
        if child in mass and parent in mass and child not in issues and parent not in issues and mass[child] > mass[parent] + .5:
            issues[child] = issues[parent] = "inconsistent_related_nutrients"
    kcal = nutrients.get("energy_kcal", {}).get("value")
    kj = nutrients.get("energy_kj", {}).get("value")
    if kcal is not None and kj is not None and abs(kcal - kj / 4.184) > max(10, .12 * kcal):
        issues["energy_kcal"] = issues["energy_kj"] = "inconsistent_energy_units"
    # A single line can print total energy and energy from fat side by side.
    # Use the latter as a consistency check without treating it as total energy.
    energy_source = nutrients.get("energy_kcal", {}).get("source_text") or ""
    fat_energy = re.search(r"\b(?:energy|calories)\s+from\s+fat\s*:?\s*(\d+(?:\.\d+)?)\s*kcal\b", energy_source, re.I)
    if kcal is not None and fat_energy and 0 <= (fat_kcal := float(fat_energy[1])) <= kcal:
        for name in ("total_fat_g", "saturated_fat_g", "trans_fat_g"):
            if name in mass and mass[name] * 9 > fat_kcal + max(9, fat_kcal * .25):
                issues.setdefault(name, "inconsistent_fat_energy")
    for name, issue in issues.items():
        item = nutrients[name]
        item.update(detected_value=item["value"], value=None, issue=issue)


def nutrition_column_rank(basis, nutrients, serving_size):
    def has_value(*names):
        return any(
            nutrients[name]["value"] is not None and nutrients[name]["unit"] in _MASS_IN_GRAMS
            for name in names
        )

    scoring_count = sum((
        has_value("sugar_g", "added_sugar_g"),
        has_value("sodium_mg", "salt_g"),
        has_value("saturated_fat_g"),
    )) if basis in {"per_100g", "per_100ml"} or basis == "per_serving" and serving_size else 0
    count = sum(item["value"] is not None for item in nutrients.values())
    return scoring_count, bool(count), {"per_100g": 4, "per_100ml": 3, "per_serving": 2, "per_package": 1, None: 0}[basis], count


_INLINE_NUTRITION = re.compile(
    r"\b(?:nutrition(?:al)?\s+(?:facts|information|values?|declaration)|"
    r"informaci[oó]n nutricional|declara[cç][aã]o nutricional|"
    r"valeurs? nutritionnell?es?(?: moyennes?)?|(?:gemiddelde )?voedingswaarde)\b", re.I,
)
_INLINE_BOUNDARY = re.compile(
    r"(?:(?<=[a-zµμ])\s+(?=%\s*(?:rda|dv)\b)|"
    r"\s+(?=(?:(?:recommended\s+dietary|net\s+(?:weight|quantity)|"
    r"store\s+in|best\s+before)\b|ingredients?\s*:)))", re.I
)


_NUTRIENT_ROW_START = re.compile(
    r"(?<!\w)(?:" + "|".join(label for label, _ in _NUTRIENT_DEFINITIONS.values()) + r")\b",
    re.I,
)
_ROW_LEFT_MARKS = re.compile(r"^[\s\W_]*(?:[A-Za-z]{1,3}\s*[\])|]\s*)?[\s\W_]*$")
_TRANSLATION_PREFIX = re.compile(r"^(?P<label>[^\W\d_](?:[^\W\d_]| ){1,33})\s*/", re.I)
_STANDARD_LABEL = re.compile(r"^(?:of which\s+)?(?:" + "|".join(
    label for label, _ in _NUTRIENT_DEFINITIONS.values()
) + r")$", re.I)
_LOCALIZED_HEADINGS = (
    (r"energi|energ[ií]a|[eé]nergie|valor energ[eé]tico", "Energy"),
    (r"fett|grasas|l[ií]pidos|mati[èé]res grasses|vetten", "Total Fat"),
    (r"(?:varav\s+)?m[äa]ttat fett|gesättigte fettsäuren|"
     r"(?:de las cuales )?saturadas|dos quais saturados|acides gras satur[eé]s|"
     r"verzadigde vetzuren", "Saturated Fat"),
    (r"kolhydrater|glucides|hidratos de carbono|koolhydraten", "Carbohydrate"),
    (r"(?:varav\s+)?sockerarter|sucres|(?:de los cuales )?az[uú]cares|"
     r"(?:dos quais )?a[cç][uú]cares|suikers", "Total Sugars"),
    (r"prote[ií]nas?|eiweiß|prot[eé]ines|eiwitten", "Protein"),
    (r"salz|sal|sel|zout", "Salt"),
    (r"vezels|fibres alimentaires", "Dietary Fiber"),
)

_COMPACT_HEADING = re.compile(
    r"(?<!\w)(?:of\s+which\s+)?(?P<label>" + "|".join(
        dict.fromkeys([label for label, _ in _NUTRIENT_DEFINITIONS.values()]
                      + [words for words, _ in _LOCALIZED_HEADINGS])
    ) + r")(?![^\W\d_])",
    re.I,
)
_COMPACT_AMOUNT = rf"(?:{_BOUND}\s*)?(?:{_NUMBER})\s*(?:{_ENERGY_UNITS}|{_MASS_UNITS})(?!\w)"
_COMPACT_PERCENT = rf"(?:{_NUMBER})\s*%\s*(?:D[VY]|RDA|RI)?"
_COMPACT_REFERENCE = rf"(?:\(\s*)?{_COMPACT_PERCENT}\s*\)?"
_COMPACT_QUANTITY = re.compile(
    rf"^[ \t:|]*(?:[–-][ \t]*)?(?:\.{{2,}}[ \t]*)?"
    rf"(?P<unit>\(\s*(?:{_ENERGY_UNITS}|{_MASS_UNITS})\s*\))?[ \t:]*(?:[–-][ \t]*)?"
    rf"(?P<amount>{_COMPACT_AMOUNT}(?:\s*/\s*{_COMPACT_AMOUNT})?"
    rf"|(?:{_BOUND}\s*)?{_NUMBER}|traces?)"
    rf"(?:[ \t,.;]*{_COMPACT_REFERENCE})?[ \t,.;:|]*$",
    re.I,
)
_REVERSED_CLAUSE = re.compile(rf"^[\s;,:]*(?P<amount>{_COMPACT_AMOUNT})\s+(?:of\s+)?$", re.I)
_ADDED_CLAUSE = re.compile(
    rf"\(\s*incl(?:udes?)?\.?\s+(?P<amount>{_COMPACT_AMOUNT})\s+added\s+sugars?"
    rf"(?:\s*,\s*(?P<reference>{_COMPACT_PERCENT}))?\s*\)", re.I,
)
_PERCENT_COLUMN = re.compile(r"\bper[ \t]+serv(?:e|ing)\s*\(?\s*%\s*\)?\s*(?:RDA|DV)\b", re.I)
_BRACKET_REFERENCE = re.compile(rf"\s*(?:\[|//)\s*(?P<value>{_NUMBER})\s*[\]}}]")
_SECONDARY_PORTION = re.compile(
    rf"\(\s*{_COMPACT_AMOUNT}(?:\s*/\s*{_COMPACT_AMOUNT})?"
    rf"(?:\s*[-–]\s*{_COMPACT_PERCENT})?\s*\)|"
    rf"\(\s*(?:{_NUMBER})[^()\n%]{{0,30}}[-–]\s*{_COMPACT_PERCENT}\s*\)", re.I,
)
_PORTION_REFERENCE = re.compile(r"\b(?:portie|portion)\b[^)\n]{0,62}\bRI\b", re.I)
_PANEL_END = re.compile(
    r"^[\W_]*(?:ingredients?\b|store\s+in\b|storage\b|best\s+before\b|"
    r"contains\b|may\s+contain\b|net\s+(?:weight|quantity)\b|"
    r"recommended\s+dietary\s+allowance\b)", re.I,
)
_PANEL_BASIS_PREFIX = re.compile(r"[\s|*[(]*(?:(?:approx(?:imate)?\.?|typical)\s+)?(?:values?\s+)?", re.I)


def canonical_nutrient_heading(text):
    return next((name for words, name in _LOCALIZED_HEADINGS if re.fullmatch(words, text, re.I)), text)


def _compact_label(label):
    label = re.sub(r"^of\s+which\s+", "", label, flags=re.I)
    return canonical_nutrient_heading(label)


def _same_heading(left, right):
    return any(
        re.fullmatch(pattern, left, re.I) and re.fullmatch(pattern, right, re.I)
        for pattern, _ in _NUTRIENT_DEFINITIONS.values()
    )


def _compact_rows(line, source, *, paragraph, percent_column=False, portion_reference=False):
    """Normalize complete clauses into the same rows used for table text."""
    working = line
    if percent_column:
        working = _BRACKET_REFERENCE.sub(r" \g<value>% ", working)
        working = re.sub(r"(?<=\d)q\b", "g", working, flags=re.I)
    if portion_reference:
        working = _SECONDARY_PORTION.sub(" ", working)
    added = list(_ADDED_CLAUSE.finditer(working))
    working = _ADDED_CLAUSE.sub(lambda match: " " * len(match[0]), working)
    headings = list(_COMPACT_HEADING.finditer(working))
    if not headings:
        return []
    prefix = working[:headings[0].start()]
    reversed_clauses = bool(_REVERSED_CLAUSE.fullmatch(prefix))
    if not reversed_clauses and not re.fullmatch(r'''[\s|_•–—*"'“”‘’]*''', prefix) and not (
        paragraph and re.search(rf"(?:{_COMPACT_AMOUNT}|{_COMPACT_PERCENT})[^,;]*[,;]\s*$", prefix, re.I)
    ):
        return []
    if not paragraph and len(headings) < 2:
        return []
    clauses = []
    for index, match in enumerate(headings):
        label = _compact_label(match["label"])
        following = headings[index + 1] if index + 1 < len(headings) else None
        stop = following.start() if following else len(working)
        tail = working[match.end():stop]
        # A translated heading separated by a slash or dash shares one amount.
        if following and re.fullmatch(r"[\s/–-]+", tail) and _same_heading(
            label, _compact_label(following["label"]),
        ):
            continue
        if index:
            previous = headings[index - 1]
            if re.fullmatch(r"\s*/\s*", working[previous.end():match.start()]) and not _same_heading(
                _compact_label(previous["label"]), label,
            ):
                continue
        if reversed_clauses:
            previous = headings[index - 1].end() if index else 0
            beginning = working[previous:match.start()]
            amount = _REVERSED_CLAUSE.fullmatch(beginning)
            if amount and (not index or re.match(r"\s*[,;]", beginning)) and (
                re.match(r"\s*[,;]", tail) if following else not tail.strip(". ")
            ):
                clauses.append(_NutritionRow(f"{label} {amount['amount']}", source))
            continue
        # Localized "of which" and unsupported rows delimit the preceding amount.
        tail = re.split(
            r"(?<=[\s,;])(?:of which|dont|waarvan)\s*[:–-]?\s*$|"
            r"\s*[,;/]\s*(?=(?:mono|poly)[ -]*unsaturat|vit(?:amin\b|\.)|iodine\b)|"
            r"(?<=%)\s*(?:mono|poly)\s*$",
            tail.strip(), maxsplit=1, flags=re.I,
        )[0].rstrip(" –-([")
        tail = re.sub(r"^([:.\s–-]*)[Oo](?=\s*(?:mg|g)\b)", r"\g<1>0", tail)
        quantity = _COMPACT_QUANTITY.fullmatch(tail)
        if not quantity:
            continue
        amount, unit = quantity["amount"], quantity["unit"]
        if not unit and not re.search(r"[a-zµμ]$", amount, re.I) and not label.casefold().startswith("calor"):
            continue
        # Retain the daily value in the normalized row for the existing parser.
        reference = re.search(_COMPACT_PERCENT, tail[quantity.end("amount"):], re.I)
        row = " ".join(part for part in (label, unit, amount, reference[0] if reference else None) if part)
        clauses.append(_NutritionRow(row, source))
        if _same_heading(label, "Total Sugars"):
            for child in added:
                if match.end() <= child.start() < stop:
                    clauses.append(_NutritionRow(
                        f"Added Sugars {child['amount']} {child['reference'] or ''}".strip(), source,
                    ))
    return clauses


def _clean_nutrition_row(line):
    key = _NUTRIENT_ROW_START.search(line)
    if key and _ROW_LEFT_MARKS.fullmatch(line[:key.start()]):
        line = line[key.start():]
    localized = _TRANSLATION_PREFIX.match(line.lstrip(" -–~"))
    if localized:
        line = line.lstrip(" -–~")
        heading = canonical_nutrient_heading(localized["label"].strip())
        if not _STANDARD_LABEL.fullmatch(heading):
            return line
        amounts = list(_NUMERIC_TOKEN.finditer(line[localized.end():]))
        # A slash-delimited translation is discarded only when the end of
        # the same line preserves a complete printed amount and unit.
        valid = [amount for amount in amounts if amount["unit"]]
        if valid and amounts[0] is valid[0]:
            trailing = line[localized.end() + valid[0].start():]
            if re.fullmatch(r"[\s\d.,mgkjcalKJ/|]+[:;]?\s*", trailing, re.I):
                line = f"{heading} {trailing}"
    return line


def _nutrition_rows(lines):
    """Read compact inline panels while keeping the original text as evidence."""
    joined = []
    for line in lines:
        if joined and re.search(r"\bamount\s+%\s*$", joined[-1], re.I) and re.fullmatch(
            r"(?:(?:servings?\s+per\s+(?:container|pack(?:age|et)?))\s*:?\s*"
            rf"(?:{_NUMBER})\s+)?per\s+serv(?:e|ing)\s+(?:rda|dv|ri)\b[\W_]*",
            line, re.I,
        ):
            # PDF/page OCR reads across the two header rows. The first row
            # identifies an amount column and a separate percentage column.
            previous = joined[-1]
            joined[-1] = _NutritionRow("Amount Per Serve | % RDA", f"{previous}\n{line}")
        elif joined and (
            re.search(r"\b(?:per|por|par)\s*:?\s*$", joined[-1], re.I) and _BASIS_CONTINUATION.match(line)
            or re.search(r"\bamount\s+per\s*$", joined[-1], re.I)
            and re.match(r"^serv(?:e|ing)\s*:", line, re.I)
        ):
            previous = joined[-1]
            joined[-1] = _NutritionRow(previous + " " + line.strip(" |:"),
                                       f"{getattr(previous, 'source_text', previous)}\n{line}")
        elif joined and re.search(r"\bpor\s*/\s*per\s*$", joined[-1], re.I) and re.match(
            r"^nutrition declaration\s+[1lI][0O]{2}\s*(?:g|ml)\b", line, re.I
        ):
            previous = joined[-1]
            joined[-1] = _NutritionRow(previous + " " + line[len("nutrition declaration"):].strip(),
                                       f"{previous}\n{line}")
        elif joined and re.search(r"\bnutrition\b.*\bper\b[ |]+per\b", joined[-1], re.I) and re.match(
            r"^[| ]*information\b.*\b[1lI][0O]{2}\s*g\b.*\bserv(?:e|ing)\b", line, re.I
        ):
            joined[-1] = "Nutrition Information Per 100 g | Per Serving"
        else:
            joined.append(line)
    # OCR sometimes reads the compact printed gram glyph as q. Restrict
    # normalization to a standalone unit inside parentheses after a label.
    rows = []
    in_panel = False
    other_section = False
    percent_column = False
    portion_reference = False
    split_serving_header = False
    skip = set()
    for index, raw in enumerate(joined):
        if index in skip:
            continue
        printed = getattr(raw, "source_text", raw)
        line = re.sub(r"(?<=\w)\s*\(q\)", " (g)", raw, flags=re.I)
        if _PANEL_END.match(line):
            other_section |= in_panel
            in_panel = percent_column = portion_reference = False
            split_serving_header = False
            rows.append("")
            continue
        marker = _INLINE_NUTRITION.search(line)
        if marker:
            in_panel = True
            line = line[marker.start():]
        percentages = _PERCENT_COLUMN.search(line)
        if percentages:
            line = line[:percentages.start()].rstrip(" [|(")
        bases = _basis_matches(line)
        if other_section and not marker and not (
            bases and _PANEL_BASIS_PREFIX.fullmatch(line[:bases[0][0]])
        ):
            continue
        if bases:
            in_panel = True
            split_serving_header = isinstance(raw, _NutritionRow) and raw == "Amount Per Serve | % RDA"
        if in_panel:
            other_section = False
        percent_column |= bool(percentages and bases)
        portion_reference |= bool(in_panel and _PORTION_REFERENCE.search(line))
        if in_panel:
            original = _INLINE_BOUNDARY.split(line, maxsplit=1)[0]
            if split_serving_header and any(unit == "g" and re.match(rf"^\W*{label}\s*\(9g?\)\s+\d", original, re.I)
                   for label, unit in _NUTRIENT_DEFINITIONS.values()):
                original = re.sub(r"\(9g?\)", "(g)", original, count=1)
            if bases and (start := _COMPACT_HEADING.search(original, bases[-1][1])):
                caption = original[:start.start()].rstrip(" :|")
                if re.fullmatch(r"[\s):|\]]*", original[bases[-1][1]:start.start()]) or re.search(
                    r"[:)]\s*$", caption,
                ):
                    rows.append(_NutritionRow(caption, printed))
                    original = original[start.start():]
            elif (marker and not bases
                  and (start := _COMPACT_HEADING.search(original, marker.end() - marker.start()))
                  and re.fullmatch(r"[\s:|]*", original[marker.end() - marker.start():start.start()])):
                rows.append(_NutritionRow(original[:start.start()], printed))
                original = original[start.start():]

            # Join only a marked continuation. A bare number on another line
            # may be a neighboring table cell and stays with the existing parser.
            if index + 1 < len(joined):
                continuation = joined[index + 1]
                last = list(_COMPACT_HEADING.finditer(original))
                wrapped = (
                    last and re.fullmatch(r"\s*(?:[-/:–]|\([^)]{1,12}\))\s*", original[last[-1].end():])
                    and re.match(rf"^(?:{_COMPACT_AMOUNT}|{_NUMBER}\s*[/)])", continuation, re.I)
                    or re.match(r"^(?:/\s*)?\d+(?:[.,]\d+)?\s*kcal\b", continuation, re.I)
                    and re.search(r"\d\s*kj\s*/?\s*$", original, re.I)
                    or re.search(r"\(\s*incl(?:udes?)?\.?\s+" + _COMPACT_AMOUNT + r"\s*$", original, re.I)
                    and re.match(r"^added\s+sugars?\b[^)]*\)", continuation, re.I)
                )
                if wrapped:
                    if original.endswith("/"):
                        continuation = continuation.lstrip("/ ")
                    original += " " + continuation
                    printed += "\n" + getattr(continuation, "source_text", continuation)
                    skip.add(index + 1)
            if (portion_reference and (start := _COMPACT_HEADING.search(original))
                    and re.search(r"\bRI\b", original[:start.start()], re.I)):
                original = original[start.start():]
            clauses = _compact_rows(
                original, printed,
                paragraph=bool(marker or percent_column or portion_reference or re.search(r"[,;()]", original)),
                percent_column=percent_column, portion_reference=portion_reference,
            )
            if clauses and (len(clauses) > 1 or len(list(_COMPACT_HEADING.finditer(original))) > 1
                            or not any(pattern.match(original) for pattern in _NUTRIENT_PATTERNS.values())
                            or percent_column or portion_reference):
                rows.extend(clauses)
                continue
            line = _clean_nutrition_row(original)
            translated = _TRANSLATION_PREFIX.match(original.lstrip(" -–~"))
            if line == original.lstrip(" -–~") and translated and _STANDARD_LABEL.fullmatch(
                canonical_nutrient_heading(translated["label"].strip())
            ) and index + 1 < len(joined):
                continuation = joined[index + 1]
                next_translation = _TRANSLATION_PREFIX.match(continuation)
                if re.fullmatch(r"[^\W\d_][^\d%]{1,120}[\d.,][\w\s.,|/]*", continuation) and (
                    not _NUTRIENT_ROW_START.match(continuation)
                    and not (next_translation and _STANDARD_LABEL.fullmatch(
                        canonical_nutrient_heading(next_translation["label"].strip())
                    ))
                    and not _INGREDIENT_STOP.match(continuation)
                ):
                    combined = _clean_nutrition_row(original + " " + continuation)
                    if combined != line and any(pattern.match(combined) for pattern in _NUTRIENT_PATTERNS.values()):
                        line = combined
                        printed += "\n" + continuation
        rows.append(_NutritionRow(line, printed) if line != printed else line)
    return rows


def _nutrition_panel_rows(rows):
    split = [0]
    row_count = 0
    for index, row in enumerate(rows):
        if _INLINE_NUTRITION.search(row) and row_count >= 2:
            split.append(index)
            row_count = 0
        if any(pattern.match(row) for pattern in _NUTRIENT_PATTERNS.values()):
            row_count += 1
    return [rows[start:end] for start, end in zip(split, [*split[1:], len(rows)], strict=True)]


def _parse_panel(rows, serving_size):
    # A basis labels the amounts that follow it. Percentage legends and
    # allowance notes below the table cannot supply a missing amount heading.
    first_nutrient = next((index for index, row in enumerate(rows) if any(
        pattern.match(row) and (_NUMERIC_TOKEN.search(row) or _TRACE_TOKEN.search(row))
        for pattern in _NUTRIENT_PATTERNS.values()
    )), len(rows))
    headers = rows[:first_nutrient]
    basis, _ = _extract_basis("\n".join(headers))
    source = "\n".join(dict.fromkeys(
        getattr(row, "source_text", row) for row in headers if _basis_matches(row)
    )) or None
    table = _table_header(headers)
    if table:
        source = getattr(rows[table[1]], "source_text", rows[table[1]])
    columns = {
        key: {field: _parse_nutrient(field, rows, key, table) for field in _NUTRIENT_DEFINITIONS}
        for key in (table[0] if table else [basis])
    }
    for key, column in columns.items():
        _validate_amounts(column, key, serving_size=serving_size)
    basis = max(columns, key=lambda key: nutrition_column_rank(key, columns[key], serving_size))
    return basis, source, columns


def parse_label_text(ocr_text: str) -> dict:
    """Parse conservative, review-required fields from raw OCR text."""
    lines = label_text_lines(ocr_text)
    product_name, product_source = _extract_labeled_value(
        _PRODUCT_NAME,
        lines,
        "value",
    )
    serving_size_text, serving_size_unit, serving_size_source = (
        _extract_serving_size(lines)
    )
    panels = [_parse_panel(rows, serving_size_text) for rows in _nutrition_panel_rows(_nutrition_rows(lines))]
    selected_panel = max(range(len(panels)), key=lambda index: nutrition_column_rank(
        panels[index][0], panels[index][2][panels[index][0]], serving_size_text,
    ))
    basis, basis_source, nutrition_columns = panels[selected_panel]
    nutrients = nutrition_columns[basis]
    ingredients_text, ingredients_source = _extract_ingredients(lines)
    ingredients = (
        _split_ingredients(ingredients_text, ocr_layout=True)
        if ingredients_text is not None
        else None
    )
    allergens, may_contain, cross_contact = _extract_allergen_declarations(lines)
    fssai_license_number = _extract_fssai_license(lines)

    brand = _extract_labeled_value(_BRAND, lines, "value")
    net_quantity = _extract_labeled_value(_NET_QUANTITY, lines, "value")
    servings = _extract_labeled_value(_SERVINGS_COUNT, lines, "value")
    if servings[0] is None:
        servings = _extract_labeled_value(_SERVINGS_COUNT_FIRST, lines, "value")
    dietary = _extract_labeled_value(_DIETARY, lines, "value")
    extracted_fields = {
        "product_name": _field(product_name, source_text=product_source),
        "basis": _field(basis, source_text=basis_source),
        "serving_size_text": _field(
            serving_size_text,
            unit=serving_size_unit,
            source_text=serving_size_source,
        ),
        "ingredients_text": _field(
            ingredients_text,
            source_text=ingredients_source,
        ),
        "ingredients": _field(ingredients, source_text=ingredients_source),
        "allergens": allergens,
        "may_contain": may_contain,
        "cross_contact": cross_contact,
        "fssai_license_number": fssai_license_number,
        "nutrients": nutrients,
        "brand": _field(brand[0], source_text=brand[1]),
        "net_quantity": _field(net_quantity[0], source_text=net_quantity[1]),
        "servings_per_package": _field(servings[0], source_text=servings[1]),
        "dietary_declaration": _field(dietary[0], source_text=dietary[1]),
    }
    review_required_fields = [
        "product_name",
        "basis",
        "serving_size_text",
        *nutrients,
        "ingredients",
        "allergens",
        "may_contain",
        "cross_contact",
        "fssai_license_number",
    ]

    return {
        "product_name": extracted_fields["product_name"],
        "basis": basis,
        "serving_size_text": serving_size_text,
        "nutrients": nutrients,
        "nutrition_columns": [
            {"basis": column_basis, "nutrients": column}
            for column_basis, column in nutrition_columns.items() if column_basis
        ],
        "other_nutrition_readings": [
            {"basis": key, "nutrients": column}
            for index, (_, _, columns) in enumerate(panels) if index != selected_panel
            for key, column in columns.items() if any(item["value"] is not None for item in column.values())
        ],
        **{name: extracted_fields[name] for name in ("brand", "net_quantity", "servings_per_package", "dietary_declaration")},
        "ingredients_text": ingredients_text,
        "ingredients": ingredients,
        "allergens": allergens,
        "may_contain": may_contain,
        "cross_contact": cross_contact,
        "fssai_license_number": fssai_license_number,
        "extracted_fields": extracted_fields,
        "review_required_fields": review_required_fields,
        "ocr_text": ocr_text,
    }
