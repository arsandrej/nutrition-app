"""
Conversion Service — Port 8003
Converts any portion unit (cups, oz, tbsp, pieces, etc.) to grams.
Pipeline: exact match → density table → USDA serving size → fallback estimate.
"""
from fastapi import FastAPI
from pydantic import BaseModel
from typing import Optional
import logging

logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s","level":"%(levelname)s","service":"conversion","msg":"%(message)s"}',
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Conversion Service", version="1.0.0")


# ─────────────────────────────────────────────
# Exact unit conversions (unit → grams, unit-agnostic)
# ─────────────────────────────────────────────

EXACT_UNIT_TO_GRAMS: dict[str, float] = {
    "g":    1.0,
    "kg":   1000.0,
    "oz":   28.3495,
    "lb":   453.592,
    "ml":   1.0,      # water density baseline; food-specific density applied below
    "l":    1000.0,
    "fl_oz": 29.5735,
}


# ─────────────────────────────────────────────
# Density table — grams per ml (for volumetric units)
# ─────────────────────────────────────────────
# Used when unit is cup / tbsp / tsp / ml / l
# Source: USDA, cooking standards, and food science references

DENSITY_G_PER_ML: dict[str, float] = {
    # Flours & starches
    "flour":             0.53,
    "all-purpose flour": 0.53,
    "whole wheat flour": 0.56,
    "bread flour":       0.55,
    "cornstarch":        0.61,
    "baking powder":     0.90,
    "baking soda":       1.10,
    "cocoa powder":      0.45,
    "protein powder":    0.50,

    # Sugars & sweeteners
    "sugar":             0.85,
    "white sugar":       0.85,
    "brown sugar":       0.93,
    "powdered sugar":    0.56,
    "icing sugar":       0.56,
    "honey":             1.42,
    "maple syrup":       1.32,
    "molasses":          1.40,

    # Fats & oils
    "oil":               0.92,
    "olive oil":         0.91,
    "coconut oil":       0.90,
    "vegetable oil":     0.92,
    "canola oil":        0.92,
    "butter":            0.91,
    "ghee":              0.90,
    "lard":              0.92,

    # Dairy & liquids
    "milk":              1.03,
    "whole milk":        1.03,
    "skim milk":         1.03,
    "cream":             1.01,
    "heavy cream":       1.01,
    "sour cream":        1.05,
    "yogurt":            1.05,
    "greek yogurt":      1.10,
    "water":             1.00,
    "broth":             1.00,
    "chicken broth":     1.00,
    "beef broth":        1.00,
    "juice":             1.04,
    "orange juice":      1.04,

    # Grains & legumes (dry)
    "rice":              0.85,
    "white rice":        0.85,
    "brown rice":        0.88,
    "oats":              0.43,
    "rolled oats":       0.43,
    "oatmeal":           0.43,
    "quinoa":            0.75,
    "lentils":           0.80,
    "chickpeas":         0.80,
    "black beans":       0.79,
    "kidney beans":      0.79,
    "pasta":             0.65,

    # Nuts & seeds
    "almonds":           0.60,
    "walnuts":           0.50,
    "cashews":           0.65,
    "peanuts":           0.65,
    "peanut butter":     1.08,
    "almond butter":     1.05,
    "sunflower seeds":   0.57,
    "chia seeds":        0.65,
    "flax seeds":        0.65,
    "sesame seeds":      0.60,

    # Vegetables (chopped / sliced)
    "spinach":           0.17,
    "lettuce":           0.10,
    "cabbage":           0.37,
    "broccoli":          0.37,
    "carrots":           0.45,
    "onion":             0.42,
    "tomato":            0.50,
    "potato":            0.60,
    "sweet potato":      0.60,
    "mushrooms":         0.25,
    "bell pepper":       0.30,
    "cucumber":          0.45,
    "zucchini":          0.45,
    "corn":              0.65,
    "peas":              0.75,
    "kale":              0.18,

    # Fruits
    "banana":            0.55,
    "apple":             0.55,
    "berries":           0.55,
    "strawberries":      0.55,
    "blueberries":       0.62,
    "raspberries":       0.50,
    "grapes":            0.65,
    "mango":             0.58,
    "pineapple":         0.56,
    "watermelon":        0.45,

    # Proteins (cooked, diced/shredded)
    "chicken breast":    0.58,
    "chicken":           0.58,
    "ground beef":       0.80,
    "beef":              0.75,
    "salmon":            0.72,
    "tuna":              0.65,
    "egg":               1.03,
    "tofu":              1.04,
    "shrimp":            0.70,

    # Condiments & sauces
    "ketchup":           1.18,
    "mustard":           1.05,
    "mayonnaise":        0.96,
    "soy sauce":         1.07,
    "hot sauce":         1.03,
    "salsa":             1.02,
    "tomato sauce":      1.03,
    "cream cheese":      1.02,

    # Cheese
    "cheese":            0.55,
    "cheddar":           0.55,
    "mozzarella":        0.55,
    "parmesan":          0.40,

    # Spices & herbs
    "salt":              1.22,
    "pepper":            0.45,
    "cinnamon":          0.50,
    "cumin":             0.47,
    "paprika":           0.46,
    "garlic powder":     0.46,
    "onion powder":      0.47,
    "dried herbs":       0.25,
}

