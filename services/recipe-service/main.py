"""
Recipe Service — Port 8004
Standalone recipe aggregation service.
Handles multi-ingredient recipes, serving scaling, and saved recipe CRUD.
Calls parser, conversion, and nutrition services internally.
"""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from typing import Optional
import httpx
import redis.asyncio as aioredis
import json
import os
import uuid
import logging
import sys

sys.path.insert(0, "/app/libs/shared-models")
from models import Macros, Micros

logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s","level":"%(levelname)s","service":"recipe","msg":"%(message)s"}',
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Recipe Service", version="1.0.0")

PARSER_URL    = os.getenv("PARSER_SERVICE_URL",     "http://parser-service:8001")
NUTRITION_URL = os.getenv("NUTRITION_SERVICE_URL",  "http://nutrition-service:8002")
CONVERT_URL   = os.getenv("CONVERSION_SERVICE_URL", "http://conversion-service:8003")
REDIS_URL     = os.getenv("REDIS_URL", "redis://redis:6379/1")
TIMEOUT       = httpx.Timeout(30.0)

_redis: Optional[aioredis.Redis] = None


async def get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = await aioredis.from_url(REDIS_URL, decode_responses=True)
    return _redis


# ─────────────────────────────────────────────
# Models
# ─────────────────────────────────────────────

class PortionIn(BaseModel):
    amount: float
    unit: str = "g"


class IngredientIn(BaseModel):
    input: str
    portion: PortionIn
    notes: Optional[str] = None


class RecipeCreateRequest(BaseModel):
    recipe_name: str
    description: Optional[str] = None
    servings: int = Field(default=1, ge=1)
    ingredients: list[IngredientIn]
    tags: list[str] = []


class IngredientResult(BaseModel):
    input: str
    canonical_name: str
    grams: float
    source: str
    confidence: float
    macros: dict
    micros: dict
    conversion_method: str


class RecipeResult(BaseModel):
    recipe_id: str
    recipe_name: str
    description: Optional[str]
    servings: int
    tags: list[str]
    ingredients: list[IngredientResult]
    totals: dict
    per_serving: dict
    total_weight_g: float


class SavedRecipeResponse(BaseModel):
    recipe_id: str
    recipe_name: str
    description: Optional[str]
    servings: int
    tags: list[str]
    total_calories: Optional[float]
    total_protein_g: Optional[float]
    ingredient_count: int


# ─────────────────────────────────────────────
# Core pipeline helpers
# ─────────────────────────────────────────────

async def _process_ingredient(
    client: httpx.AsyncClient, ingredient: IngredientIn
) -> IngredientResult:
    """Run one ingredient through parse → convert → resolve+scale."""

    # 1. Parse
    parse_r = await client.post(
        f"{PARSER_URL}/parse",
        json={"text": ingredient.input},
        timeout=TIMEOUT,
    )
    parse_r.raise_for_status()
    parsed = parse_r.json()["parsed"]

    # 2. Convert to grams
    conv_r = await client.post(
        f"{CONVERT_URL}/convert",
        json={
            "amount": ingredient.portion.amount,
            "unit": ingredient.portion.unit,
            "food_name": parsed.get("base_food", ingredient.input),
        },
        timeout=TIMEOUT,
    )
    conv_r.raise_for_status()
    conv = conv_r.json()
    grams = conv["grams"]
    conversion_method = conv["method"]

    # 3. Resolve + scale
    nutr_r = await client.post(
        f"{NUTRITION_URL}/resolve-and-scale",
        json={"parsed": parsed, "grams": grams},
        timeout=TIMEOUT,
    )
    nutr_r.raise_for_status()
    nutr = nutr_r.json()

    return IngredientResult(
        input=ingredient.input,
        canonical_name=nutr["canonical_name"],
        grams=grams,
        source=nutr["source"],
        confidence=nutr["confidence"],
        macros=nutr["macros"],
        micros=nutr["micros"],
        conversion_method=conversion_method,
    )


def _sum_macros(ingredients: list[IngredientResult]) -> dict:
    fields = [
        "calories_kcal", "protein_g", "carbs_g", "fat_g",
        "fiber_g", "sugar_g", "saturated_fat_g",
    ]
    totals: dict = {}
    for f in fields:
        vals = [
            ing.macros.get(f)
            for ing in ingredients
            if ing.macros.get(f) is not None
        ]
        totals[f] = round(sum(vals), 2) if vals else None
    return totals


def _scale_macros(macros: dict, factor: float) -> dict:
    return {
        k: round(v * factor, 2) if v is not None else None
        for k, v in macros.items()
    }


# ─────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────

@app.get("/health/ping")
async def ping():
    return {"status": "ok"}


