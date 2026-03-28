from __future__ import annotations
from typing import Optional, List, Literal
from pydantic import BaseModel, Field
import uuid


# ─────────────────────────────────────────────
# Internal Nutrition Schema
# ─────────────────────────────────────────────

class Macros(BaseModel):
    calories_kcal: Optional[float] = None
    protein_g: Optional[float] = None
    carbs_g: Optional[float] = None
    fat_g: Optional[float] = None
    fiber_g: Optional[float] = None
    sugar_g: Optional[float] = None
    saturated_fat_g: Optional[float] = None


class Micros(BaseModel):
    vitamin_a_mcg: Optional[float] = None
    vitamin_b1_mg: Optional[float] = None
    vitamin_b2_mg: Optional[float] = None
    vitamin_b3_mg: Optional[float] = None
    vitamin_b6_mg: Optional[float] = None
    vitamin_b12_mcg: Optional[float] = None
    vitamin_c_mg: Optional[float] = None
    vitamin_d_mcg: Optional[float] = None
    vitamin_e_mg: Optional[float] = None
    vitamin_k_mcg: Optional[float] = None
    calcium_mg: Optional[float] = None
    iron_mg: Optional[float] = None
    magnesium_mg: Optional[float] = None
    phosphorus_mg: Optional[float] = None
    potassium_mg: Optional[float] = None
    sodium_mg: Optional[float] = None
    zinc_mg: Optional[float] = None
    selenium_mcg: Optional[float] = None
    folate_mcg: Optional[float] = None
    cholesterol_mg: Optional[float] = None


class NutritionRecord(BaseModel):
    food_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    source: Literal["usda", "openfoodfacts", "custom"]
    source_id: Optional[str] = None
    canonical_name: str
    serving_basis: str = "per_100g"
    macros: Macros = Field(default_factory=Macros)
    micros: Micros = Field(default_factory=Micros)
    confidence: float = 1.0


# ─────────────────────────────────────────────
# Parsed Food Query
# ─────────────────────────────────────────────

class ParsedFood(BaseModel):
    base_food: str
    state: Optional[str] = None          # cooked, raw, dried
    method: Optional[str] = None         # grilled, boiled, fried
    modifiers: List[str] = []            # skinless, low-fat, whole-grain
    brand: Optional[str] = None
    quantity: Optional[float] = None
    unit: Optional[str] = None
    confidence: float = 1.0
    raw_input: str = ""


# ─────────────────────────────────────────────
# API Request / Response Models
# ─────────────────────────────────────────────

class Portion(BaseModel):
    amount: float = Field(..., gt=0)
    unit: str = "g"   # g, kg, oz, lb, cup, tbsp, tsp, ml, l, medium_piece, large_piece, small_piece


class FoodItem(BaseModel):
    input: str
    portion: Portion


class AnalyzeRequest(BaseModel):
    input: Optional[str] = None
    portion: Optional[Portion] = None
    items: Optional[List[FoodItem]] = None
    grams: Optional[float] = None  

    def is_multi(self) -> bool:
        return self.items is not None

    def to_items(self) -> List[FoodItem]:
        if self.items:
            return self.items
        if self.input and (self.portion or self.grams):
            portion = self.portion or Portion(amount=self.grams, unit="g")
            return [FoodItem(input=self.input, portion=portion)]
        raise ValueError("Must provide either (input + portion) or items")


class RecipeIngredientRequest(BaseModel):
    input: str
    portion: Portion


class RecipeRequest(BaseModel):
    recipe_name: str
    ingredients: List[RecipeIngredientRequest]
    servings: int = 1


class NutrientResult(BaseModel):
    input: str
    canonical_name: str
    matched_food_id: str
    source: str
    confidence: float
    grams: float
    macros: Macros
    micros: Micros


class AnalyzeResponse(BaseModel):
    items: List[NutrientResult]
    totals: Macros
    request_id: str = Field(default_factory=lambda: str(uuid.uuid4()))


class RecipeIngredientResult(NutrientResult):
    pass


class RecipeResponse(BaseModel):
    recipe_name: str
    servings: int
    ingredients: List[RecipeIngredientResult]
    totals: Macros
    per_serving: Macros
    request_id: str = Field(default_factory=lambda: str(uuid.uuid4()))


# ─────────────────────────────────────────────
# Internal Service Contracts
# ─────────────────────────────────────────────

class ParseRequest(BaseModel):
    text: str


class ParseResponse(BaseModel):
    parsed: ParsedFood


class ConvertRequest(BaseModel):
    amount: float
    unit: str
    food_name: str


class ConvertResponse(BaseModel):
    grams: float
    method: str   # "exact", "density_table", "usda_serving", "estimate"


class ResolveRequest(BaseModel):
    parsed: ParsedFood


class ResolveResponse(BaseModel):
    record: NutritionRecord
    grams_per_100: float = 100.0


class ScaleRequest(BaseModel):
    record: NutritionRecord
    grams: float


class ScaleResponse(BaseModel):
    macros: Macros
    micros: Micros
    grams: float