# Volume of one cup/tbsp/tsp in ml
VOLUME_ML = {
    "cup":   240.0,
    "tbsp":  14.787,
    "tsp":   4.929,
    "ml":    1.0,
    "l":     1000.0,
    "fl_oz": 29.5735,
}

# ─────────────────────────────────────────────
# Piece / serving weight table (grams per piece)
# ─────────────────────────────────────────────

PIECE_WEIGHT_G: dict[str, dict[str, float]] = {
    # Format: food_keyword → {size: grams}
    "banana":          {"small": 90, "medium": 118, "large": 136, "piece": 118},
    "apple":           {"small": 149, "medium": 182, "large": 223, "piece": 182},
    "orange":          {"small": 96, "medium": 131, "large": 184, "piece": 131},
    "egg":             {"small": 38, "medium": 44, "large": 50, "piece": 50, "slice": 50},
    "chicken breast":  {"small": 120, "medium": 174, "large": 220, "piece": 174},
    "chicken thigh":   {"small": 80, "medium": 120, "large": 160, "piece": 120},
    "chicken drumstick": {"piece": 110, "medium": 110},
    "potato":          {"small": 130, "medium": 213, "large": 369, "piece": 213},
    "sweet potato":    {"small": 130, "medium": 200, "large": 300, "piece": 200},
    "bread":           {"slice": 30, "piece": 30},
    "toast":           {"slice": 30, "piece": 30},
    "tortilla":        {"small": 28, "medium": 45, "large": 72, "piece": 45},
    "pizza slice":     {"piece": 107, "slice": 107},
    "cookie":          {"small": 16, "medium": 25, "large": 40, "piece": 25},
    "muffin":          {"small": 60, "medium": 113, "large": 160, "piece": 113},
    "bagel":           {"small": 69, "medium": 98, "large": 131, "piece": 98},
    "carrot":          {"small": 50, "medium": 61, "large": 72, "piece": 61},
    "tomato":          {"small": 91, "medium": 123, "large": 182, "piece": 123},
    "onion":           {"small": 70, "medium": 110, "large": 150, "piece": 110},
    "garlic clove":    {"piece": 3, "clove": 3},
    "steak":           {"small": 140, "medium": 225, "large": 340, "piece": 225},
    "salmon fillet":   {"small": 100, "medium": 150, "large": 200, "piece": 150},
    "shrimp":          {"piece": 12, "large": 20, "small": 8},
    "strawberry":      {"piece": 12, "medium": 12, "large": 18},
    "grape":           {"piece": 5},
    "date":            {"piece": 24, "medium": 24},
    "walnut":          {"piece": 7, "half": 3.5},
    "almond":          {"piece": 1.2},
}

# Default piece weight fallback (grams) when food not in table
DEFAULT_PIECE_WEIGHT_G = 100.0


# ─────────────────────────────────────────────
# Conversion logic
# ─────────────────────────────────────────────

