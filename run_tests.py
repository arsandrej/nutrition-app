#!/usr/bin/env python3
"""
Self-contained test runner for NutriAPI core logic.
No external dependencies required — pure Python 3.10+.

Tests:
  - Parser rule-based pipeline
  - Unit conversion math
  - USDA nutrient mapper
  - OFF nutrient mapper
  - Nutrient scaling math
  - Golden food regression fixtures
"""
import sys
import os
import traceback
from typing import Any, Callable

# ── path setup ────────────────────────────────────────────────────
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "libs", "shared-models"))
sys.path.insert(0, os.path.join(ROOT, "libs", "nutrient-mapper"))
sys.path.insert(0, os.path.join(ROOT, "services", "parser-service"))
sys.path.insert(0, os.path.join(ROOT, "services", "conversion-service"))
sys.path.insert(0, os.path.join(ROOT, "services", "nutrition-service"))

# Stub out FastAPI and httpx so service mains can be imported without them
class _FakeField:
    def __init__(self, *a, **k): pass
    def __call__(self, *a, **k): return None

class _FakeBase:
    model_fields = {}
    def __init_subclass__(cls, **kw): super().__init_subclass__(**kw)
    def __init__(self, **kw):
        for k, v in kw.items(): setattr(self, k, v)
    def model_dump(self): return self.__dict__.copy()
    @classmethod
    def model_validate(cls, data): return cls(**data)

class _FakeModule:
    def __init__(self, name): self.__name__ = name; self.__spec__ = None
    def __getattr__(self, n):
        if n in ("BaseModel", "BaseSettings"): return _FakeBase
        if n == "Field": return _FakeField
        return _FakeModule(f"{self.__name__}.{n}")
    def __call__(self, *a, **kw): return _FakeModule(self.__name__)

for mod in ("fastapi", "fastapi.routing", "fastapi.responses", "fastapi.middleware",
            "fastapi.middleware.cors", "pydantic", "pydantic.fields",
            "httpx", "redis", "redis.asyncio", "uvicorn", "starlette",
            "starlette.middleware", "starlette.middleware.cors"):
    if mod not in sys.modules:
        sys.modules[mod] = _FakeModule(mod)


# ─────────────────────────────────────────────
# Now import real modules
# ─────────────────────────────────────────────

# Real Pydantic-free models
class Macros:
    def __init__(self, **kw):
        fields = ["calories_kcal","protein_g","carbs_g","fat_g",
                  "fiber_g","sugar_g","saturated_fat_g"]
        for f in fields: setattr(self, f, kw.get(f))
    def model_dump(self): return {f: getattr(self,f) for f in
        ["calories_kcal","protein_g","carbs_g","fat_g","fiber_g","sugar_g","saturated_fat_g"]}

class Micros:
    FIELDS = ["vitamin_a_mcg","vitamin_b1_mg","vitamin_b2_mg","vitamin_b3_mg",
              "vitamin_b6_mg","vitamin_b12_mcg","vitamin_c_mg","vitamin_d_mcg",
              "vitamin_e_mg","vitamin_k_mcg","calcium_mg","iron_mg","magnesium_mg",
              "phosphorus_mg","potassium_mg","sodium_mg","zinc_mg","selenium_mcg",
              "folate_mcg","cholesterol_mg"]
    def __init__(self, **kw):
        for f in self.FIELDS: setattr(self, f, kw.get(f))
    def model_dump(self): return {f: getattr(self,f) for f in self.FIELDS}
    model_fields = {f: None for f in FIELDS}

class ParsedFood:
    def __init__(self, **kw):
        self.base_food  = kw.get("base_food", "")
        self.state      = kw.get("state")
        self.method     = kw.get("method")
        self.modifiers  = kw.get("modifiers", [])
        self.brand      = kw.get("brand")
        self.quantity   = kw.get("quantity")
        self.unit       = kw.get("unit")
        self.confidence = kw.get("confidence", 1.0)
        self.raw_input  = kw.get("raw_input", "")

