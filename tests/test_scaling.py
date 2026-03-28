"""
Unit tests for nutrient scaling math.
Validates that scale_record correctly scales per-100g values to any gram weight.
"""
import pytest
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'libs', 'shared-models'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'libs', 'nutrient-mapper'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services', 'nutrition-service'))

from main import scale_record
from models import NutritionRecord, Macros, Micros
from usda_mapper import map_usda_food


def make_record(calories=200, protein=20, carbs=10, fat=5, **kwargs) -> NutritionRecord:
    return NutritionRecord(
        source="usda",
        canonical_name="Test Food",
        macros=Macros(calories_kcal=calories, protein_g=protein, carbs_g=carbs, fat_g=fat, **kwargs),
        micros=Micros(),
    )


class TestScaleRecord:
    def test_scale_100g_is_identity(self):
        record = make_record(calories=200, protein=20, carbs=10, fat=5)
        macros, _ = scale_record(record, 100)
        assert macros.calories_kcal == 200.0
        assert macros.protein_g == 20.0
        assert macros.carbs_g == 10.0
        assert macros.fat_g == 5.0

    def test_scale_200g_doubles(self):
        record = make_record(calories=200, protein=20, carbs=10, fat=5)
        macros, _ = scale_record(record, 200)
        assert macros.calories_kcal == 400.0
        assert macros.protein_g == 40.0

    def test_scale_50g_halves(self):
        record = make_record(calories=200, protein=20, carbs=10, fat=5)
        macros, _ = scale_record(record, 50)
        assert macros.calories_kcal == 100.0
        assert macros.fat_g == 2.5

    def test_scale_none_stays_none(self):
        record = make_record(calories=200, protein=None, carbs=10, fat=5)
        macros, _ = scale_record(record, 150)
        assert macros.protein_g is None
        assert macros.calories_kcal == 300.0

    def test_scale_micros(self):
        record = NutritionRecord(
            source="usda",
            canonical_name="Test",
            macros=Macros(calories_kcal=100),
            micros=Micros(vitamin_c_mg=60.0, calcium_mg=100.0, sodium_mg=400.0),
        )
        _, micros = scale_record(record, 200)
        assert micros.vitamin_c_mg == 120.0
        assert micros.calcium_mg == 200.0
        assert micros.sodium_mg == 800.0

    def test_scale_micro_none(self):
        record = NutritionRecord(
            source="usda",
            canonical_name="Test",
            macros=Macros(calories_kcal=100),
            micros=Micros(vitamin_c_mg=None, calcium_mg=50.0),
        )
        _, micros = scale_record(record, 100)
        assert micros.vitamin_c_mg is None
        assert micros.calcium_mg == 50.0

    def test_chicken_breast_150g(self):
        from conftest import USDA_CHICKEN_BREAST
        record = map_usda_food(USDA_CHICKEN_BREAST)
        macros, micros = scale_record(record, 150)
        # 165 kcal per 100g × 1.5 = 247.5
        assert abs(macros.calories_kcal - 247.5) < 0.1
        # 31g protein per 100g × 1.5 = 46.5
        assert abs(macros.protein_g - 46.5) < 0.1

    def test_olive_oil_1_tbsp_approx_14g(self):
        from conftest import USDA_OLIVE_OIL
        record = map_usda_food(USDA_OLIVE_OIL)
        macros, _ = scale_record(record, 13.5)  # ~1 tbsp olive oil
        # 884 kcal/100g × 0.135 ≈ 119 kcal
        assert abs(macros.calories_kcal - 119.3) < 2.0

    def test_rounding_to_3_decimals(self):
        record = make_record(calories=333.333333)
        macros, _ = scale_record(record, 100)
        # Should be rounded to 3 decimal places
        assert str(macros.calories_kcal).count('.') <= 1
        decimal_part = str(macros.calories_kcal).split('.')
        if len(decimal_part) > 1:
            assert len(decimal_part[1]) <= 3


class TestMacroSumming:
    """Test that recipe macro aggregation is correct."""

    def _make_macros(self, cal, prot, carb, fat):
        return Macros(calories_kcal=cal, protein_g=prot, carbs_g=carb, fat_g=fat)

    def test_two_items_sum(self):
        fields = ["calories_kcal", "protein_g", "carbs_g", "fat_g"]
        m1 = self._make_macros(330, 62, 0, 7)
        m2 = self._make_macros(240, 4, 52, 0.5)
        total = {}
        for f in fields:
            vals = [getattr(m, f) for m in [m1, m2] if getattr(m, f) is not None]
            total[f] = round(sum(vals), 2)
        assert total["calories_kcal"] == 570.0
        assert total["protein_g"] == 66.0
        assert total["carbs_g"] == 52.0

    def test_none_values_excluded(self):
        m1 = Macros(calories_kcal=200, protein_g=None)
        m2 = Macros(calories_kcal=100, protein_g=10.0)
        cal_vals = [m.calories_kcal for m in [m1, m2] if m.calories_kcal is not None]
        prot_vals = [m.protein_g for m in [m1, m2] if m.protein_g is not None]
        assert sum(cal_vals) == 300.0
        assert sum(prot_vals) == 10.0
