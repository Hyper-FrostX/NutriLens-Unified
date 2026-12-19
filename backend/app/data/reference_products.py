"""Nutrition and allergy evidence transcribed from manufacturer labels.

Source names identify the market. Values stay on the published basis, including
salt where the manufacturer declares salt. A missing statement remains unknown.
"""

import json
from datetime import date
from pathlib import Path

from app.schemas.catalog import ProductImportInput
from app.services.label_parser import (
    _extract_allergen_declarations,
    _extract_ingredients,
    label_text_lines,
)

_LABEL_UNITS = {
    "energy": "kcal", "total_fat": "g", "saturated_fat": "g", "trans_fat": "g",
    "carbohydrates": "g", "sugar": "g", "added_sugar": "g", "fiber": "g",
    "protein": "g", "salt": "g", "sodium": "mg",
}


def _label(
    source_id, brand, market, name, category, source_url, amounts, *,
    serving=None, basis="per_100g", ingredients=None, allergens=None, may_contain=None,
    verified_on=date(2026, 11, 30), source_license="Manufacturer label facts", source_name=None, barcode=None,
    barcode_source_url=None,
):
    return ProductImportInput(
        product_name=name, brand=brand, category=category, barcode=barcode, barcode_source_url=barcode_source_url,
        source_name=source_name or f"{brand} ({market})", source_product_id=source_id,
        source_url=source_url, source_license=source_license, verified_on=verified_on,
        serving_size_text=serving, ingredients_text=ingredients,
        declared_allergens=allergens, may_contain=may_contain,
        nutrients=[
            dict(nutrient_name=key, amount=amount, unit=_LABEL_UNITS[key], basis=basis)
            for key, amount in amounts.items()
        ],
    )