class NutritionRecord:
    def __init__(self, **kw):
        import uuid
        self.food_id       = kw.get("food_id", str(uuid.uuid4()))
        self.source        = kw.get("source", "usda")
        self.source_id     = kw.get("source_id")
        self.canonical_name= kw.get("canonical_name", "")
        self.serving_basis = kw.get("serving_basis", "per_100g")
        self.macros        = kw.get("macros", Macros())
        self.micros        = kw.get("micros", Micros())
        self.confidence    = kw.get("confidence", 1.0)
    def model_dump(self):
        return dict(food_id=self.food_id, source=self.source,
                    source_id=self.source_id, canonical_name=self.canonical_name,
                    serving_basis=self.serving_basis,
                    macros=self.macros.model_dump(), micros=self.micros.model_dump(),
                    confidence=self.confidence)

class ParseRequest:
    def __init__(self, **kw): self.text = kw.get("text", "")

class ParseResponse:
    def __init__(self, **kw): self.parsed = kw.get("parsed")
    def model_dump(self): return {"parsed": self.parsed}

class ConvertRequest:
    def __init__(self, **kw):
        self.amount = kw.get("amount", 0)
        self.unit = kw.get("unit", "g")
        self.food_name = kw.get("food_name", "")

class ConvertResponse:
    def __init__(self, **kw):
        self.grams = kw.get("grams", 0)
        self.method = kw.get("method", "")
        self.original_amount = kw.get("original_amount", 0)
        self.original_unit = kw.get("original_unit", "")

class ResolveRequest:
    def __init__(self, **kw): self.parsed = kw.get("parsed"); self.grams = kw.get("grams", 100)

class ResolveResponse:
    def __init__(self, **kw): self.record = kw.get("record"); self.grams_per_100 = kw.get("grams_per_100", 100)

class ScaleRequest:
    def __init__(self, **kw): self.record = kw.get("record"); self.grams = kw.get("grams", 100)

class ScaleResponse:
    def __init__(self, **kw): self.macros = kw.get("macros"); self.micros = kw.get("micros"); self.grams = kw.get("grams")

# Patch models module
import types
models_mod = types.ModuleType("models")
models_mod.Macros = Macros
models_mod.Micros = Micros
models_mod.ParsedFood = ParsedFood
models_mod.NutritionRecord = NutritionRecord
models_mod.ParseRequest = ParseRequest
models_mod.ParseResponse = ParseResponse
models_mod.ConvertRequest = ConvertRequest
models_mod.ConvertResponse = ConvertResponse
models_mod.ResolveRequest = ResolveRequest
models_mod.ResolveResponse = ResolveResponse
models_mod.ScaleRequest = ScaleRequest
models_mod.ScaleResponse = ScaleResponse
sys.modules["models"] = models_mod


# ─────────────────────────────────────────────
# Import service code
# ─────────────────────────────────────────────

import importlib.util

def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod

parser   = load_module(os.path.join(ROOT, "services/parser-service/main.py"), "parser_main")
conv     = load_module(os.path.join(ROOT, "services/conversion-service/main.py"), "conv_main")

# Mappers
usda_mapper = load_module(os.path.join(ROOT, "libs/nutrient-mapper/usda_mapper.py"), "usda_mapper")
off_mapper  = load_module(os.path.join(ROOT, "libs/nutrient-mapper/off_mapper.py"), "off_mapper")

# Patch mapper imports to use our fake classes
usda_mapper.NutritionRecord = NutritionRecord
usda_mapper.Macros = Macros
usda_mapper.Micros = Micros
off_mapper.NutritionRecord = NutritionRecord
off_mapper.Macros = Macros
off_mapper.Micros = Micros


# ─────────────────────────────────────────────
# Lightweight test framework
# ─────────────────────────────────────────────

PASS = 0; FAIL = 0; ERRORS = []

def check(name: str, condition: bool, detail: str = ""):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        msg = f"  ✗ {name}" + (f" — {detail}" if detail else "")
        print(msg)
        ERRORS.append(msg)

