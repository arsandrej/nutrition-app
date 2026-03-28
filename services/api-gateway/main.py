from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import httpx
import time
import uuid
import logging
import os

from routers import nutrition, recipes, health

logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s","level":"%(levelname)s","service":"api-gateway","msg":"%(message)s"}',
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="NutriAPI",
    description="Production nutrition analysis API — USDA + Open Food Facts",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("ALLOWED_ORIGINS", "*").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    request.state.request_id = request_id
    start = time.time()
    response = await call_next(request)
    duration_ms = round((time.time() - start) * 1000, 1)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Response-Time-Ms"] = str(duration_ms)
    logger.info(f"{request.method} {request.url.path} {response.status_code} {duration_ms}ms req={request_id}")
    return response


@app.exception_handler(httpx.ConnectError)
async def service_unavailable_handler(request: Request, exc: httpx.ConnectError):
    return JSONResponse(
        status_code=503,
        content={"error": "upstream_service_unavailable", "detail": str(exc)},
    )


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"error": "internal_error", "detail": "An unexpected error occurred"},
    )


app.include_router(health.router, prefix="/health", tags=["health"])
app.include_router(nutrition.router, prefix="/v1/nutrition", tags=["nutrition"])
app.include_router(recipes.router, prefix="/v1/nutrition", tags=["recipes"])