REFERENCE_PRODUCTS = (
    _label(
        "gb-rich-tea", "McVitie's", "UK", "Rich Tea Classic", "biscuits",
        "https://www.mcvities.com/en-gb/rich-tea-classic",
        dict(energy=460, total_fat=15.7, saturated_fat=7.4, carbohydrates=71.1, sugar=18.6,
             fiber=3, protein=7.2, salt=0.81),
        ingredients="Wheat flour, sugar, palm oil, glucose-fructose syrup, barley malt extract, raising agents, salt",
        allergens=["Wheat", "Barley"], may_contain=["Soy"],
    ),
    _label(
        "gb-digestives-original", "McVitie's", "UK", "Original Digestives", "biscuits",
        "https://mcvities.com/en-gb/original",
        dict(energy=483, total_fat=21.3, saturated_fat=10.1, carbohydrates=63.6, sugar=15.1,
             fiber=3.7, protein=7, salt=1.3),
        ingredients="Wheat flour, palm oil, wholemeal wheat flour, sugar, partially inverted sugar syrup, raising agents, salt",
        allergens=["Wheat"], may_contain=["Milk"],
    ),
    _label(
        "gb-lightly-salted", "Walkers", "UK", "Lightly Salted Potato Crisps", "potato chips",
        "https://www.walkers.co.uk/our-range/less-salt/lightly-salted",
        dict(energy=526, total_fat=31, saturated_fat=2.5, carbohydrates=53, sugar=0.4,
             fiber=6.5, protein=6.4, salt=0.67),
        ingredients="Potatoes, sunflower and rapeseed oils, salt, antioxidants",
        may_contain=["Milk", "Wheat", "Gluten", "Barley", "Soy", "Celery", "Mustard"],
    ),
    _label(
        "gb-ready-salted", "Walkers", "UK", "Ready Salted Potato Crisps", "potato chips",
        "https://www.walkers.co.uk/our-range/walkers-crisps/ready-salted",
        dict(energy=518, total_fat=31, saturated_fat=2.5, carbohydrates=52, sugar=0.4,
             fiber=3.9, protein=6.4, salt=1.3),
        ingredients="Potatoes, sunflower and rapeseed oils, salt, antioxidants",
        may_contain=["Milk", "Wheat", "Gluten", "Barley", "Soy", "Celery", "Mustard"],
    ),
    _label(
        "gb-excellence-85", "Lindt", "UK", "Excellence Dark 85% Cocoa Chocolate", "chocolate",
        "https://www.lindt.co.uk/lindt-excellence-dark-85-chocolate-bar-100g",
        dict(energy=584, total_fat=46, saturated_fat=27, carbohydrates=22, sugar=15, protein=12.5, salt=0.02),
        ingredients="Cocoa mass, fat-reduced cocoa, cocoa butter, demerara sugar, vanilla",
        may_contain=["Tree nuts", "Milk", "Soy", "Sesame"],
    ),
    _label(
        "us-asian-vegetable-reduced-sodium", "Koyo", "US", "Asian Vegetable Ramen, Reduced Sodium", "instant noodles",
        "https://www.koyonoodles.com/products/ramen/asian-vegetable-ramen-reduced-sodium.html",
        dict(energy=210, total_fat=1, saturated_fat=0, trans_fat=0, carbohydrates=43, fiber=1,
             sugar=2, added_sugar=0, protein=7, sodium=490),
        basis="per_serving", serving="1 package (60 g)",
        ingredients="Wheat flour, sea salt, mushroom powder, onion, garlic, chili, ginger, peas, bell pepper, green onion, black pepper, kombu",
        allergens=["Wheat"],
    ),
    _label(
        "us-original-cheerios", "General Mills", "US", "Original Cheerios", "breakfast cereals",
        "https://www.cheerios.com/es/products/original-cheerios",
        dict(energy=140, total_fat=2.5, saturated_fat=0.5, trans_fat=0, carbohydrates=29, fiber=4,
             sugar=2, added_sugar=1, protein=5, sodium=190),
        basis="per_serving", serving="39 g",
        ingredients="Whole grain oats, corn starch, sugar, salt, tripotassium phosphate, vitamins and minerals",
    ),
    _label(
        "ca-all-bran-flakes-36g", "Kellogg's", "CA", "All-Bran Flakes Cereal", "breakfast cereals",
        "https://smartlabel.kelloggs.com/en_CA/Product/Index/00064100219038",
        dict(energy=120, total_fat=1, saturated_fat=0, trans_fat=0, carbohydrates=30,
             fiber=6, sugar=5, protein=4, sodium=220),
        basis="per_serving", serving="36 g",
        ingredients="Whole grain wheat, wheat bran, sugar, corn and barley malt extract, salt, vitamins and minerals",
        allergens=["Wheat", "Barley"], barcode="00064100219038", verified_on=date(2026, 12, 10),
        barcode_source_url="https://smartlabel.kelloggs.com/en_CA/Product/Index/00064100219038",
    ),
    _label(
        "gb-cravendale-semi-skimmed", "Arla", "UK", "Cravendale Semi-Skimmed Milk", "milk",
        "https://www.arlafoods.co.uk/brands/arla-cravendale/milky-inspiration/what-is-filtered-milk/",
        dict(energy=49, total_fat=1.7, saturated_fat=1, sugar=4.8, protein=3.6),
        basis="per_100ml", ingredients="Milk", allergens=["Milk"],
    ),
    _label(
        "gb-zero-sugar", "Coca-Cola", "UK", "Coca-Cola Zero Sugar", "soft drinks",
        "https://www.coca-cola.com/gb/en/brands/coca-cola-zero-sugar",
        dict(energy=0.3, total_fat=0, saturated_fat=0, carbohydrates=0, sugar=0, protein=0, salt=0.005),
        basis="per_100ml",
        ingredients="Carbonated water, caramel colour, phosphoric acid, aspartame, acesulfame potassium, steviol glycosides, flavourings, caffeine, sodium citrates",
    ),
    _label(
        "us-chocolate-chip-cookie-dough", "Quest", "US", "Chocolate Chip Cookie Dough Protein Bar", "protein bars",
        "https://www.questnutrition.com/products/chocolate-chip-cookie-dough-protein-bar",
        dict(energy=190, total_fat=9, saturated_fat=3, trans_fat=0, carbohydrates=22, fiber=12,
             sugar=1, added_sugar=0, protein=21, sodium=220),
        basis="per_serving", serving="1 bar (60 g)",
        ingredients="Milk protein, whey protein, polydextrose, almonds, water, chocolate, erythritol, cocoa butter, glycerin, flavourings, salt, sunflower or soy lecithin, stevia, sucralose",
        allergens=["Milk", "Almonds", "Soy"], may_contain=["Peanuts", "Tree nuts"],
    ),
    _label(
        "in-parle-g-8901719101090", "Parle", "India", "Parle-G Gluco Biscuits", "biscuits",
        "https://images.openfoodfacts.org/images/products/890/171/910/1090/nutrition_en.10.full.jpg",
        dict(energy=454, total_fat=13, saturated_fat=6, carbohydrates=77.3, sugar=25, protein=6.8, salt=0.7),
        ingredients="Wheat flour, sugar, palm oil, glucose-fructose syrup, raising agents, salt, milk solids, flavouring, emulsifier",
        barcode="8901719101090", barcode_source_url="https://order.asiaexpressfood.nl/en/6630-1-parle-g-koekjes-familiepak",
        verified_on=date(2026, 11, 30), source_license="Package photo via Open Food Facts, CC BY-SA",
    ),
    _label(
        "in-lays-8901491000789", "Lay's", "India", "Lay's India's Magic Masala", "potato chips",
        "https://images.openfoodfacts.org/images/products/890/149/100/0789/nutrition_en.20.full.jpg",
        dict(energy=537, protein=6.9, carbohydrates=52.9, sugar=2.5, added_sugar=0.2, total_fat=33.1,
             saturated_fat=12.5, trans_fat=0.1, sodium=993),
        ingredients="Potato, palmolein oil, rice bran oil, spices and condiments, salt, sugar, tomato powder, citric acid",
        verified_on=date(2026, 11, 30), source_license="Package photo via Open Food Facts, CC BY-SA",
    ),
    _label(
        "in-amul-taaza-8901262150064", "Amul", "India", "Taaza Toned Milk", "milk",
        "https://images.openfoodfacts.org/images/products/890/126/215/0064/nutrition_en.39.full.jpg",
        dict(energy=58.2, total_fat=3, saturated_fat=2, trans_fat=0, carbohydrates=4.8, sugar=4.8,
             added_sugar=0, protein=3, sodium=37),
        basis="per_100ml", ingredients="Milk", verified_on=date(2026, 11, 30),
        source_license="Package photo via Open Food Facts, CC BY-SA",
    ),
    _label(
        "in-maggi-masala-2023", "Maggi", "India", "Maggi 2-Minute Masala Noodles", "instant noodles",
        "https://www.nestle.in/sites/g/files/pydnoa451/files/2023-07/Brochure%206-7-2023%20V2.pdf",
        dict(energy=272, saturated_fat=5.7, total_fat=9.5, sugar=1.3, sodium=718.8),
        basis="per_serving", serving="70 g", verified_on=date(2026, 11, 30),
    ),
    _label(
        "in-maggi-masala-cuppa", "Maggi", "India", "Maggi Masala Cuppa Noodles", "instant noodles",
        "https://www.maggi.in/en/product/maggi-masala-cuppa-noodles/",
        dict(energy=443, protein=8.3, carbohydrates=59.2, sugar=3.2, fiber=3.3, total_fat=19.2,
             saturated_fat=11.2, trans_fat=0.11, sodium=1355.8),
        verified_on=date(2026, 11, 30),
    ),
    _label(
        "in-maggi-chicken", "Maggi", "India", "Maggi Chicken Noodles", "instant noodles",
        "https://www.maggi.in/en/product/maggi-chicken-noodles/",
        dict(energy=434, protein=8.5, carbohydrates=64.9, sugar=2.1, fiber=2, total_fat=15.6,
             saturated_fat=7.2, trans_fat=0.12, sodium=1255),
    ),
    _label(
        "in-amul-plain-protein-lassi", "Amul", "India", "High Protein Plain Lassi", "lassi",
        "https://shop.amul.com/en/product/amul-high-protein-plain-lassi-200-ml-or-pack-of-30",
        dict(energy=107, protein=15, added_sugar=0), basis="per_serving", serving="200 ml",
        allergens=["Milk"], verified_on=date(2026, 11, 30),
    ),
)