def _find_density(food_name: str) -> Optional[float]:
    """Fuzzy lookup: try exact match, then partial keyword match."""
    food_lower = food_name.lower().strip()
    if food_lower in DENSITY_G_PER_ML:
        return DENSITY_G_PER_ML[food_lower]
    for key, density in DENSITY_G_PER_ML.items():
        if key in food_lower or food_lower in key:
            return density
    return None


def _find_piece_weight(food_name: str, size: str) -> Optional[float]:
    """Look up piece weight for a food at a given size."""
    food_lower = food_name.lower().strip()
    size_lower = size.lower().strip()
    # Exact key match
    if food_lower in PIECE_WEIGHT_G:
        return PIECE_WEIGHT_G[food_lower].get(size_lower)
    # Partial match
    for key, sizes in PIECE_WEIGHT_G.items():
        if key in food_lower or food_lower in key:
            return sizes.get(size_lower) or sizes.get("medium") or sizes.get("piece")
    return None


def convert_to_grams(amount: float, unit: str, food_name: str) -> tuple[float, str]:
    """
    Returns (grams, method_description).
    method: "exact" | "density_table" | "piece_table" | "default_piece" | "estimate"
    """
    unit = unit.lower().strip()

    # ── Direct weight units (not food-dependent) ──
    if unit in ("g",):
        return round(amount * 1.0, 2), "exact"
    if unit in ("kg",):
        return round(amount * 1000.0, 2), "exact"
    if unit in ("oz",):
        return round(amount * 28.3495, 2), "exact"
    if unit in ("lb",):
        return round(amount * 453.592, 2), "exact"

    # ── Volumetric units — use density when available, else water ──
    if unit in VOLUME_ML:
        ml = amount * VOLUME_ML[unit]
        density = _find_density(food_name)
        if density:
            return round(ml * density, 2), "density_table"
        # Water density fallback (ml ≈ g for water-like liquids)
        return round(ml * 1.0, 2), "estimate"

    # ── Piece / size units ──
    size_map = {
        "piece": "piece", "pieces": "piece",
        "slice": "slice", "slices": "slice",
        "medium_piece": "medium", "medium": "medium",
        "large_piece": "large",  "large": "large",
        "small_piece": "small",  "small": "small",
        "clove": "clove",
    }
    if unit in size_map:
        size = size_map[unit]
        weight = _find_piece_weight(food_name, size)
        if weight:
            return round(amount * weight, 2), "piece_table"
        return round(amount * DEFAULT_PIECE_WEIGHT_G, 2), "default_piece"

    # ── Serving (ambiguous — treat as 100g per serving) ──
    if unit in ("serving", "servings"):
        return round(amount * 100.0, 2), "estimate"

    # ── Handful / pinch / dash ──
    ROUGH = {"handful": 30.0, "pinch": 0.5, "dash": 0.6}
    if unit in ROUGH:
        return round(amount * ROUGH[unit], 2), "estimate"

    # ── Last resort ──
    logger.warning(f"Unknown unit '{unit}' for '{food_name}' — treating as grams")
    return round(amount, 2), "estimate"


# ─────────────────────────────────────────────
# Request / response
# ─────────────────────────────────────────────

class ConvertRequest(BaseModel):
    amount: float
    unit: str
    food_name: str


class ConvertResponse(BaseModel):
    grams: float
    method: str
    original_amount: float
    original_unit: str


# ─────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────

@app.get("/health/ping")
async def ping():
    return {"status": "ok"}


@app.post("/convert", response_model=ConvertResponse)
async def convert(req: ConvertRequest):
    grams, method = convert_to_grams(req.amount, req.unit, req.food_name)
    logger.info(f"Convert: {req.amount} {req.unit} {req.food_name!r} → {grams}g [{method}]")
    return ConvertResponse(
        grams=grams,
        method=method,
        original_amount=req.amount,
        original_unit=req.unit,
    )


@app.get("/density/{food_name}")
async def get_density(food_name: str):
    """Lookup the density for a food (g/ml). Useful for debugging."""
    density = _find_density(food_name)
    return {"food": food_name, "density_g_per_ml": density, "found": density is not None}
