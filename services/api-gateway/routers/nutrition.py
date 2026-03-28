from fastapi import APIRouter, HTTPException, Request
import httpx
import os
import sys

sys.path.insert(0, "/app/libs/shared-models")
from models import AnalyzeRequest, AnalyzeResponse, NutrientResult, Macros

router = APIRouter()

PARSER_URL    = os.getenv("PARSER_SERVICE_URL",     "http://parser-service:8001")
NUTRITION_URL = os.getenv("NUTRITION_SERVICE_URL",  "http://nutrition-service:8002")
CONVERT_URL   = os.getenv("CONVERSION_SERVICE_URL", "http://conversion-service:8003")
TIMEOUT = httpx.Timeout(30.0)


async def _resolve_single_item(client: httpx.AsyncClient, food_input: str, amount: float, unit: str) -> NutrientResult:
    """Full pipeline: parse → convert → resolve + scale."""

    # 1. Parse the text input
    parse_resp = await client.post(f"{PARSER_URL}/parse", json={"text": food_input}, timeout=TIMEOUT)
    parse_resp.raise_for_status()
    parsed = parse_resp.json()["parsed"]

    # 2. Convert portion to grams
    conv_resp = await client.post(
        f"{CONVERT_URL}/convert",
        json={"amount": amount, "unit": unit, "food_name": parsed.get("base_food", food_input)},
        timeout=TIMEOUT,
    )
    conv_resp.raise_for_status()
    grams = conv_resp.json()["grams"]

    # 3. Resolve food and scale nutrients
    nutr_resp = await client.post(
        f"{NUTRITION_URL}/resolve-and-scale",
        json={"parsed": parsed, "grams": grams},
        timeout=TIMEOUT,
    )
    nutr_resp.raise_for_status()
    result = nutr_resp.json()

    return NutrientResult(
        input=food_input,
        canonical_name=result["canonical_name"],
        matched_food_id=result["food_id"],
        source=result["source"],
        confidence=result["confidence"],
        grams=grams,
        macros=Macros(**result["macros"]),
        micros=result["micros"],
    )


def _sum_macros(items: list[NutrientResult]) -> Macros:
    """Sum macros across all items, skip None values."""
    fields = ["calories_kcal", "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "saturated_fat_g"]
    totals = {}
    for f in fields:
        values = [getattr(item.macros, f) for item in items if getattr(item.macros, f) is not None]
        totals[f] = round(sum(values), 2) if values else None
    return Macros(**totals)


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(req: AnalyzeRequest, request: Request):
    """Analyze one or more foods and return scaled nutrition data."""
    try:
        food_items = req.to_items()
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    async with httpx.AsyncClient() as client:
        results = []
        for item in food_items:
            result = await _resolve_single_item(
                client, item.input, item.portion.amount, item.portion.unit
            )
            results.append(result)

    totals = _sum_macros(results)
    return AnalyzeResponse(
        items=results,
        totals=totals,
        request_id=getattr(request.state, "request_id", ""),
    )