def section(title: str):
    print(f"\n{'─'*60}")
    print(f"  {title}")
    print(f"{'─'*60}")

def run(name: str, fn: Callable):
    try:
        fn()
    except Exception as e:
        global FAIL
        FAIL += 1
        msg = f"  ✗ {name} — EXCEPTION: {e}"
        print(msg)
        ERRORS.append(msg)
        traceback.print_exc()


# ─────────────────────────────────────────────
# Golden fixtures
# ─────────────────────────────────────────────

USDA_CHICKEN = {
    "fdcId": 331960,
    "description": "Chicken breast, cooked, roasted",
    "foodNutrients": [
        {"nutrient": {"id": 1008}, "amount": 165},
        {"nutrient": {"id": 1003}, "amount": 31.0},
        {"nutrient": {"id": 1005}, "amount": 0.0},
        {"nutrient": {"id": 1004}, "amount": 3.6},
        {"nutrient": {"id": 1087}, "amount": 15.0},
        {"nutrient": {"id": 1089}, "amount": 1.04},
        {"nutrient": {"id": 1092}, "amount": 256.0},
        {"nutrient": {"id": 1093}, "amount": 74.0},
    ],
}

USDA_BANANA = {
    "fdcId": 173944,
    "description": "Bananas, raw",
    "foodNutrients": [
        {"nutrient": {"id": 1008}, "amount": 89},
        {"nutrient": {"id": 1003}, "amount": 1.09},
        {"nutrient": {"id": 1005}, "amount": 22.8},
        {"nutrient": {"id": 1004}, "amount": 0.33},
        {"nutrient": {"id": 1079}, "amount": 2.6},
        {"nutrient": {"id": 2000}, "amount": 12.2},
        {"nutrient": {"id": 1092}, "amount": 358.0},
    ],
}

USDA_OLIVE_OIL = {
    "fdcId": 171413,
    "description": "Oil, olive, salad or cooking",
    "foodNutrients": [
        {"nutrient": {"id": 1008}, "amount": 884},
        {"nutrient": {"id": 1003}, "amount": 0.0},
        {"nutrient": {"id": 1005}, "amount": 0.0},
        {"nutrient": {"id": 1004}, "amount": 100.0},
        {"nutrient": {"id": 1258}, "amount": 13.8},
    ],
}

USDA_WHITE_RICE = {
    "fdcId": 168878,
    "description": "Rice, white, long-grain, regular, cooked",
    "foodNutrients": [
        {"nutrient": {"id": 1008}, "amount": 130},
        {"nutrient": {"id": 1003}, "amount": 2.7},
        {"nutrient": {"id": 1005}, "amount": 28.2},
        {"nutrient": {"id": 1004}, "amount": 0.28},
        {"nutrient": {"id": 1087}, "amount": 10.0},
        {"nutrient": {"id": 1093}, "amount": 1.0},
    ],
}

