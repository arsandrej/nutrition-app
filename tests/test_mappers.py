"""
Unit tests for the nutrient mapper libraries.
Validates that USDA and OFF API responses map correctly to NutritionRecord.
"""
import pytest
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'libs', 'shared-models'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'libs', 'nutrient-mapper'))

from usda_mapper import map_usda_food, map_usda_search_result
from off_mapper import map_off_product
from models import NutritionRecord


class TestUSDAMapper:
    def test_maps_basic_macros(self, usda_chicken_breast):
        record = map_usda_food(usda_chicken_breast)
        assert record.macros.calories_kcal == 165.0
        assert record.macros.protein_g == 31.0
        assert record.macros.carbs_g == 0.0
        assert record.macros.fat_g == 3.6

    def test_maps_micros(self, usda_chicken_breast):
        record = map_usda_food(usda_chicken_breast)
        assert record.micros.calcium_mg == 15.0
        assert record.micros.iron_mg == 1.04
        assert record.micros.potassium_mg == 256.0
        assert record.micros.sodium_mg == 74.0

    def test_source_is_usda(self, usda_chicken_breast):
        record = map_usda_food(usda_chicken_breast)
        assert record.source == "usda"

    def test_source_id_is_fdc_id(self, usda_chicken_breast):
        record = map_usda_food(usda_chicken_breast)
        assert record.source_id == "331960"

    def test_canonical_name_titlecased(self, usda_chicken_breast):
        record = map_usda_food(usda_chicken_breast)
        assert "Chicken" in record.canonical_name

    def test_serving_basis_per_100g(self, usda_chicken_breast):
        record = map_usda_food(usda_chicken_breast)
        assert record.serving_basis == "per_100g"

    def test_missing_nutrient_is_none(self, usda_chicken_breast):
        # chicken has no fiber entry in fixture
        record = map_usda_food(usda_chicken_breast)
        assert record.macros.fiber_g is None

    def test_maps_banana(self, usda_banana):
        record = map_usda_food(usda_banana)
        assert record.macros.calories_kcal == 89.0
        assert record.macros.fiber_g == 2.6
        assert record.macros.sugar_g == 12.2
        assert record.micros.potassium_mg == 358.0

    def test_maps_olive_oil(self, usda_olive_oil):
        record = map_usda_food(usda_olive_oil)
        assert record.macros.calories_kcal == 884.0
        assert record.macros.fat_g == 100.0
        assert record.macros.saturated_fat_g == 13.8
        assert record.macros.protein_g == 0.0

    def test_confidence_default(self, usda_chicken_breast):
        record = map_usda_food(usda_chicken_breast)
        assert record.confidence == 0.95

    def test_returns_nutrition_record_type(self, usda_chicken_breast):
        record = map_usda_food(usda_chicken_breast)
        assert isinstance(record, NutritionRecord)

    def test_food_id_is_uuid(self, usda_chicken_breast):
        import uuid
        record = map_usda_food(usda_chicken_breast)
        uuid.UUID(record.food_id)  # raises if invalid

    def test_search_result_mapping(self):
        item = {
            "fdcId": 12345,
            "description": "Salmon, Atlantic, raw",
            "foodCategory": "Finfish and Shellfish Products",
            "dataType": "SR Legacy",
            "brandOwner": "",
        }
        result = map_usda_search_result(item)
        assert result["fdc_id"] == 12345
        assert "Salmon" in result["description"]
        assert result["data_type"] == "SR Legacy"


class TestOFFMapper:
    def test_maps_basic_macros(self, off_nutella):
        record = map_off_product(off_nutella)
        assert record.macros.calories_kcal == 539.0
        assert record.macros.protein_g == 6.3
        assert record.macros.carbs_g == 57.5
        assert record.macros.fat_g == 30.9

    def test_maps_detail_macros(self, off_nutella):
        record = map_off_product(off_nutella)
        assert record.macros.sugar_g == 56.3
        assert record.macros.saturated_fat_g == 10.6
        assert record.macros.fiber_g == 3.4

    def test_sodium_unit_conversion(self, off_nutella):
        # OFF stores sodium in grams, should convert to mg
        record = map_off_product(off_nutella)
        expected_mg = 0.107 * 1000
        assert abs(record.micros.sodium_mg - expected_mg) < 0.5

    def test_source_is_openfoodfacts(self, off_nutella):
        record = map_off_product(off_nutella)
        assert record.source == "openfoodfacts"

    def test_source_id_is_barcode(self, off_nutella):
        record = map_off_product(off_nutella)
        assert record.source_id == "3017620422003"

    def test_brand_included_in_name(self, off_nutella):
        record = map_off_product(off_nutella)
        assert "Ferrero" in record.canonical_name or "Nutella" in record.canonical_name

    def test_lower_confidence_than_usda(self, off_nutella, usda_chicken_breast):
        off_record  = map_off_product(off_nutella)
        usda_record = map_usda_food(usda_chicken_breast)
        assert off_record.confidence < usda_record.confidence

    def test_confidence_below_1(self, off_nutella):
        record = map_off_product(off_nutella)
        assert 0 < record.confidence <= 1.0

    def test_empty_product_graceful(self):
        record = map_off_product({})
        assert record.source == "openfoodfacts"
        assert record.macros.calories_kcal is None


# ─────────────────────────────────────────────
# Fixtures (supplement conftest)
# ─────────────────────────────────────────────

@pytest.fixture
def usda_chicken_breast():
    from conftest import USDA_CHICKEN_BREAST
    return USDA_CHICKEN_BREAST

@pytest.fixture
def usda_banana():
    from conftest import USDA_BANANA
    return USDA_BANANA

@pytest.fixture
def usda_olive_oil():
    from conftest import USDA_OLIVE_OIL
    return USDA_OLIVE_OIL

@pytest.fixture
def off_nutella():
    from conftest import OFF_PRODUCT
    return OFF_PRODUCT