_INDIA_REVIEW_DATE = date(2026, 12, 10)


def _india_label(source_id, brand, name, category, url, amounts, **evidence):
    return _label(
        source_id, brand, "India", name, category, url, amounts,
        verified_on=_INDIA_REVIEW_DATE, **evidence,
    )


_INDIA_REFERENCE_PRODUCTS = (
    _india_label(
        "in-maggi-spinach-atta", "Maggi", "Vegetable Spinach Atta Noodles", "instant noodles",
        "https://www.maggi.in/en/product/maggi-vegetable-spinach-atta-noodles/",
        dict(energy=427, protein=10.6, carbohydrates=63.5, sugar=2.9, fiber=6,
             total_fat=14.2, saturated_fat=6.5, trans_fat=0.11, sodium=1105),
    ),
    _india_label(
        "in-maggi-chicken-cuppa", "Maggi", "Chicken Cuppa Noodles", "instant noodles",
        "https://www.maggi.in/en/product/maggi-chicken-cuppa-noodles/",
        dict(energy=468, protein=8.6, carbohydrates=63.2, sugar=2, fiber=2.4,
             total_fat=20.1, saturated_fat=11.2, trans_fat=0.13, sodium=1350),
    ),
    _india_label(
        "in-maggi-pazzta-cheesy-tomato", "Maggi", "Pazzta Cheesy Tomato Twist", "instant pasta",
        "https://www.maggi.in/en/product/maggi-pazzta-cheesy-tomato-twist/",
        dict(energy=339, protein=10.3, carbohydrates=69.8, sugar=7.6, fiber=4.2,
             total_fat=2.1, saturated_fat=1.4, trans_fat=0.1, sodium=1218.1),
    ),
    _india_label(
        "in-maggi-rich-tomato-ketchup", "Maggi", "Rich Tomato Ketchup", "table sauces",
        "https://www.maggi.in/en/product/maggi-rich-tomato-ketchup/",
        dict(energy=139, protein=1.2, carbohydrates=33.5, sugar=30.8, fiber=1.8,
             total_fat=0, saturated_fat=0, sodium=1026),
    ),
    _india_label(
        "in-maggi-hot-sweet-tomato-chilli", "Maggi", "Hot & Sweet Tomato Chilli Sauce", "table sauces",
        "https://www.maggi.in/en/product/maggi-hot-sweet-tomato-chilli-sauce/",
        dict(energy=154, protein=0.5, carbohydrates=38, sugar=37.4, fiber=1,
             total_fat=0, saturated_fat=0, sodium=1020.7),
    ),
    _india_label(
        "in-maggi-special-masala", "Maggi", "Special Masala Noodles", "instant noodles",
        "https://www.maggi.in/en/product/maggi-2-minute-special-masala-instant-noodles/",
        dict(energy=409, protein=9.6, carbohydrates=60.3, sugar=2.3, fiber=2.3,
             total_fat=14.4, saturated_fat=6.3, trans_fat=0.12, sodium=1072),
    ),
    _india_label(
        "in-maggi-atta-masala", "Maggi", "Nutri-licious Atta Masala Noodles", "instant noodles",
        "https://www.maggi.in/en/product/maggi-nutri-licious-atta-masala-noodles/",
        # The label gives upper bounds rather than exact saturated and trans fat values.
        dict(energy=325, protein=7.7, carbohydrates=57.2, sugar=2.5, added_sugar=1.4,
             fiber=4.4, total_fat=9.2, sodium=1141.8),
    ),
    _india_label(
        "in-maggi-oats-masala", "Maggi", "Nutri-licious Oats Masala Noodles", "instant noodles",
        "https://www.maggi.in/en/product/maggi-nutri-licious-oats-masala-noodles/",
        dict(energy=445, protein=9.1, carbohydrates=63.5, sugar=3.1, fiber=4,
             total_fat=17.2, saturated_fat=7.2, trans_fat=0.12, sodium=1224.3),
    ),
    _india_label(
        "in-maggi-chilly-chow-cuppa", "Maggi", "Chilly Chow Cuppa Noodles", "instant noodles",
        "https://www.maggi.in/en/product/maggi-chilly-chow-cuppa-noodles/",
        dict(energy=432, protein=8.8, carbohydrates=56.5, sugar=2.5, fiber=2.7,
             total_fat=19, saturated_fat=11, trans_fat=0.15, sodium=1332.5),
    ),
    _india_label(
        "in-corn-flakes-original", "Kellogg's", "Corn Flakes Original", "breakfast cereals",
        "https://www.unboxhealth.in/explore/product/kellogg-s-corn-flakes-original/c115cb3c-20eb-4533-9ce6-bf9044fb06ce",
        dict(protein=6.7, carbohydrates=86.9, total_fat=1, sugar=9.2, fiber=2.5,
             saturated_fat=0.6, trans_fat=0, sodium=490),
        # Ingredient and warning declarations from the Kellogg's India product page.
        ingredients="Corn grits (90%), sugar, cereal extract, iodized salt, vitamins, antioxidant (INS 307b), minerals",
        allergens=["Wheat", "Barley"], may_contain=["Soy", "Milk", "Oats", "Nuts"],
        source_name="Unbox Health and Kellogg's (India)", source_license="Publicly listed label facts",
    ),
)


