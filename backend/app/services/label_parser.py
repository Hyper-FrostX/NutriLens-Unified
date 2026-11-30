import re

from app.services.ingredient_allergen_aliases import ALLERGEN_ALIASES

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
_NUMERIC_TOKEN = re.compile(
    rf"(?<![\w<>=,.-])(?:(?P<limit><=|<|≤|less\s+than)\s*)?"
    rf"(?P<value>{_NUMBER})(?:[ \t]*(?P<unit>{_ENERGY_UNITS}|{_MASS_UNITS}))?"
    r"(?![\w,]|\.\d)(?![ \t]*%)", re.IGNORECASE,
)
_PERCENT_TOKEN = re.compile(rf"(?<![\w.,])(?P<value>{_NUMBER})\s*%")
_TRACE_TOKEN = re.compile(r"\btrace(?:s|\s+amounts?)?\b", re.I)

_NUTRIENT_DEFINITIONS = {
    "sugar_g": (r"(?:total[ \t]*)?sugars?", "g"),
    "added_sugar_g": (r"(?:(?:includes?|with)[ \t]+)?added[ \t]*sugars?", "g"),
    "sodium_mg": (r"sod[i1l]um", "mg"),
    "saturated_fat_g": (r"saturated[ \t]*fat(?:ty acids?)?|saturates", "g"),
    "energy_kcal": (r"(?:energy|calories?)", "kcal"),
    "energy_kj": (r"(?:energy|calories?)", "kJ"),
    "total_fat_g": (r"(?:total[ \t]*fat|fat)", "g"),
    "trans_fat_g": (r"trans[ \t]*fat(?:ty acids?)?", "g"),
    "carbohydrates_g": (
        r"(?:total[ \t]*)?(?:carbohydrates?|carbs?)",
        "g",
    ),
    "protein_g": (r"protein", "g"),
    "fiber_g": (r"(?:dietary[ \t]*)?fib(?:er|re)", "g"),
    "salt_g": (r"salt", "g"),
    "cholesterol_mg": (r"cholesterol", "mg"),
}
_NUTRIENT_PATTERNS = {
    field: re.compile(
        rf"^[ \t|_'‘’•–—-]*(?:of\s+which\s*:?\s*)?(?P<label>{label})"
        r"(?=[ \t]*(?:\(|[:\-]|[<≤.]|\d|[OoIil][ \t]*(?:mg|g)\b|trace\b|less\s+than|$))"
        rf"(?:[ \t]*\([ \t]*(?P<label_unit>{_ENERGY_UNITS if unit in ('kcal', 'kJ') else _MASS_UNITS})"
        rf"[ \t]*\))?(?:[ \t]*\(not[ \t]+more[ \t]+than\))?"
        rf"[ \t]*(?:[:]|[-–](?=[ \t]))?[ \t]*(?P<rest>.*)$",
        re.IGNORECASE,
    )
    for field, (label, unit) in _NUTRIENT_DEFINITIONS.items()
}
_BASIS_PATTERNS = {
    "per_serving": re.compile(
        r"\b(?:(?:amount[ \t]*[:\-]?[ \t]*(?:per|por|for)|per)[ \t]+"
        r"(?:serv(?:e|ing)|portion))\b",
        re.IGNORECASE,
    ),
    "per_100g": re.compile(r"\bper[ \t]*:?[ \t]*[1lI][0O]{2}[ \t]*(?:g|gms?|grams?)\b", re.IGNORECASE),
    "per_100ml": re.compile(r"\bper[ \t]*:?[ \t]*[1lI][0O]{2}[ \t]*(?:m[lI1]|millilit(?:er|re)s?)\b", re.IGNORECASE),
}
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
    r"^[ \t]*ingredients?[ \t]*:?[ \t]*(?P<value>.*?)[ \t]*$",
    re.IGNORECASE,
)
_INGREDIENT_STOP = re.compile(
    r"^[ \t]*(?:(?:this\s+product\s+)?contains|may[ \t]+contain|(?:for\s+)?allergen(?:s)?"
    r"(?:[ \t]+(?:information|advice|declaration))?|"
    r"nutrition(?:al)?[ \t]+(?:facts|information)|warning|storage|store\s+in\b|gluten[ -]free\b|"
    r"fssai\b|net[ \t]*(?:wt|weight|quantity|contents?)\b|"
    r"(?:manufactured|marketed|distributed|packed|imported)\s+by\b|"
    r"batch\b|best\s+before\b|country\s+of\s+origin\b|serving\s+size\b|"
    r"per[ \t]*100[ \t]*(?:g|ml)|"
    r"(?:(?:total|added|saturated|trans)[ \t]+)?"
    r"(?:fat|sugars?|sodium|protein|energy|calories?|"
    r"carbohydrates?|carbs?|dietary[ \t]+fib(?:er|re)|salt)"
    r"(?:[ \t]*\([ \t]*(?:g|mg|kcal|kj)[ \t]*\))?"
    r"(?:[ \t]*[:\-][ \t]*|[ \t]+\d))",
    re.IGNORECASE,
)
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


