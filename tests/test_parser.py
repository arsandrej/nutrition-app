"""
Unit tests for the food parser service.
Tests rule-based pipeline: quantity extraction, method/state/modifier detection.
"""
import pytest
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services', 'parser-service'))

from main import (
    parse_rule_based,
    _extract_quantity_and_unit,
    _normalize_text,
)


class TestQuantityExtraction:
    def test_grams_prefix(self):
        qty, unit, rem = _extract_quantity_and_unit("150g chicken breast")
        assert qty == 150.0
        assert unit == "g"
        assert "chicken breast" in rem

    def test_grams_with_space(self):
        qty, unit, rem = _extract_quantity_and_unit("200 g salmon")
        assert qty == 200.0
        assert unit == "g"

    def test_cups(self):
        qty, unit, rem = _extract_quantity_and_unit("2 cups cooked rice")
        assert qty == 2.0
        assert unit == "cup"

    def test_tablespoon_alias(self):
        qty, unit, rem = _extract_quantity_and_unit("1 tablespoon olive oil")
        assert unit == "tbsp"

    def test_word_number(self):
        qty, unit, rem = _extract_quantity_and_unit("two cups flour")
        assert qty == 2.0
        assert unit == "cup"

    def test_decimal(self):
        qty, unit, rem = _extract_quantity_and_unit("1.5 oz cheese")
        assert qty == 1.5
        assert unit == "oz"

    def test_no_quantity(self):
        qty, unit, rem = _extract_quantity_and_unit("chicken breast")
        assert qty is None
        assert unit is None
        assert rem == "chicken breast"

    def test_trailing_quantity(self):
        qty, unit, rem = _extract_quantity_and_unit("chicken breast 200g")
        assert qty == 200.0
        assert unit == "g"

    def test_piece(self):
        qty, unit, rem = _extract_quantity_and_unit("1 medium banana")
        assert qty == 1.0
        assert unit == "medium_piece"


class TestRuleBasedParser:
    def test_simple_food(self):
        r = parse_rule_based("chicken breast")
        assert "chicken" in r.base_food.lower()
        assert r.confidence > 0.5

    def test_grilled_chicken(self):
        r = parse_rule_based("grilled chicken breast")
        assert r.method == "grilled"
        assert "chicken" in r.base_food.lower()

    def test_cooked_state(self):
        r = parse_rule_based("cooked white rice")
        assert r.state == "cooked"

    def test_skinless_modifier(self):
        r = parse_rule_based("skinless chicken breast")
        assert "skinless" in r.modifiers

    def test_quantity_captured(self):
        r = parse_rule_based("150g grilled chicken")
        assert r.quantity == 150.0
        assert r.unit == "g"

    def test_complex_input(self):
        r = parse_rule_based("2 cups cooked brown rice")
        assert r.quantity == 2.0
        assert r.unit == "cup"
        assert r.state == "cooked"

    def test_with_of_connector(self):
        r = parse_rule_based("2 tablespoons of olive oil")
        assert r.quantity == 2.0
        assert r.unit == "tbsp"
        assert "olive" in r.base_food.lower() or "oil" in r.base_food.lower()

    def test_confidence_short_input(self):
        r = parse_rule_based("x")
        assert r.confidence < 0.6

    def test_raw_input_preserved(self):
        text = "baked salmon fillet"
        r = parse_rule_based(text)
        assert r.raw_input == text

    def test_multiple_modifiers(self):
        r = parse_rule_based("skinless boneless chicken breast")
        assert "skinless" in r.modifiers
        assert "boneless" in r.modifiers

    def test_scrambled_eggs(self):
        r = parse_rule_based("2 scrambled eggs")
        assert r.method == "scrambled"
        assert r.quantity == 2.0

    def test_fried_state(self):
        r = parse_rule_based("deep-fried chicken wings")
        assert r.method == "deep-fried"

    def test_fraction_unicode(self):
        norm = _normalize_text("½ cup oats")
        assert "0.5" in norm


class TestParserEndpoint:
    @pytest.mark.asyncio
    async def test_parse_endpoint_returns_200(self, async_parser_client):
        resp = await async_parser_client.post("/parse", json={"text": "grilled salmon"})
        assert resp.status_code == 200
        data = resp.json()
        assert "parsed" in data
        assert data["parsed"]["base_food"]

    @pytest.mark.asyncio
    async def test_health_ping(self, async_parser_client):
        resp = await async_parser_client.get("/health/ping")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    @pytest.mark.asyncio
    async def test_parse_complex_text(self, async_parser_client):
        resp = await async_parser_client.post(
            "/parse", json={"text": "1 cup cooked brown rice"}
        )
        assert resp.status_code == 200
        parsed = resp.json()["parsed"]
        assert parsed["quantity"] == 1.0
        assert parsed["unit"] == "cup"
        assert parsed["state"] == "cooked"
