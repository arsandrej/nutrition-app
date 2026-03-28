from fastapi import APIRouter
import httpx
import os
import asyncio

router = APIRouter()

SERVICES = {
    "parser":     os.getenv("PARSER_SERVICE_URL",     "http://parser-service:8001"),
    "nutrition":  os.getenv("NUTRITION_SERVICE_URL",  "http://nutrition-service:8002"),
    "conversion": os.getenv("CONVERSION_SERVICE_URL", "http://conversion-service:8003"),
    "recipe":     os.getenv("RECIPE_SERVICE_URL",     "http://recipe-service:8004"),
}


async def _check(client: httpx.AsyncClient, name: str, base_url: str) -> dict:
    try:
        r = await client.get(f"{base_url}/health/ping", timeout=3.0)
        return {"service": name, "status": "ok" if r.status_code == 200 else "degraded"}
    except Exception as e:
        return {"service": name, "status": "down", "error": str(e)}


@router.get("/ping")
async def ping():
    return {"status": "ok"}


@router.get("/")
async def health_check():
    async with httpx.AsyncClient() as client:
        results = await asyncio.gather(*[_check(client, n, u) for n, u in SERVICES.items()])
    all_ok = all(r["status"] == "ok" for r in results)
    return {
        "status": "ok" if all_ok else "degraded",
        "gateway": "ok",
        "services": results,
    }
