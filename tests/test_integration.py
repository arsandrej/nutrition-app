"""
Integration tests for the full parse → convert → resolve → scale pipeline.
USDA and OFF HTTP calls are mocked to avoid external network dependency.
"""
import pytest
import sys, os
import json
from unittest.mock import AsyncMock, patch, MagicMock
import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'libs', 'shared-models'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'libs', 'nutrient-mapper'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services', 'nutrition-service'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services', 'parser-service'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services', 'conversion-service'))


# ─────────────────────────────────────────────
# Parser integration
# ─────────────────────────────────────────────

class TestParserPipeline:
    """End-to-end tests of the parser output quality."""

    @pytest.mark.parametrize("text,expected_base", [
        ("grilled chicken breast", "chicken breast"),
        ("2 cups cooked brown rice", "brown rice"),
        ("1 tablespoon olive oil", "olive oil"),
        ("medium banana", "banana"),
        ("scrambled eggs", "eggs"),
        ("baked salmon fillet", "salmon fillet"),
        ("raw spinach leaves", "spinach leaves"),
        ("1 oz cheddar cheese", "cheddar cheese"),
    ])
    def test_base_food_extraction(self, text, expected_base):
        from main import parse_rule_based
        result = parse_rule_based(text)
        # base_food should contain all key words from expected
        for word in expected_base.split():
            assert word in result.base_food.lower(), \
                f"Expected '{word}' in base_food '{result.base_food}' for input '{text}'"

    @pytest.mark.parametrize("text,expected_method", [
        ("grilled salmon", "grilled"),
        ("baked potato", "baked"),
        ("boiled egg", "boiled"),
        ("fried rice", "fried"),
        ("roasted chicken", "roasted"),
        ("steamed broccoli", "steamed"),
        ("scrambled eggs", "scrambled"),
    ])
    def test_method_detection(self, text, expected_method):
        from main import parse_rule_based
        result = parse_rule_based(text)
        assert result.method == expected_method

    @pytest.mark.parametrize("text,expected_qty,expected_unit", [
        ("200g chicken", 200.0, "g"),
        ("1.5 oz cheese", 1.5, "oz"),
        ("2 cups rice", 2.0, "cup"),
        ("3 tbsp honey", 3.0, "tbsp"),
        ("1 medium banana", 1.0, "medium_piece"),
        ("half cup oats", 0.5, "cup"),
    ])
    def test_quantity_unit_extraction(self, text, expected_qty, expected_unit):
        from main import parse_rule_based
        result = parse_rule_based(text)
        assert result.quantity == expected_qty
        assert result.unit == expected_unit


# ─────────────────────────────────────────────
# Conversion integration
# ─────────────────────────────────────────────

class TestConversionPipeline:
    """Realistic conversion scenarios end-to-end."""

    def test_chicken_rice_bowl_ingredients(self):
        from main import convert_to_grams
        chicken_g, _ = convert_to_grams(200, "g", "chicken breast")
        rice_g, _    = convert_to_grams(180, "g", "cooked rice")
        oil_g, _     = convert_to_grams(1, "tbsp", "olive oil")

        assert chicken_g == 200.0
        assert rice_g == 180.0
        assert 12 < oil_g < 15  # ~13.5g for 1 tbsp olive oil

    def test_breakfast_bowl(self):
        from main import convert_to_grams
        oats_g, _    = convert_to_grams(1, "cup", "oats")
        milk_g, _    = convert_to_grams(0.5, "cup", "milk")
        banana_g, _  = convert_to_grams(1, "medium_piece", "banana")
        honey_g, _   = convert_to_grams(1, "tbsp", "honey")

        # All should be reasonable gram weights
        assert 50 < oats_g < 120    # ~103g
        assert 100 < milk_g < 140   # ~123g
        assert banana_g == 118.0
        assert 15 < honey_g < 25    # ~21g

    def test_volume_conversion_consistency(self):
        """2 tbsp should equal ~1/8 cup for any food."""
        from main import convert_to_grams
        food = "olive oil"
        two_tbsp, _ = convert_to_grams(2, "tbsp", food)
        eighth_cup, _ = convert_to_grams(0.125, "cup", food)
        assert abs(two_tbsp - eighth_cup) < 2.0


# ─────────────────────────────────────────────
# Nutrition service integration (mocked HTTP)
# ─────────────────────────────────────────────

