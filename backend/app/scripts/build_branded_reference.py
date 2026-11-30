"""Build a small offline snapshot from the USDA branded-food CSV download."""
import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from datetime import date
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

NUTRIENTS = {
    "1008": ("energy", "kcal"), "1003": ("protein", "g"), "1005": ("carbohydrates", "g"),
    "2000": ("sugar", "g"), "1235": ("added_sugar", "g"), "1004": ("total_fat", "g"),
    "1258": ("saturated_fat", "g"), "1093": ("sodium", "mg"), "1079": ("fiber", "g"),
}
INDIAN_BRANDS = {
    "parle", "parle platina", "britannia", "deep indian kitchen", "deep indian gourmet",
    "kitchens of india", "gits", "mtr", "haldiram's", "bikaji", "maggi",
}
FAMILIAR_BRAND = re.compile(
    r"cheerios|kellogg|post consumer|quaker|general mills|hershey|lindt|cadbury|nestle|lay.s|frito|"
    r"quest|kind|clif|rxbar|nissin|maruchan|koyo|doritos|pringles|nabisco|mcvitie|oreo|pepperidge",
    re.I,
)
CATEGORIES = {
    "Cookies & Biscuits": ("biscuits", r"cookies?|biscuits?|digestive|shortbread"),
    "Chips, Pretzels & Snacks": ("potato chips", r"(?:potato.*(?:chips?|crisps?)|(?:chips?|crisps?).*potato)"),
    "All Noodles": ("instant noodles", r"ramen|instant|maggi"),
    "Cereal": ("breakfast cereals", r"cereal|cheerios|flakes|granola|muesli"),
    "Candy": ("chocolate", r"chocolate.*(?:bar|square)|(?:bar|square).*chocolate"),
    "Breads & Buns": ("bread", r"bread|loaf"),
    "Frozen Bread & Dough": ("flatbread", r"naan|roti|paratha|flatbread"),
    "Other Snacks": ("savory snacks", r"namkeen|bhujia|bhuja|sev|bombay mix|mixture"),
    "Frozen Dinners & Entrees": ("", r"biryani|dal|paneer|samosa|chana masala|tikka masala"),
    "Entrees, Sides & Small Meals": ("", r"biryani|dal|paneer|samosa|chana masala|tikka masala"),
    "Pizza Mixes & Other Dry Dinners": ("instant noodles", r"ramen|instant noodles|maggi.*noodles"),
}
QUOTAS = {
    "biscuits": 20, "potato chips": 12, "instant noodles": 12, "chocolate": 11,
    "breakfast cereals": 12, "protein bars": 10, "bread": 6, "flatbread": 8,
    "savory snacks": 8, "biryani": 4, "lentil meals": 4, "paneer meals": 4,
    "samosas": 4, "chana masala": 4, "tikka masala": 4,
}


def rows(archive, table):
    path = next(name for name in archive.namelist() if name.endswith("/" + table + ".csv"))
    with TextIOWrapper(archive.open(path), encoding="utf-8-sig", newline="") as file:
        yield from csv.DictReader(file)


def classify(group, name):
    if re.search(r"variety pack|assortment|breadsticks?|prepared with milk", name, re.I):
        return None
    if re.search(r"\bprotein\b.*\bbars?\b", name, re.I) and "bar" in group.casefold():
        return "protein bars"
    category, pattern = CATEGORIES.get(group, ("", r"(?!.)"))
    if not re.search(pattern, name, re.I):
        return None
    if category:
        if category == "instant noodles" and re.search(r"prepared|cooked", name, re.I):
            return None
        return category
    prepared = {
        "biryani": r"biryani", "lentil meals": r"\b(?:daal|dal)\b", "paneer meals": r"paneer",
        "samosas": r"samosas?", "chana masala": r"chana masala", "tikka masala": r"tikka masala",
    }
    return next((key for key, match in prepared.items() if re.search(match, name, re.I)), None)