OFF_NUTELLA = {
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
# Test suites
# ─────────────────────────────────────────────

def test_quantity_extraction():
    section("Quantity & unit extraction")
    cases = [
        ("150g chicken breast",     150.0, "g"),
        ("200 g salmon",            200.0, "g"),
        ("2 cups cooked rice",      2.0,   "cup"),
        ("1 tablespoon olive oil",  1.0,   "tbsp"),
        ("two cups flour",          2.0,   "cup"),
        ("1.5 oz cheese",           1.5,   "oz"),
        ("1 medium banana",         1.0,   "medium_piece"),
        ("chicken breast 200g",     200.0, "g"),
        ("half cup oats",           0.5,   "cup"),
    ]
    fn = parser._extract_quantity_and_unit
    for text, exp_qty, exp_unit in cases:
        qty, unit, _ = fn(parser._normalize_text(text))
        check(f"'{text}' → qty={exp_qty} unit={exp_unit}",
              qty == exp_qty and unit == exp_unit,
              f"got qty={qty} unit={unit}")


def test_parser_methods():
    section("Parser — cooking method detection")
    cases = [
        ("grilled salmon",        "grilled"),
        ("baked potato",          "baked"),
        ("boiled egg",            "boiled"),
        ("deep-fried chicken",    "deep-fried"),
        ("steamed broccoli",      "steamed"),
        ("scrambled eggs",        "scrambled"),
        ("roasted chicken",       "roasted"),
    ]
    for text, expected in cases:
        r = parser.parse_rule_based(text)
        check(f"'{text}' → method='{expected}'", r.method == expected,
              f"got '{r.method}'")


def test_parser_states():
    section("Parser — cooking state detection")
    cases = [
        ("cooked white rice", "cooked"),
        ("raw spinach",       "raw"),
        ("canned tuna",       "canned"),
        ("frozen broccoli",   "frozen"),
    ]
    for text, expected in cases:
        r = parser.parse_rule_based(text)
        check(f"'{text}' → state='{expected}'", r.state == expected,
              f"got '{r.state}'")


def test_parser_modifiers():
    section("Parser — modifier extraction")
    r = parser.parse_rule_based("skinless boneless chicken breast")
    check("skinless detected",  "skinless" in r.modifiers, str(r.modifiers))
    check("boneless detected",  "boneless" in r.modifiers, str(r.modifiers))

    r2 = parser.parse_rule_based("low-fat greek yogurt")
    check("low-fat detected",   "low-fat" in r2.modifiers, str(r2.modifiers))


def test_parser_confidence():
    section("Parser — confidence scoring")
    short = parser.parse_rule_based("x")
    long_ = parser.parse_rule_based("grilled chicken breast")
    check("short input low confidence",  short.confidence < 0.6, str(short.confidence))
    check("clear input high confidence", long_.confidence >= 0.8, str(long_.confidence))


def test_conversion_exact():
    section("Conversion — exact weight units")
    fn = conv.convert_to_grams
    g, m = fn(150, "g", "chicken");   check("150g → 150g",       g == 150.0 and m == "exact")
    g, m = fn(1,   "kg", "beef");     check("1kg → 1000g",       g == 1000.0 and m == "exact")
    g, m = fn(1,   "oz", "cheese");   check("1oz ≈ 28.35g",      abs(g - 28.35) < 0.1 and m == "exact")
    g, m = fn(1,   "lb", "steak");    check("1lb ≈ 453.6g",      abs(g - 453.6) < 0.5 and m == "exact")


def test_conversion_volumetric():
    section("Conversion — volumetric (density table)")
    fn = conv.convert_to_grams
    g, m = fn(1, "cup", "water");     check("1 cup water = 240g",     abs(g - 240.0) < 1.0)
    g, m = fn(1, "cup", "flour");     check("1 cup flour < 240g",     g < 200)
    g, m = fn(1, "cup", "honey");     check("1 cup honey > 240g",     g > 300)
    g, m = fn(1, "cup", "spinach");   check("1 cup spinach < 60g",    g < 60)
    g, m = fn(1, "tbsp", "olive oil");check("1 tbsp olive oil ≈ 13.5g", 12 < g < 15)
    g, m = fn(1, "tsp", "salt");      check("1 tsp salt ≈ 6g",        5 < g < 7)
    g, m = fn(1, "l", "milk");        check("1L milk ≈ 1030g",        abs(g - 1030) < 10)
    # Linearity
    g1, _ = fn(1, "cup", "rice")
    g2, _ = fn(2, "cup", "rice")
    check("2 cups = 2× 1 cup",  abs(g2 - 2*g1) < 0.01)


def test_conversion_pieces():
    section("Conversion — piece/size units")
    fn = conv.convert_to_grams
    g, m = fn(1, "medium_piece", "banana");  check("1 medium banana = 118g",  g == 118.0)
    g, m = fn(1, "large_piece",  "apple");   check("1 large apple = 223g",    g == 223.0)
    g, m = fn(2, "piece",        "egg");     check("2 eggs = 100g",           g == 100.0)
    g, m = fn(2, "slice",        "bread");   check("2 slices bread = 60g",    g == 60.0)
    g, m = fn(1, "piece",        "xyz_unk"); check("unknown → 100g default",  g == 100.0 and m == "default_piece")


def test_conversion_misc():
    section("Conversion — misc units")
    fn = conv.convert_to_grams
    g, _ = fn(1, "serving", "rice");   check("1 serving = 100g",   g == 100.0)
    g, _ = fn(1, "handful", "nuts");   check("1 handful = 30g",    g == 30.0)
    g, _ = fn(1, "pinch",   "salt");   check("1 pinch = 0.5g",     g == 0.5)
    g, m = fn(50, "UNKNOWN", "food");  check("unknown unit → passthrough", g == 50.0 and m == "estimate")


def test_usda_mapper():
    section("USDA nutrient mapper")
    record = usda_mapper.map_usda_food(USDA_CHICKEN)
    check("calories = 165",    record.macros.calories_kcal == 165.0)
    check("protein = 31",      record.macros.protein_g == 31.0)
    check("carbs = 0",         record.macros.carbs_g == 0.0, f"got {record.macros.carbs_g}")
    check("fat = 3.6",         record.macros.fat_g == 3.6)
    check("calcium = 15",      record.micros.calcium_mg == 15.0)
    check("iron = 1.04",       record.micros.iron_mg == 1.04)
    check("potassium = 256",   record.micros.potassium_mg == 256.0)
    check("sodium = 74",       record.micros.sodium_mg == 74.0)
    check("source = usda",     record.source == "usda")
    check("source_id = fdcId", record.source_id == "331960")
    check("confidence = 0.95", record.confidence == 0.95)
    check("fiber is None",     record.macros.fiber_g is None)

    banana = usda_mapper.map_usda_food(USDA_BANANA)
    check("banana calories = 89",  banana.macros.calories_kcal == 89.0)
    check("banana fiber = 2.6",    banana.macros.fiber_g == 2.6)
    check("banana sugar = 12.2",   banana.macros.sugar_g == 12.2)
    check("banana potassium = 358", banana.micros.potassium_mg == 358.0)

    oil = usda_mapper.map_usda_food(USDA_OLIVE_OIL)
    check("olive oil calories = 884", oil.macros.calories_kcal == 884.0)
    check("olive oil fat = 100",      oil.macros.fat_g == 100.0)
    check("olive oil sat fat = 13.8", oil.macros.saturated_fat_g == 13.8)


def test_off_mapper():
    section("Open Food Facts mapper")
    record = off_mapper.map_off_product(OFF_NUTELLA)
    check("calories = 539",        record.macros.calories_kcal == 539.0)
    check("protein = 6.3",         record.macros.protein_g == 6.3)
    check("carbs = 57.5",          record.macros.carbs_g == 57.5)
    check("fat = 30.9",            record.macros.fat_g == 30.9)
    check("sugar = 56.3",          record.macros.sugar_g == 56.3)
    check("sat fat = 10.6",        record.macros.saturated_fat_g == 10.6)
    check("fiber = 3.4",           record.macros.fiber_g == 3.4)
    check("sodium in mg",          abs(record.micros.sodium_mg - 107.0) < 0.5)
    check("source = openfoodfacts", record.source == "openfoodfacts")
    check("barcode as source_id",  record.source_id == "3017620422003")
    check("brand in name",         "Ferrero" in record.canonical_name or "Nutella" in record.canonical_name)
    check("confidence < 0.95",     record.confidence < 0.95)
    check("empty product graceful", off_mapper.map_off_product({}).macros.calories_kcal is None)


def _scale(record, grams):
    """Minimal scaler matching nutrition service logic."""
    factor = grams / 100.0
    def sv(v): return round(v * factor, 3) if v is not None else None
    macros = Macros(
        calories_kcal=sv(record.macros.calories_kcal),
        protein_g=sv(record.macros.protein_g),
        carbs_g=sv(record.macros.carbs_g),
        fat_g=sv(record.macros.fat_g),
        fiber_g=sv(record.macros.fiber_g),
        sugar_g=sv(record.macros.sugar_g),
        saturated_fat_g=sv(record.macros.saturated_fat_g),
    )
    return macros


def test_scaling():
    section("Nutrient scaling math")
    record = usda_mapper.map_usda_food(USDA_CHICKEN)

    m100 = _scale(record, 100)
    check("100g → identity calories", m100.calories_kcal == 165.0)
    check("100g → identity protein",  m100.protein_g == 31.0)

    m200 = _scale(record, 200)
    check("200g → double calories",   m200.calories_kcal == 330.0)
    check("200g → double protein",    m200.protein_g == 62.0)

    m50 = _scale(record, 50)
    check("50g → half calories",      m50.calories_kcal == 82.5)
    check("50g → half fat",           m50.fat_g == 1.8)

    # None stays None
    class NullRecord:
        class macros:
            calories_kcal = 200.0; protein_g = None; carbs_g = 10.0
            fat_g = 5.0; fiber_g = None; sugar_g = None; saturated_fat_g = None
        class micros: pass
    null_macros = _scale(NullRecord, 150)
    check("None protein stays None",   null_macros.protein_g is None)
    check("calories still scaled",     null_macros.calories_kcal == 300.0)


def test_golden_recipe():
    section("Golden recipe — chicken rice bowl")
    chicken = usda_mapper.map_usda_food(USDA_CHICKEN)
    rice    = usda_mapper.map_usda_food(USDA_WHITE_RICE)
    oil     = usda_mapper.map_usda_food(USDA_OLIVE_OIL)

    c = _scale(chicken, 200)   # 200g chicken
    r = _scale(rice,    180)   # 180g rice
    o = _scale(oil,     13.5)  # ~1 tbsp olive oil

    total_cal  = c.calories_kcal + r.calories_kcal + o.calories_kcal
    total_prot = (c.protein_g or 0) + (r.protein_g or 0) + (o.protein_g or 0)
    total_carb = (r.carbs_g or 0)

    check("chicken 200g ≈ 330 kcal", abs(c.calories_kcal - 330) < 2)
    check("rice 180g ≈ 234 kcal",    abs(r.calories_kcal - 234) < 2)
    check("oil 13.5g ≈ 119 kcal",    abs(o.calories_kcal - 119.4) < 2)
    check("bowl 650–720 kcal",        650 < total_cal < 720, f"got {total_cal}")
    check("bowl 60–70g protein",      60 < total_prot < 70,  f"got {total_prot}")
    check("bowl 45–55g carbs",        45 < total_carb < 55,  f"got {total_carb}")


def test_unicode_fractions():
    section("Parser — Unicode fraction normalisation")
    cases = [
        ("½ cup oats",  0.5, "cup"),
        ("¼ tsp salt",  0.25, "tsp"),
        ("¾ cup milk",  0.75, "cup"),
    ]
    for text, exp_qty, exp_unit in cases:
        norm = parser._normalize_text(text)
        qty, unit, _ = parser._extract_quantity_and_unit(norm)
        check(f"'{text}' → {exp_qty} {exp_unit}",
              qty == exp_qty and unit == exp_unit,
              f"got qty={qty} unit={unit}")


# ─────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────

if __name__ == "__main__":
    print("\n" + "═"*60)
    print("  NutriAPI Core Logic Test Suite")
    print("═"*60)

    test_quantity_extraction()
    test_parser_methods()
    test_parser_states()
    test_parser_modifiers()
    test_parser_confidence()
    test_conversion_exact()
    test_conversion_volumetric()
    test_conversion_pieces()
    test_conversion_misc()
    test_usda_mapper()
    test_off_mapper()
    test_scaling()
    test_golden_recipe()
    test_unicode_fractions()

    print("\n" + "═"*60)
    total = PASS + FAIL
    print(f"  Results: {PASS}/{total} passed", "✓" if FAIL == 0 else "✗")
    if ERRORS:
        print(f"\n  Failed tests:")
        for e in ERRORS:
            print(f"   {e}")
    print("═"*60 + "\n")
    sys.exit(0 if FAIL == 0 else 1)