def _extract_basis(text: str) -> tuple[str | None, str | None]:
    lines = [line for line in text.splitlines() if not re.match(r"\s*(?:mrp|price|cost|ingredients?)\b", line, re.I)]
    matches = {
        basis: [
            line
            for line in lines
            if pattern.search(line) and not re.search(
                r"(?:\b(?:rda|daily allowance|daily value|reference intake)\b|%)[^\n]*\bper\s+serv",
                line, re.I,
            )
        ]
        for basis, pattern in _BASIS_PATTERNS.items()
    }
    found = [basis for basis, sources in matches.items() if sources]
    source_text = "\n".join(
        line
        for line in lines
        if any(pattern.search(line) for pattern in _BASIS_PATTERNS.values())
    ) or None
    if len(found) != 1:
        return None, source_text
    return found[0], source_text


def _number(value: str) -> float:
    if "," in value:
        grouped = value.count(",") > 1 or "." in value or re.fullmatch(r"[1-9]\d{0,2},\d{3}", value)
        value = value.replace(",", "") if grouped else value.replace(",", ".")
    return float(value)


def _table_header(lines: list[str]) -> tuple[tuple[str, ...], int] | None:
    """Accept co-located, explicitly labeled nutrition bases in printed order."""
    for row, line in enumerate(lines):
        columns = sorted(
            (match.start(), match.end(), basis)
            for basis, pattern in _BASIS_PATTERNS.items()
            for match in pattern.finditer(line)
            if not re.search(r"(?:%\s*(?:of\s*)?(?:rda|dv|ri)?|\brda)\s*$", line[:match.start()], re.I)
        )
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
        match = pattern.match(line)
        if match is None:
            continue

        source = line
        rest = match["rest"]
        if field == "energy_kcal" and match["label"].casefold().startswith("calor"):
            rest = re.split(r"\bcalories\s+from\s+fat\b", rest, maxsplit=1, flags=re.I)[0]
        if not rest.strip() and index + 1 < len(lines):
            continuation = lines[index + 1].strip()
            if re.match(r"^[<≤.\d]|^trace\b|^less\s+than", continuation, re.I):
                rest = continuation
                source = f"{line}\n{continuation}"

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
            elif basis == "per_serving" and len(cells) >= 2:
                serving_cells = [
                    cell for cell in cells
                    if _normalize_unit(cell["unit"]) == expected_unit
                ]
                if serving_cells:
                    cells = serving_cells[:1]
                else:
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
                continue
            if unit != expected_unit and not (
                basis and expected_unit in _MASS_IN_GRAMS and unit in _MASS_IN_GRAMS
            ):
                continue
            value = _number(cell["value"])
            if value == float("inf"):
                ambiguous = True
                continue
            item = _field(value, unit, source)
            if cell["limit"]:
                item.update(value=None, limit=value, qualifier="at_most" if cell["limit"] in {"<=", "≤"} else "less_than")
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
    value_parts = [first_line] if first_line else []
    source_parts = [source_line]
    for line in lines[start_index + 1 :]:
        if _INGREDIENT_STOP.match(line) or _DECLARATION.match(line):
            break
        if line.strip():
            value_parts.append(line.strip())
            source_parts.append(line)
    ingredients_text = " ".join(value_parts).strip()
    source_text = "\n".join(source_parts)
    return ingredients_text or None, source_text


def _split_ingredients(ingredients_text: str) -> list[str] | None:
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
        elif character in ",;" and not delimiters:
            if character == "," and index > 0 and index + 1 < len(ingredients_text) and (
                ingredients_text[index - 1].isdigit() and ingredients_text[index + 1].isdigit()
            ):
                continue
            parts.append(ingredients_text[start:index].strip())
            start = index + 1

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


def _validate_amounts(nutrients: dict, basis: str | None) -> None:
    if basis not in {"per_100g", "per_100ml", "per_serving"}:
        return
    mass = {
        name: item["value"] * _MASS_IN_GRAMS[item["unit"]]
        for name, item in nutrients.items()
        if item["value"] is not None and item["unit"] in _MASS_IN_GRAMS
    }
    issues = {
        name: "implausible_amount" for name, amount in mass.items()
        if amount > 100 and basis == "per_100g"
    }
    for child, parent in (
        ("added_sugar_g", "sugar_g"), ("sugar_g", "carbohydrates_g"),
        ("saturated_fat_g", "total_fat_g"), ("trans_fat_g", "total_fat_g"),
    ):
        if child in mass and parent in mass and mass[child] > mass[parent] + .5:
            issues[child] = issues[parent] = "inconsistent_related_nutrients"
    if basis == "per_100g":
        for name, limit in (("energy_kcal", 900), ("energy_kj", 3766)):
            if nutrients[name]["value"] is not None and nutrients[name]["value"] > limit:
                issues[name] = "implausible_amount"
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
    )) if basis and (basis != "per_serving" or serving_size) else 0
    count = sum(item["value"] is not None for item in nutrients.values())
    return scoring_count, bool(count), {"per_100g": 3, "per_100ml": 2, "per_serving": 1, None: 0}[basis], count


