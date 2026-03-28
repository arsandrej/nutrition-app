"""
Maps USDA FoodData Central nutrient IDs and names to the internal NutritionRecord schema.
Reference: https://fdc.nal.usda.gov/fdc-app.html#/food-details/
"""
from __future__ import annotations
from typing import Any, Dict, Optional
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'shared-models'))
from models import NutritionRecord, Macros, Micros

# USDA nutrient ID → internal field name
USDA_NUTRIENT_MAP: Dict[int, str] = {
    1008: "calories_kcal",
    1003: "protein_g",
    1005: "carbs_g",
    1004: "fat_g",
    1079: "fiber_g",
    2000: "sugar_g",
    1258: "saturated_fat_g",
    # Vitamins
    1106: "vitamin_a_mcg",
    1165: "vitamin_b1_mg",
    1166: "vitamin_b2_mg",
    1167: "vitamin_b3_mg",
    1175: "vitamin_b6_mg",
    1178: "vitamin_b12_mcg",
    1162: "vitamin_c_mg",
    1114: "vitamin_d_mcg",
    1109: "vitamin_e_mg",
    1185: "vitamin_k_mcg",
    1177: "folate_mcg",
    # Minerals
    1087: "calcium_mg",
    1089: "iron_mg",
    1090: "magnesium_mg",
    1091: "phosphorus_mg",
    1092: "potassium_mg",
    1093: "sodium_mg",
    1095: "zinc_mg",
    1103: "selenium_mcg",
    1253: "cholesterol_mg",
}

MACRO_FIELDS = {"calories_kcal", "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "saturated_fat_g"}
MICRO_FIELDS = {
    "vitamin_a_mcg", "vitamin_b1_mg", "vitamin_b2_mg", "vitamin_b3_mg",
    "vitamin_b6_mg", "vitamin_b12_mcg", "vitamin_c_mg", "vitamin_d_mcg",
    "vitamin_e_mg", "vitamin_k_mcg", "calcium_mg", "iron_mg", "magnesium_mg",
    "phosphorus_mg", "potassium_mg", "sodium_mg", "zinc_mg", "selenium_mcg",
    "folate_mcg", "cholesterol_mg",
}


def map_usda_food(usda_data: Dict[str, Any]) -> NutritionRecord:
    """Convert a USDA FoodData Central food detail response to NutritionRecord."""
    macros_data: Dict[str, Optional[float]] = {}
    micros_data: Dict[str, Optional[float]] = {}

    nutrients = usda_data.get("foodNutrients", [])
    for nutrient_entry in nutrients:
        # Foundation / SR Legacy format
        nutrient = nutrient_entry.get("nutrient", nutrient_entry)
        nutrient_id = nutrient.get("id") or nutrient_entry.get("nutrientId")
        amount = nutrient_entry.get("amount")
        if amount is None:
            amount = nutrient_entry.get("value")

        if nutrient_id and amount is not None:
            field = USDA_NUTRIENT_MAP.get(int(nutrient_id))
            if field:
                if field in MACRO_FIELDS:
                    macros_data[field] = float(amount)
                elif field in MICRO_FIELDS:
                    micros_data[field] = float(amount)

    description = (
        usda_data.get("description")
        or usda_data.get("lowercaseDescription", "")
        or "Unknown food"
    )

    return NutritionRecord(
        source="usda",
        source_id=str(usda_data.get("fdcId", "")),
        canonical_name=description.title(),
        serving_basis="per_100g",
        macros=Macros(**macros_data),
        micros=Micros(**micros_data),
        confidence=0.95,
    )


def map_usda_search_result(item: Dict[str, Any]) -> Dict[str, Any]:
    """Extract a lightweight summary from a USDA search result item."""
    return {
        "fdc_id": item.get("fdcId"),
        "description": item.get("description", ""),
        "food_category": item.get("foodCategory", ""),
        "data_type": item.get("dataType", ""),
        "brand": item.get("brandOwner", ""),
    }