def _india_label_snapshots():
    # The product pages separately publish package declarations and laboratory results.
    source = "https://www.unboxhealth.in/explore/product/"
    records = (
        ("sunfeast-farmlite-oats-almonds-cookies/e81baa4d-3ae3-4558-8ae9-7326c31949c3",
         "Sunfeast Farmlite", "Oats & Almonds Cookies", "biscuits",
         dict(protein=12.3, carbohydrates=62.5, total_fat=21.4, sugar=20.5, fiber=4.7,
              saturated_fat=9.6, trans_fat=0, sodium=423.6)),
        ("britannia-nutrichoice-high-fibre-digestive-biscuit/1e4f64a1-cbb0-4427-92fb-06d7100464d5",
         "Britannia", "NutriChoice High Fibre Digestive Biscuit", "biscuits",
         dict(protein=9.3, carbohydrates=68, total_fat=20.8, sugar=12.7, fiber=6.7,
              saturated_fat=10.3, trans_fat=0, sodium=362)),
        ("britannia-marie-gold-marie-biscuits/53c3dd65-242f-4a1a-b427-4b8b543e6788",
         "Britannia", "Marie Gold Biscuits", "biscuits",
         dict(protein=7.9, carbohydrates=79.5, total_fat=10.6, sugar=21.2,
              saturated_fat=5.1, trans_fat=0, sodium=316)),
        ("too-yumm-spicy-chilli-wafers-potato-chips/8c2e8764-4b6a-4370-b2bd-ce354f3f66a6",
         "Too Yumm", "Spicy Chilli Wafers Potato Chips", "potato chips",
         dict(protein=6.4, carbohydrates=55, total_fat=35, sugar=4.8, fiber=2.3,
              saturated_fat=8, trans_fat=0.2, sodium=610)),
        ("the-whole-truth-protein-bar-double-cocoa/e2d0aacc-c233-4d3b-b5e0-c98e8186c530",
         "The Whole Truth", "Double Cocoa Protein Bar", "protein bars",
         dict(protein=25.57, carbohydrates=37.69, total_fat=26.53, sugar=20, fiber=10.38,
              saturated_fat=6.53, trans_fat=0, sodium=14.03)),
        ("the-whole-truth-protein-bar---coffee-cocoa/43aca21b-4895-4239-8312-a4f5c0fcccb5",
         "The Whole Truth", "Coffee Cocoa Protein Bar", "protein bars",
         dict(protein=27.5, carbohydrates=37.31, total_fat=23.65, sugar=22.5, fiber=10.38,
              saturated_fat=5.77, trans_fat=0, sodium=11.15)),
        ("yogabar-20g-protein-bar---chocolate-brownie/45ff54a3-efa3-4b87-8c72-7b404b005ee9",
         "Yogabar", "20g Protein Bar Chocolate Brownie", "protein bars",
         dict(protein=29.57, carbohydrates=38.57, total_fat=20.57, sugar=21.57, fiber=12.71,
              saturated_fat=3.86, trans_fat=0, sodium=103.57)),
        ("akshayakalpa-organic-whole-wheat-bread/1717cbb8-1bd4-4c9d-b9ec-36f6d7f9a632",
         "Akshayakalpa Organic", "Whole Wheat Bread", "bread",
         dict(protein=7.8, carbohydrates=48.4, total_fat=2.5, sugar=5.4, sodium=381.4)),
    )
    return tuple(
        _india_label(
            path.rsplit("/", 1)[1], brand, name, category, source + path, values,
            source_name="Unbox Health (India)", source_license="Publicly listed label facts",
        )
        for path, brand, name, category, values in records
    )


def _usda_snapshot():
    path = Path(__file__).with_name("branded_reference_snapshot.json")
    labels = []
    for record in json.loads(path.read_text(encoding="utf-8")):
        lines = label_text_lines(f"Ingredients: {record['ingredients']}")
        ingredients, _ = _extract_ingredients(lines)
        declared, may_contain, shared_equipment = _extract_allergen_declarations(lines)
        precautionary = [*(may_contain["value"] or []), *(shared_equipment["value"] or [])] or None
        labels.append(_label(
            record["fdc_id"], record["brand"], record["market"], record["name"], record["category"],
            f"https://fdc.nal.usda.gov/food-details/{record['fdc_id']}/nutrients",
            record["amounts"], serving=record["serving"], ingredients=ingredients,
            allergens=declared["value"], may_contain=precautionary,
            verified_on=date.fromisoformat(record["verified_on"]), source_license="CC0",
            source_name=f"USDA FoodData Central ({record['market']})",
        ))
    return tuple(labels)


REFERENCE_PRODUCTS += _usda_snapshot() + _INDIA_REFERENCE_PRODUCTS + _india_label_snapshots()