_INLINE_NUTRIENT = re.compile(
    r"(?<![\w])(?:of\s+which\s+)?(?:" + "|".join(
        label for label, _ in _NUTRIENT_DEFINITIONS.values()
    ) + r")\b(?=\s*(?:\([^)]{1,20}\))?[\s:|]*[<.\d])",
    re.I,
)
_INLINE_NUTRITION = re.compile(
    r"\bnutrition(?:al)?\s+(?:facts|information|values?)\b", re.I
)
_INLINE_BOUNDARY = re.compile(
    r"\s+(?=(?:%\s*(?:rda|dv)|recommended\s+dietary|net\s+(?:weight|quantity))\b)", re.I
)


_NUTRIENT_ROW_START = re.compile(
    r"(?<!\w)(?:" + "|".join(label for label, _ in _NUTRIENT_DEFINITIONS.values()) + r")\b",
    re.I,
)
_ROW_LEFT_MARKS = re.compile(r"^[\s\W_]*(?:[A-Za-z]{1,3}\s*[\])|]\s*)?[\s\W_]*$")
_TRANSLATION_PREFIX = re.compile(r"^(?P<label>[a-z ]{2,34})\s*/", re.I)
_STANDARD_LABEL = re.compile(r"^(?:of which\s+)?(?:" + "|".join(
    label for label, _ in _NUTRIENT_DEFINITIONS.values()
) + r")$", re.I)


def _clean_nutrition_row(line):
    key = _NUTRIENT_ROW_START.search(line)
    if key and _ROW_LEFT_MARKS.fullmatch(line[:key.start()]):
        line = line[key.start():]
    localized = _TRANSLATION_PREFIX.match(line)
    if localized and _STANDARD_LABEL.fullmatch(localized["label"].strip()):
        amounts = list(_NUMERIC_TOKEN.finditer(line[localized.end():]))
        # A slash-delimited translation is discarded only when the end of
        # the same line preserves a complete printed amount and unit.
        valid = [amount for amount in amounts if amount["unit"]]
        if valid:
            trailing = line[localized.end() + valid[0].start():]
            if re.fullmatch(r"[\s\d.,mgkjcalKJ/|]+", trailing):
                line = f"{localized['label'].strip()} {trailing}"
    return line


def _nutrition_rows(lines):
    """Read compact inline panels while keeping the original text as evidence."""
    joined = []
    for line in lines:
        if joined and re.search(r"\\bnutrition\\b.*\\bper\\b[ |]+per\\b", joined[-1], re.I) and re.match(
            r"^[| ]*information\\b.*\\b[1lI][0O]{2}\\s*g\\b.*\\bserv(?:e|ing)\\b", line, re.I
        ):
            joined[-1] = "Nutrition Information Per 100 g | Per Serving"
        else:
            joined.append(line)
    # OCR sometimes reads the compact printed gram glyph as q. Restrict
    # normalization to a standalone unit inside parentheses after a label.
    lines = [re.sub(r"(?<=\w)\s*\(q\)", " (g)", line, flags=re.I) for line in joined]
    rows = []
    in_panel = False
    for line in lines:
        marker = _INLINE_NUTRITION.search(line)
        if marker:
            in_panel = True
            line = line[marker.start():]
        if any(pattern.search(line) for pattern in _BASIS_PATTERNS.values()):
            in_panel = True
        if in_panel:
            line = _clean_nutrition_row(_INLINE_BOUNDARY.split(line, maxsplit=1)[0])
        candidates = list(_INLINE_NUTRIENT.finditer(line)) if in_panel else []
        if len(candidates) < 2:
            rows.append(line)
            continue
        prefix = line[:candidates[0].start()].strip()
        if prefix and (marker or any(pattern.search(prefix) for pattern in _BASIS_PATTERNS.values())):
            rows.append(prefix)
        rows.extend(
            line[match.start():end].strip(" |\t;:-")
            for match, end in zip(candidates, [m.start() for m in candidates[1:]] + [len(line)], strict=True)
        )
    return rows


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
    nutrition_rows = _nutrition_rows(lines)
    basis, basis_source = _extract_basis("\n".join(nutrition_rows))
    table = _table_header(nutrition_rows)
    if table:
        basis_source = nutrition_rows[table[1]]
    ingredients_text, ingredients_source = _extract_ingredients(lines)
    ingredients = (
        _split_ingredients(ingredients_text)
        if ingredients_text is not None
        else None
    )
    allergens, may_contain, cross_contact = _extract_allergen_declarations(lines)
    fssai_license_number = _extract_fssai_license(lines)

    nutrition_columns = {
        column_basis: {
            field: _parse_nutrient(field, nutrition_rows, column_basis, table)
            for field in _NUTRIENT_DEFINITIONS
        }
        for column_basis in (table[0] if table else [basis])
    }
    for column_basis, column in nutrition_columns.items():
        _validate_amounts(column, column_basis)
    basis = max(nutrition_columns, key=lambda key: nutrition_column_rank(
        key, nutrition_columns[key], serving_size_text
    ))
    nutrients = nutrition_columns[basis]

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
