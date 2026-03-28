"""
Nutrition Service — Port 8002
Resolves a ParsedFood to a canonical NutritionRecord via USDA or OFF,
then scales the nutrients to the requested gram weight.
All provider responses are cached in Redis.
"""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional
import httpx
import redis.asyncio as aioredis
import json
import os
import hashlib
import logging
import sys

sys.path.insert(0, "/app/libs/shared-models")
sys.path.insert(0, "/app/libs/nutrient-mapper")
from models import ParsedFood, NutritionRecord, Macros, Micros
from usda_mapper import map_usda_food, map_usda_search_result
from off_mapper import map_off_product

logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s","level":"%(levelname)s","service":"nutrition","msg":"%(message)s"}',
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Nutrition Service", version="1.0.0")

USDA_API_KEY = os.getenv("USDA_API_KEY", "DEMO_KEY")
USDA_BASE    = "https://api.nal.usda.gov/fdc/v1"
OFF_BASE     = "https://world.openfoodfacts.org"
REDIS_URL    = os.getenv("REDIS_URL", "redis://redis:6379/0")
CACHE_TTL    = int(os.getenv("CACHE_TTL_SECONDS", "86400"))  # 24 hours

_redis: Optional[aioredis.Redis] = None


async def get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = await aioredis.from_url(REDIS_URL, decode_responses=True)
    return _redis


# ─────────────────────────────────────────────
# Request / Response models (internal)
# ─────────────────────────────────────────────

class ResolveAndScaleRequest(BaseModel):
    parsed: ParsedFood
    grams: float


class ResolveAndScaleResponse(BaseModel):
    food_id: str
    canonical_name: str
    source: str
    confidence: float
    macros: dict
    micros: dict


# ─────────────────────────────────────────────
# Cache helpers
# ─────────────────────────────────────────────

def _cache_key(prefix: str, value: str) -> str:
    digest = hashlib.sha1(value.encode()).hexdigest()[:16]
    return f"nutriapi:{prefix}:{digest}"


async def _cache_get(key: str) -> Optional[dict]:
    try:
        r = await get_redis()
        raw = await r.get(key)
        if raw:
            return json.loads(raw)
    except Exception as e:
        logger.warning(f"Redis GET failed: {e}")
    return None


async def _cache_set(key: str, value: dict):
    try:
        r = await get_redis()
        await r.setex(key, CACHE_TTL, json.dumps(value))
    except Exception as e:
        logger.warning(f"Redis SET failed: {e}")


# ─────────────────────────────────────────────
# USDA adapter
# ─────────────────────────────────────────────

def _build_usda_query(parsed: ParsedFood) -> str:
    parts = []
    if parsed.method:
        parts.append(parsed.method)
    if parsed.state and parsed.state not in ("cooked",):
        parts.append(parsed.state)
    parts.append(parsed.base_food)
    parts.extend(parsed.modifiers[:2])
    return " ".join(parts)


async def _usda_search(client: httpx.AsyncClient, query: str) -> Optional[int]:
    """Search USDA and return the best fdcId."""
    cache_key = _cache_key("usda_search", query)
    cached = await _cache_get(cache_key)
    if cached:
        return cached.get("fdc_id")

    params = {
        "api_key": USDA_API_KEY,
        "query": query,
        "dataType": ["Foundation", "SR Legacy", "Survey (FNDDS)"],
        "pageSize": 5,
    }
    resp = await client.get(f"{USDA_BASE}/foods/search", params=params, timeout=15.0)
    if resp.status_code != 200:
        logger.warning(f"USDA search failed: {resp.status_code}")
        return None

    data = resp.json()
    foods = data.get("foods", [])
    if not foods:
        return None

    # Prefer Foundation > SR Legacy > Survey
    priority = {"Foundation": 0, "SR Legacy": 1, "Survey (FNDDS)": 2}
    foods.sort(key=lambda f: priority.get(f.get("dataType", ""), 3))
    fdc_id = foods[0]["fdcId"]

    await _cache_set(cache_key, {"fdc_id": fdc_id})
    return fdc_id


async def _usda_get_food(client: httpx.AsyncClient, fdc_id: int) -> Optional[NutritionRecord]:
    cache_key = _cache_key("usda_food", str(fdc_id))
    cached = await _cache_get(cache_key)
    if cached:
        return NutritionRecord(**cached)

    params = {"api_key": USDA_API_KEY}
    resp = await client.get(f"{USDA_BASE}/food/{fdc_id}", params=params, timeout=15.0)
    if resp.status_code != 200:
        return None

    record = map_usda_food(resp.json())
    await _cache_set(cache_key, record.model_dump())
    return record