@app.post("/recipe/analyze", response_model=RecipeResult)
async def analyze_recipe(req: RecipeCreateRequest):
    """Analyze a recipe and return full nutrition breakdown."""
    async with httpx.AsyncClient() as client:
        results: list[IngredientResult] = []
        for ingredient in req.ingredients:
            try:
                result = await _process_ingredient(client, ingredient)
                results.append(result)
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 404:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Could not resolve ingredient: {ingredient.input!r}",
                    )
                raise

    totals = _sum_macros(results)
    per_serving = _scale_macros(totals, 1.0 / max(req.servings, 1))
    total_weight = round(sum(r.grams for r in results), 2)

    return RecipeResult(
        recipe_id=str(uuid.uuid4()),
        recipe_name=req.recipe_name,
        description=req.description,
        servings=req.servings,
        tags=req.tags,
        ingredients=results,
        totals=totals,
        per_serving=per_serving,
        total_weight_g=total_weight,
    )


@app.post("/recipe/save", response_model=SavedRecipeResponse)
async def save_recipe(req: RecipeCreateRequest):
    """Analyze a recipe, then persist it to Redis."""
    # First analyze to get nutrition
    analyze_req = req
    result = await analyze_recipe(analyze_req)

    r = await get_redis()
    recipe_id = result.recipe_id
    payload = result.model_dump()

    # Store the full recipe under recipe:{id}
    await r.setex(f"recipe:{recipe_id}", 60 * 60 * 24 * 90, json.dumps(payload))

    # Store a summary index entry
    summary = {
        "recipe_id": recipe_id,
        "recipe_name": req.recipe_name,
        "servings": req.servings,
        "tags": req.tags,
        "total_calories": result.totals.get("calories_kcal"),
        "total_protein_g": result.totals.get("protein_g"),
        "ingredient_count": len(result.ingredients),
    }
    await r.lpush("recipe:index", json.dumps(summary))

    logger.info(f"Saved recipe: {recipe_id} — {req.recipe_name!r}")
    return SavedRecipeResponse(**{**summary, "description": req.description})


@app.get("/recipe/{recipe_id}", response_model=RecipeResult)
async def get_recipe(recipe_id: str):
    """Retrieve a previously saved recipe by ID."""
    r = await get_redis()
    raw = await r.get(f"recipe:{recipe_id}")
    if not raw:
        raise HTTPException(status_code=404, detail=f"Recipe {recipe_id!r} not found")
    return RecipeResult(**json.loads(raw))


@app.get("/recipes", response_model=list[SavedRecipeResponse])
async def list_recipes(limit: int = 20):
    """List recently saved recipes."""
    r = await get_redis()
    items = await r.lrange("recipe:index", 0, limit - 1)
    return [SavedRecipeResponse(**json.loads(item)) for item in items]


@app.delete("/recipe/{recipe_id}")
async def delete_recipe(recipe_id: str):
    r = await get_redis()
    deleted = await r.delete(f"recipe:{recipe_id}")
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Recipe {recipe_id!r} not found")
    return {"deleted": recipe_id}


@app.post("/recipe/{recipe_id}/scale", response_model=RecipeResult)
async def scale_recipe(recipe_id: str, target_servings: int):
    """Re-scale a saved recipe to a different serving count."""
    r = await get_redis()
    raw = await r.get(f"recipe:{recipe_id}")
    if not raw:
        raise HTTPException(status_code=404, detail=f"Recipe {recipe_id!r} not found")

    recipe = RecipeResult(**json.loads(raw))
    original_servings = recipe.servings
    if original_servings == target_servings:
        return recipe

    scale_factor = target_servings / original_servings

    # Scale ingredient grams and macros
    scaled_ingredients = []
    for ing in recipe.ingredients:
        scaled_macros = _scale_macros(ing.macros, scale_factor)
        scaled_micros = _scale_macros(ing.micros, scale_factor)
        scaled_ingredients.append(IngredientResult(
            input=ing.input,
            canonical_name=ing.canonical_name,
            grams=round(ing.grams * scale_factor, 2),
            source=ing.source,
            confidence=ing.confidence,
            macros=scaled_macros,
            micros=scaled_micros,
            conversion_method=ing.conversion_method,
        ))

    scaled_totals = _scale_macros(recipe.totals, scale_factor)
    scaled_per_serving = _scale_macros(scaled_totals, 1.0 / target_servings)

    return RecipeResult(
        recipe_id=recipe.recipe_id,
        recipe_name=recipe.recipe_name,
        description=recipe.description,
        servings=target_servings,
        tags=recipe.tags,
        ingredients=scaled_ingredients,
        totals=scaled_totals,
        per_serving=scaled_per_serving,
        total_weight_g=round(recipe.total_weight_g * scale_factor, 2),
    )
