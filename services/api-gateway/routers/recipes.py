from fastapi import APIRouter, HTTPException, Request
import httpx
import os
import sys

sys.path.insert(0, "/app/libs/shared-models")
from models import RecipeRequest, RecipeResponse, RecipeIngredientResult, Macros

router = APIRouter()

PARSER_URL    = os.getenv("PARSER_SERVICE_URL",     "http://parser-service:8001")
NUTRITION_URL = os.getenv("NUTRITION_SERVICE_URL",  "http://nutrition-service:8002")
CONVERT_URL   = os.getenv("CONVERSION_SERVICE_URL", "http://conversion-service:8003")
TIMEOUT = httpx.Timeout(60.0)


def _scale_macros(macros: dict, factor: float) -> Macros:
    fields = ["calories_kcal", "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "saturated_fat_g"]
    return Macros(**{f: round(macros[f] * factor, 2) if macros.get(f) is not None else None for f in fields})


def _sum_macros(ingredient_list: list[RecipeIngredientResult]) -> Macros:
    fields = ["calories_kcal", "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "saturated_fat_g"]
    totals = {}
    for f in fields:
        values = [getattr(i.macros, f) for i in ingredient_list if getattr(i.macros, f) is not None]
        totals[f] = round(sum(values), 2) if values else None
    return Macros(**totals)


@router.post("/recipe", response_model=RecipeResponse)
async def analyze_recipe(req: RecipeRequest, request: Request):
    """Analyze a named recipe with multiple ingredients."""
    resolved_ingredients: list[RecipeIngredientResult] = []

    async with httpx.AsyncClient() as client:
        for ingredient in req.ingredients:

            # Parse
            parse_resp = await client.post(
                f"{PARSER_URL}/parse",
                json={"text": ingredient.input},
                timeout=TIMEOUT,
            )
            parse_resp.raise_for_status()
            parsed = parse_resp.json()["parsed"]

            # Convert to grams
            conv_resp = await client.post(
                f"{CONVERT_URL}/convert",
                json={
                    "amount": ingredient.portion.amount,
                    "unit": ingredient.portion.unit,
                    "food_name": parsed.get("base_food", ingredient.input),
                },
                timeout=TIMEOUT,
            )
            conv_resp.raise_for_status()
            grams = conv_resp.json()["grams"]

            # Resolve + scale
            nutr_resp = await client.post(
                f"{NUTRITION_URL}/resolve-and-scale",
                json={"parsed": parsed, "grams": grams},
                timeout=TIMEOUT,
            )
            nutr_resp.raise_for_status()
            result = nutr_resp.json()

            resolved_ingredients.append(
                RecipeIngredientResult(
                    input=ingredient.input,
                    canonical_name=result["canonical_name"],
                    matched_food_id=result["food_id"],
                    source=result["source"],
                    confidence=result["confidence"],
                    grams=grams,
                    macros=Macros(**result["macros"]),
                    micros=result["micros"],
                )
            )

    totals = _sum_macros(resolved_ingredients)

    # Per-serving = totals / servings
    serving_factor = 1.0 / max(req.servings, 1)
    per_serving = _scale_macros(totals.model_dump(), serving_factor)

    return RecipeResponse(
        recipe_name=req.recipe_name,
        servings=req.servings,
        ingredients=resolved_ingredients,
        totals=totals,
        per_serving=per_serving,
        request_id=getattr(request.state, "request_id", ""),
    )
