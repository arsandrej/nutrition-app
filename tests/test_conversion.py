"""
Unit tests for the conversion service.
Tests all unit families: weight, volume (with density), piece/size lookups.
"""
import pytest
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services', 'conversion-service'))

from main import convert_to_grams, _find_density, _find_piece_weight


class TestExactWeightUnits:
    def test_grams_passthrough(self):
        g, method = convert_to_grams(150, "g", "chicken")
        assert g == 150.0
        assert method == "exact"

    def test_kg_to_grams(self):
        g, method = convert_to_grams(1, "kg", "beef")
        assert g == 1000.0
        assert method == "exact"

    def test_oz_to_grams(self):
        g, method = convert_to_grams(1, "oz", "cheese")
        assert abs(g - 28.35) < 0.1
        assert method == "exact"

    def test_lb_to_grams(self):
        g, method = convert_to_grams(1, "lb", "steak")
        assert abs(g - 453.59) < 0.5
        assert method == "exact"

    def test_decimal_grams(self):
        g, method = convert_to_grams(0.5, "kg", "flour")
        assert g == 500.0


class TestVolumetricUnits:
    def test_cup_of_water(self):
        g, method = convert_to_grams(1, "cup", "water")
        assert abs(g - 240.0) < 1.0
        assert method == "density_table"

    def test_cup_flour_less_dense_than_water(self):
        flour_g, _ = convert_to_grams(1, "cup", "flour")
        water_g, _ = convert_to_grams(1, "cup", "water")
        assert flour_g < water_g

    def test_cup_honey_denser_than_water(self):
        honey_g, _ = convert_to_grams(1, "cup", "honey")
        water_g, _ = convert_to_grams(1, "cup", "water")
        assert honey_g > water_g

    def test_cup_spinach_very_light(self):
        g, method = convert_to_grams(1, "cup", "spinach")
        assert g < 60

    def test_tbsp_olive_oil(self):
        g, method = convert_to_grams(1, "tbsp", "olive oil")
        expected = 14.787 * 0.91
        assert abs(g - expected) < 0.5
        assert method == "density_table"

    def test_tsp_salt(self):
        g, method = convert_to_grams(1, "tsp", "salt")
        expected = 4.929 * 1.22
        assert abs(g - expected) < 0.5

    def test_ml_passthrough_water(self):
        g, method = convert_to_grams(100, "ml", "water")
        assert g == 100.0

    def test_liter_milk(self):
        g, method = convert_to_grams(1, "l", "milk")
        expected = 1000 * 1.03
        assert abs(g - expected) < 5.0

    def test_two_cups_rice(self):
        g, _ = convert_to_grams(2, "cup", "rice")
        one_cup, _ = convert_to_grams(1, "cup", "rice")
        assert abs(g - one_cup * 2) < 0.01


class TestPieceUnits:
    def test_medium_banana(self):
        g, method = convert_to_grams(1, "medium_piece", "banana")
        assert g == 118.0
        assert method == "piece_table"

    def test_large_apple(self):
        g, method = convert_to_grams(1, "large_piece", "apple")
        assert g == 223.0

    def test_egg_piece(self):
        g, method = convert_to_grams(2, "piece", "egg")
        assert g == 100.0   # 2 × 50g large egg

    def test_bread_slice(self):
        g, method = convert_to_grams(2, "slice", "bread")
        assert g == 60.0   # 2 × 30g

    def test_unknown_food_default(self):
        g, method = convert_to_grams(1, "piece", "mystery_food_xyz")
        assert g == 100.0
        assert method == "default_piece"

    def test_multiple_pieces(self):
        g1, _ = convert_to_grams(1, "medium_piece", "banana")
        g3, _ = convert_to_grams(3, "medium_piece", "banana")
        assert abs(g3 - g1 * 3) < 0.01


class TestSpecialUnits:
    def test_serving_100g(self):
        g, method = convert_to_grams(1, "serving", "rice")
        assert g == 100.0
        assert method == "estimate"

    def test_handful(self):
        g, method = convert_to_grams(1, "handful", "nuts")
        assert g == 30.0

    def test_pinch(self):
        g, method = convert_to_grams(1, "pinch", "salt")
        assert g == 0.5

    def test_unknown_unit_fallback(self):
        g, method = convert_to_grams(50, "UNKNOWN_UNIT", "chicken")
        assert g == 50.0
        assert method == "estimate"


class TestDensityLookup:
    def test_exact_match(self):
        d = _find_density("olive oil")
        assert d == 0.91

    def test_partial_match(self):
        d = _find_density("extra virgin olive oil")
        assert d is not None

    def test_no_match_returns_none(self):
        d = _find_density("xyzzyx_not_a_food")
        assert d is None


class TestConversionEndpoint:
    @pytest.mark.asyncio
    async def test_convert_grams(self, async_conversion_client):
        resp = await async_conversion_client.post(
            "/convert",
            json={"amount": 200, "unit": "g", "food_name": "chicken"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["grams"] == 200.0
        assert data["method"] == "exact"

    @pytest.mark.asyncio
    async def test_convert_cup_flour(self, async_conversion_client):
        resp = await async_conversion_client.post(
            "/convert",
            json={"amount": 1, "unit": "cup", "food_name": "flour"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["grams"] < 140   # flour is light
        assert data["method"] == "density_table"

    @pytest.mark.asyncio
    async def test_convert_medium_banana(self, async_conversion_client):
        resp = await async_conversion_client.post(
            "/convert",
            json={"amount": 1, "unit": "medium_piece", "food_name": "banana"},
        )
        assert resp.status_code == 200
        assert resp.json()["grams"] == 118.0

    @pytest.mark.asyncio
    async def test_health_ping(self, async_conversion_client):
        resp = await async_conversion_client.get("/health/ping")
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_density_endpoint(self, async_conversion_client):
        resp = await async_conversion_client.get("/density/olive oil")
        assert resp.status_code == 200
        data = resp.json()
        assert data["found"] is True
        assert data["density_g_per_ml"] == 0.91