class TestNutritionServiceIntegration:
    """Tests for the resolve-and-scale endpoint with USDA/Redis mocked."""

    def _make_mock_response(self, data: dict, status: int = 200):
        mock = MagicMock(spec=httpx.Response)
        mock.status_code = status
        mock.json.return_value = data
        mock.raise_for_status = MagicMock()
        return mock

    @pytest.mark.asyncio
    async def test_resolve_chicken_breast(self):
        from conftest import USDA_CHICKEN_BREAST, USDA_SEARCH_RESPONSE
        import main as nutr_main

        search_mock = self._make_mock_response(USDA_SEARCH_RESPONSE)
        detail_mock = self._make_mock_response(USDA_CHICKEN_BREAST)

        with patch("main._cache_get", new_callable=AsyncMock, return_value=None), \
             patch("main._cache_set", new_callable=AsyncMock), \
             patch("httpx.AsyncClient.get", side_effect=[search_mock, detail_mock]):

            from models import ParsedFood
            parsed = ParsedFood(
                base_food="chicken breast",
                state="cooked",
                method="grilled",
                raw_input="grilled chicken breast",
            )
            record = await nutr_main.resolve_from_usda(
                httpx.AsyncClient(), parsed
            )

        assert record is not None
        assert record.macros.calories_kcal == 165.0
        assert record.macros.protein_g == 31.0
        assert record.source == "usda"

    @pytest.mark.asyncio
    async def test_scale_150g_chicken(self):
        from conftest import USDA_CHICKEN_BREAST
        from usda_mapper import map_usda_food
        import main as nutr_main

        record = map_usda_food(USDA_CHICKEN_BREAST)
        macros, micros = nutr_main.scale_record(record, 150)

        assert abs(macros.calories_kcal - 247.5) < 0.5   # 165 × 1.5
        assert abs(macros.protein_g   - 46.5)   < 0.5   # 31 × 1.5
        assert macros.carbs_g == 0.0

    @pytest.mark.asyncio
    async def test_off_fallback_used_when_usda_fails(self):
        from conftest import OFF_PRODUCT
        import main as nutr_main

        off_search_resp = self._make_mock_response({
            "products": [OFF_PRODUCT]
        })

        with patch("main._cache_get", new_callable=AsyncMock, return_value=None), \
             patch("main._cache_set", new_callable=AsyncMock), \
             patch("httpx.AsyncClient.get", return_value=off_search_resp):

            from models import ParsedFood
            parsed = ParsedFood(
                base_food="nutella",
                raw_input="nutella",
            )
            record = await nutr_main.resolve_from_off(
                httpx.AsyncClient(), parsed
            )

        assert record is not None
        assert record.source == "openfoodfacts"
        assert record.macros.calories_kcal == 539.0
        assert record.confidence < 0.9   # OFF is always lower confidence


# ─────────────────────────────────────────────
# Golden food fixtures
# ─────────────────────────────────────────────

class TestGoldenFoods:
    """
    Known-answer tests for specific common foods.
    These anchor the pipeline against regression.
    """

    @pytest.mark.parametrize("food_data,expected", [
        # (usda_fixture_key, {field: expected_value})
        ("USDA_CHICKEN_BREAST", {"calories_kcal": 165, "protein_g": 31.0}),
        ("USDA_WHITE_RICE",     {"calories_kcal": 130, "protein_g": 2.7, "carbs_g": 28.2}),
        ("USDA_BANANA",         {"calories_kcal": 89, "carbs_g": 22.8, "fiber_g": 2.6}),
        ("USDA_OLIVE_OIL",      {"calories_kcal": 884, "fat_g": 100.0}),
    ])
    def test_usda_fixture_values(self, food_data, expected):
        import conftest as cf
        from usda_mapper import map_usda_food
        data = getattr(cf, food_data)
        record = map_usda_food(data)
        for field, val in expected.items():
            actual = getattr(record.macros, field)
            assert actual == val, f"{food_data}: {field} expected {val}, got {actual}"

    def test_chicken_rice_bowl_total_calories(self):
        """Smoke test for a complete recipe calculation."""
        from conftest import USDA_CHICKEN_BREAST, USDA_WHITE_RICE, USDA_OLIVE_OIL
        from usda_mapper import map_usda_food
        from main import scale_record

        chicken = map_usda_food(USDA_CHICKEN_BREAST)
        rice    = map_usda_food(USDA_WHITE_RICE)
        oil     = map_usda_food(USDA_OLIVE_OIL)

        chicken_macros, _ = scale_record(chicken, 200)   # 200g chicken
        rice_macros, _    = scale_record(rice, 180)      # 180g rice
        oil_macros, _     = scale_record(oil, 13.5)      # ~1 tbsp oil

        total_cal = (
            chicken_macros.calories_kcal +
            rice_macros.calories_kcal +
            oil_macros.calories_kcal
        )
        # Expected: 330 + 234 + 119 ≈ 683 kcal
        assert 650 < total_cal < 720, f"Total calories out of range: {total_cal}"