def snapshot(archive, verified_on):
    groups = defaultdict(list)
    for row in rows(archive, "branded_food"):
        brand = row["brand_name"] or row["brand_owner"]
        priority = int(brand.casefold() in INDIAN_BRANDS)
        if (
            not row["ingredients"] or row["discontinued_date"]
            or row["serving_size_unit"].casefold() not in {"g", "grm"}
            or not row["serving_size"] or not float(row["serving_size"]) > 0
        ):
            continue
        group = row["branded_food_category"]
        if group not in CATEGORIES and "bar" not in group.casefold():
            continue
        if priority or FAMILIAR_BRAND.search(brand) or group == "Breads & Buns":
            groups[row["fdc_id"]] = (row, brand, priority)
    candidates = defaultdict(list)
    for row in rows(archive, "food"):
        identity = groups.get(row["fdc_id"])
        if not identity:
            continue
        source, brand, priority = identity
        name = row["description"].strip()
        category = classify(source["branded_food_category"], name)
        if not category or len(name) > 150 or len(brand) > 120:
            continue
        if category == "instant noodles" and source["preparation_state_code"].casefold() in {"prepared", "cooked"}:
            continue
        candidates[category].append((priority, row["publication_date"], name, brand, source))

    shortlisted = {}
    for category, records in candidates.items():
        by_name, by_code = set(), set()
        for priority, publication, name, brand, source in sorted(records, key=lambda item: item[:2], reverse=True):
            # Collapse alternate package sizes with the same label name.
            title = re.sub(r"\b\d+(?:\.\d+)?\s*(?:oz|lb|g|ct)\b", "", f"{brand} {name}", flags=re.I)
            key = re.sub(r"[^a-z0-9]", "", title.casefold())
            code = source["gtin_upc"].lstrip("0")
            if key in by_name or code in by_code or not code:
                continue
            by_name.add(key)
            by_code.add(code)
            shortlisted[source["fdc_id"]] = (category, priority, publication, name, brand, source)
            if len(by_name) >= 4 * QUOTAS[category]:
                break

    amounts = defaultdict(dict)
    conflicting = defaultdict(set)
    for row in rows(archive, "food_nutrient"):
        fdc_id = row["fdc_id"]
        metric = NUTRIENTS.get(row["nutrient_id"])
        if fdc_id not in shortlisted or metric is None or not row["amount"]:
            continue
        name, unit = metric
        value = float(row["amount"])
        # Exclude incoherent values while retaining explicitly reported zeroes.
        if not 0 <= value <= {"kcal": 900, "g": 100, "mg": 100000}[unit]:
            continue
        previous = amounts[fdc_id].setdefault(name, value)
        if previous != value:
            conflicting[fdc_id].add(name)

    results = []
    counts = Counter()
    for fdc_id, (category, _, publication, title, brand, row) in shortlisted.items():
        values = {key: value for key, value in amounts[fdc_id].items() if key not in conflicting[fdc_id]}
        if counts[category] >= QUOTAS[category] or len(values) < 6 or len(
            {"saturated_fat", "sugar", "sodium"}.intersection(values)
        ) < 2:
            continue
        title = title.title() if title.isupper() else title
        title = title.strip(" ,")
        brand = brand.title() if brand.isupper() else brand
        market = "US" if row["market_country"] in {"United States", "US"} else row["market_country"]
        results.append({
            "fdc_id": fdc_id, "name": title, "brand": brand, "category": category, "market": market,
            "serving": f"{float(row['serving_size']):g} g", "amounts": values,
            "ingredients": row["ingredients"][:20000], "published": publication, "verified_on": verified_on,
        })
        counts[category] += 1
    return results, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verified-on", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    with ZipFile(args.archive) as archive:
        records, counts = snapshot(archive, args.verified_on.isoformat())
    args.output.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(len(records), dict(counts))


if __name__ == "__main__":
    main()