async def resolve_from_usda(client: httpx.AsyncClient, parsed: ParsedFood) -> Optional[NutritionRecord]:
    query = _build_usda_query(parsed)
    fdc_id = await _usda_search(client, query)
    if fdc_id is None:
        return None
    return await _usda_get_food(client, fdc_id)


# ─────────────────────────────────────────────
# Open Food Facts adapter (fallback)
# ─────────────────────────────────────────────

async def resolve_from_off(client: httpx.AsyncClient, parsed: ParsedFood) -> Optional[NutritionRecord]:
    query = parsed.base_food
    if parsed.brand:
        query = f"{parsed.brand} {query}"

    cache_key = _cache_key("off_search", query)
    cached = await _cache_get(cache_key)
    if cached:
        return NutritionRecord(**cached)

    params = {
        "search_terms": query,
        "search_simple": 1,
        "action": "process",
        "json": 1,
        "page_size": 3,
        "fields": "product_name,product_name_en,brands,nutriments,code,nutriscore_grade,generic_name",
    }
    resp = await client.get(f"{OFF_BASE}/cgi/search.pl", params=params, timeout=15.0)
    if resp.status_code != 200:
        return None

    products = resp.json().get("products", [])
    if not products:
        return None

    record = map_off_product(products[0])
    await _cache_set(cache_key, record.model_dump())
    return record


# ─────────────────────────────────────────────
# Nutrient scaler
# ─────────────────────────────────────────────

def _scale_value(value: Optional[float], factor: float) -> Optional[float]:
    if value is None:
        return None
    return round(value * factor, 3)


def scale_record(record: NutritionRecord, grams: float) -> tuple[Macros, Micros]:
    factor = grams / 100.0
    macros = Macros(
        calories_kcal=_scale_value(record.macros.calories_kcal, factor),
        protein_g=_scale_value(record.macros.protein_g, factor),
        carbs_g=_scale_value(record.macros.carbs_g, factor),
        fat_g=_scale_value(record.macros.fat_g, factor),
        fiber_g=_scale_value(record.macros.fiber_g, factor),
        sugar_g=_scale_value(record.macros.sugar_g, factor),
        saturated_fat_g=_scale_value(record.macros.saturated_fat_g, factor),
    )
    micros_data = {}
    for field in record.micros.model_fields:
        micros_data[field] = _scale_value(getattr(record.micros, field), factor)
    micros = Micros(**micros_data)
    return macros, micros


# ─────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────

@app.get("/health/ping")
async def ping():
    return {"status": "ok"}


@app.post("/resolve-and-scale", response_model=ResolveAndScaleResponse)
async def resolve_and_scale(req: ResolveAndScaleRequest):
    parsed = req.parsed
    grams  = req.grams

    async with httpx.AsyncClient() as client:
        # Try USDA first (public domain, more reliable)
        record = await resolve_from_usda(client, parsed)

        # Fallback to Open Food Facts (branded / packaged products)
        if record is None:
            logger.info(f"USDA miss, trying OFF: {parsed.base_food!r}")
            record = await resolve_from_off(client, parsed)

        if record is None:
            raise HTTPException(
                status_code=404,
                detail=f"No nutrition data found for: {parsed.raw_input!r}",
            )

    macros, micros = scale_record(record, grams)

    return ResolveAndScaleResponse(
        food_id=record.food_id,
        canonical_name=record.canonical_name,
        source=record.source,
        confidence=record.confidence,
        macros=macros.model_dump(),
        micros=micros.model_dump(),
    )


@app.get("/food/search")
async def search_food(q: str, max_results: int = 10):
    """Direct USDA search endpoint — useful for autocomplete."""
    cache_key = _cache_key("direct_search", q)
    cached = await _cache_get(cache_key)
    if cached:
        return cached

    params = {
        "api_key": USDA_API_KEY,
        "query": q,
        "pageSize": max_results,
    }
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{USDA_BASE}/foods/search", params=params, timeout=15.0)

    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail="USDA search unavailable")

    data = resp.json()
    result = {"foods": [map_usda_search_result(f) for f in data.get("foods", [])]}
    await _cache_set(cache_key, result)
    return result
