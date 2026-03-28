"""
Maps Open Food Facts API v2 responses to the internal NutritionRecord schema.
OFF data is community-contributed and may be incomplete — always tag with lower confidence.
"""
from __future__ import annotations
from typing import Any, Dict, Optional
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'shared-models'))
from models import NutritionRecord, Macros, Micros

# OFF nutriment key → (internal_field, scale_factor)
# OFF stores nutrients per 100g under keys like "energy-kcal_100g"
OFF_NUTRIMENT_MAP: Dict[str, tuple[str, float]] = {
    "energy-kcal_100g":          ("calories_kcal", 1.0),
    "energy_100g":               ("calories_kcal", 0.239),  # kJ to kcal
    "proteins_100g":             ("protein_g", 1.0),
    "carbohydrates_100g":        ("carbs_g", 1.0),
    "fat_100g":                  ("fat_g", 1.0),
    "fiber_100g":                ("fiber_g", 1.0),
    "sugars_100g":               ("sugar_g", 1.0),
    "saturated-fat_100g":        ("saturated_fat_g", 1.0),
    "vitamin-a_100g":            ("vitamin_a_mcg", 1_000_000),  # g → mcg
    "vitamin-b1_100g":           ("vitamin_b1_mg", 1000),       # g → mg
    "vitamin-b2_100g":           ("vitamin_b2_mg", 1000),
    "vitamin-b3_100g":           ("vitamin_b3_mg", 1000),
    "vitamin-b6_100g":           ("vitamin_b6_mg", 1000),
    "vitamin-b12_100g":          ("vitamin_b12_mcg", 1_000_000),
    "vitamin-c_100g":            ("vitamin_c_mg", 1000),
    "vitamin-d_100g":            ("vitamin_d_mcg", 1_000_000),
    "vitamin-e_100g":            ("vitamin_e_mg", 1000),
    "vitamin-k_100g":            ("vitamin_k_mcg", 1_000_000),
    "calcium_100g":              ("calcium_mg", 1000),
    "iron_100g":                 ("iron_mg", 1000),
    "magnesium_100g":            ("magnesium_mg", 1000),
    "phosphorus_100g":           ("phosphorus_mg", 1000),
    "potassium_100g":            ("potassium_mg", 1000),
    "sodium_100g":               ("sodium_mg", 1000),
    "zinc_100g":                 ("zinc_mg", 1000),
    "selenium_100g":             ("selenium_mcg", 1_000_000),
    "folates_100g":              ("folate_mcg", 1_000_000),
    "cholesterol_100g":          ("cholesterol_mg", 1000),
}

MACRO_FIELDS = {"calories_kcal", "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "saturated_fat_g"}


def map_off_product(product: Dict[str, Any]) -> NutritionRecord:
    """Convert an OFF product dict (from product key of API response) to NutritionRecord."""
    nutriments = product.get("nutriments", {})
    macros_data: Dict[str, Optional[float]] = {}
    micros_data: Dict[str, Optional[float]] = {}

    for off_key, (field, scale) in OFF_NUTRIMENT_MAP.items():
        val = nutriments.get(off_key)
        if val is not None:
            try:
                converted = float(val) * scale
                if field in MACRO_FIELDS:
                    # Don't overwrite a direct kcal reading with a kJ conversion
                    if field == "calories_kcal" and "calories_kcal" in macros_data:
                        continue
                    macros_data[field] = converted
                else:
                    micros_data[field] = converted
            except (TypeError, ValueError):
                continue

    name = (
        product.get("product_name_en")
        or product.get("product_name")
        or product.get("generic_name", "")
        or "Unknown product"
    )
    brand = product.get("brands", "")
    if brand:
        name = f"{name} ({brand})"

    # Data quality heuristic — OFF completeness score
    nutriscore = product.get("nutriscore_grade", "")
    nutriment_count = len([v for v in nutriments.values() if v is not None])
    confidence = min(0.75, 0.3 + (nutriment_count / 40) * 0.45)

    return NutritionRecord(
        source="openfoodfacts",
        source_id=product.get("code", product.get("_id", "")),
        canonical_name=name.strip(),
        serving_basis="per_100g",
        macros=Macros(**macros_data),
        micros=Micros(**micros_data),
        confidence=round(confidence, 2),
    )
