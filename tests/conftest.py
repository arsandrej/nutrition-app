"""
Shared pytest fixtures for NutriAPI tests.
Run from repo root: pytest tests/ -v
"""
import sys
import os
import json
import pytest
import httpx
from unittest.mock import AsyncMock, patch

# Make shared libs importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'libs', 'shared-models'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'libs', 'nutrient-mapper'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services', 'parser-service'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services', 'nutrition-service'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services', 'conversion-service'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services', 'recipe-service'))


# ─────────────────────────────────────────────
# Golden fixture data
# ─────────────────────────────────────────────

USDA_CHICKEN_BREAST = {
    "fdcId": 331960,
    "description": "Chicken breast, cooked, roasted",
    "dataType": "SR Legacy",
    "foodNutrients": [
        {"nutrient": {"id": 1008}, "amount": 165},   # calories
        {"nutrient": {"id": 1003}, "amount": 31.0},  # protein
        {"nutrient": {"id": 1005}, "amount": 0.0},   # carbs
        {"nutrient": {"id": 1004}, "amount": 3.6},   # fat
        {"nutrient": {"id": 1087}, "amount": 15.0},  # calcium
        {"nutrient": {"id": 1089}, "amount": 1.04},  # iron
        {"nutrient": {"id": 1092}, "amount": 256.0}, # potassium
        {"nutrient": {"id": 1093}, "amount": 74.0},  # sodium
        {"nutrient": {"id": 1162}, "amount": 0.0},   # vitamin C
    ],
}

USDA_WHITE_RICE = {
    "fdcId": 168878,
    "description": "Rice, white, long-grain, regular, cooked",
    "dataType": "SR Legacy",
    "foodNutrients": [
        {"nutrient": {"id": 1008}, "amount": 130},
        {"nutrient": {"id": 1003}, "amount": 2.7},
        {"nutrient": {"id": 1005}, "amount": 28.2},
        {"nutrient": {"id": 1004}, "amount": 0.28},
        {"nutrient": {"id": 1087}, "amount": 10.0},
        {"nutrient": {"id": 1093}, "amount": 1.0},
    ],
}

USDA_BANANA = {
    "fdcId": 173944,
    "description": "Bananas, raw",
    "dataType": "SR Legacy",
    "foodNutrients": [
        {"nutrient": {"id": 1008}, "amount": 89},
        {"nutrient": {"id": 1003}, "amount": 1.09},
        {"nutrient": {"id": 1005}, "amount": 22.8},
        {"nutrient": {"id": 1004}, "amount": 0.33},
        {"nutrient": {"id": 1079}, "amount": 2.6},   # fiber
        {"nutrient": {"id": 2000}, "amount": 12.2},  # sugar
        {"nutrient": {"id": 1087}, "amount": 5.0},
        {"nutrient": {"id": 1092}, "amount": 358.0},
    ],
}

USDA_OLIVE_OIL = {
    "fdcId": 171413,
    "description": "Oil, olive, salad or cooking",
    "dataType": "SR Legacy",
    "foodNutrients": [
        {"nutrient": {"id": 1008}, "amount": 884},
        {"nutrient": {"id": 1003}, "amount": 0.0},
        {"nutrient": {"id": 1005}, "amount": 0.0},
        {"nutrient": {"id": 1004}, "amount": 100.0},
        {"nutrient": {"id": 1258}, "amount": 13.8},  # saturated fat
    ],
}

USDA_EGG = {
    "fdcId": 173424,
    "description": "Egg, whole, raw, fresh",
    "dataType": "SR Legacy",
    "foodNutrients": [
        {"nutrient": {"id": 1008}, "amount": 143},
        {"nutrient": {"id": 1003}, "amount": 12.6},
        {"nutrient": {"id": 1005}, "amount": 0.72},
        {"nutrient": {"id": 1004}, "amount": 9.51},
        {"nutrient": {"id": 1253}, "amount": 372},   # cholesterol
    ],
}

USDA_SEARCH_RESPONSE = {
    "foods": [
        {
            "fdcId": 331960,
            "description": "Chicken breast, cooked, roasted",
            "dataType": "SR Legacy",
            "foodCategory": "Poultry Products",
        }
    ]
}

OFF_PRODUCT = {
    "code": "3017620422003",
    "product_name_en": "Nutella",
    "brands": "Ferrero",
    "nutriscore_grade": "e",
    "nutriments": {
        "energy-kcal_100g": 539,
        "proteins_100g": 6.3,
        "carbohydrates_100g": 57.5,
        "fat_100g": 30.9,
        "sugars_100g": 56.3,
        "saturated-fat_100g": 10.6,
        "fiber_100g": 3.4,
        "sodium_100g": 0.107,
    },
}


# ─────────────────────────────────────────────
# App fixtures
# ─────────────────────────────────────────────

@pytest.fixture
def parser_app():
    import main as parser_main
    return parser_main.app


@pytest.fixture
def conversion_app():
    import main as conv_main
    return conv_main.app


@pytest.fixture
async def async_parser_client(parser_app):
    async with httpx.AsyncClient(app=parser_app, base_url="http://test") as client:
        yield client


@pytest.fixture
async def async_conversion_client(conversion_app):
    async with httpx.AsyncClient(app=conversion_app, base_url="http://test") as client:
        yield client


# ─────────────────────────────────────────────
# Utility
# ─────────────────────────────────────────────

def make_usda_search_response(fdc_id: int, description: str) -> dict:
    return {"foods": [{"fdcId": fdc_id, "description": description, "dataType": "SR Legacy"}]}
