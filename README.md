# Nutri

A nutrition analysis API built as a microservice stack as a sample personal project.
Converts any food description — typed text, recipes, or ingredient lists — into
a full macro and micronutrient breakdown, sourced from USDA FoodData Central
with Open Food Facts as a fallback for branded products.Looking to integrate it into a bigger system in the future.

```
POST /v1/nutrition/analyze   →  single food or multi-food list
POST /v1/nutrition/recipe    →  full recipe with per-ingredient and totals
GET  /health                 →  gateway + all upstream services
```

---

## Quick start

```bash
git clone <repo>
cd nutrition-app

cp .env.example .env
# Open .env and set USDA_API_KEY (free at https://fdc.nal.usda.gov/api-key-signup.html)
# Everything else has working defaults for local dev

docker compose up --build
```

The gateway is now available at `http://localhost:8000`.
Interactive docs: `http://localhost:8000/docs`

---

## API reference

### Analyze a single food

```http
POST /v1/nutrition/analyze
Content-Type: application/json

{
  "input": "grilled chicken breast",
  "portion": { "amount": 150, "unit": "g" }
}
```

### Analyze multiple foods in one request

```http
POST /v1/nutrition/analyze
Content-Type: application/json

{
  "items": [
    { "input": "banana",        "portion": { "amount": 1,  "unit": "medium_piece" } },
    { "input": "peanut butter", "portion": { "amount": 2,  "unit": "tbsp" } },
    { "input": "whole milk",    "portion": { "amount": 0.5,"unit": "cup" } }
  ]
}
```

### Analyze a recipe

```http
POST /v1/nutrition/recipe
Content-Type: application/json

{
  "recipe_name": "chicken rice bowl",
  "servings": 2,
  "ingredients": [
    { "input": "cooked chicken breast", "portion": { "amount": 400, "unit": "g" } },
    { "input": "cooked white rice",     "portion": { "amount": 360, "unit": "g" } },
    { "input": "olive oil",             "portion": { "amount": 1,   "unit": "tbsp" } }
  ]
}
```

Response includes: per-ingredient breakdown, recipe totals, and per-serving macros.

### Supported units

| Category | Units |
|----------|-------|
| Weight   | `g`, `kg`, `oz`, `lb` |
| Volume   | `cup`, `tbsp`, `tsp`, `ml`, `l`, `fl_oz` |
| Pieces   | `piece`, `slice`, `medium_piece`, `large_piece`, `small_piece` |
| Rough    | `serving`, `handful`, `pinch`, `dash` |

Volume units are converted to grams using a food-specific density table
(127 entries). Piece units use a weight-per-size table (30 food types).

### Response schema

```json
{
  "items": [
    {
      "input": "grilled chicken breast",
      "canonical_name": "Chicken Breast, Cooked, Roasted",
      "matched_food_id": "uuid",
      "source": "usda",
      "confidence": 0.95,
      "grams": 150.0,
      "macros": {
        "calories_kcal": 247.5,
        "protein_g": 46.5,
        "carbs_g": 0.0,
        "fat_g": 5.4,
        "fiber_g": null,
        "sugar_g": null,
        "saturated_fat_g": null
      },
      "micros": {
        "vitamin_c_mg": null,
        "calcium_mg": 22.5,
        "iron_mg": 1.56,
        "potassium_mg": 384.0,
        "sodium_mg": 111.0,
        ...
      }
    }
  ],
  "totals": { "calories_kcal": 247.5, "protein_g": 46.5, ... },
  "request_id": "uuid"
}
```

---

## Services

| Service | Port | Role |
|---------|------|------|
| `api-gateway` | 8000 | Public entry point. Auth, routing, request validation |
| `parser-service` | 8001 | Converts text → structured food query. Rule-based + optional LLM |
| `nutrition-service` | 8002 | USDA + OFF adapters, Redis cache, nutrient scaler |
| `conversion-service` | 8003 | All unit → gram conversions |
| `recipe-service` | 8004 | Multi-ingredient aggregation, saved recipes, serving scaling |
| `postgres` | 5432 | Users, saved recipes, audit log, canonical food cache |
| `redis` | 6379 | Nutrition lookup cache (db 0), recipe index (db 1) |

All inter-service communication uses Docker internal DNS. Only port 8000 is
exposed publicly.

---

## Configuration

All configuration is via environment variables in `.env`.

| Variable | Default | Description |
|----------|---------|-------------|
| `USDA_API_KEY` | `DEMO_KEY` | Required. Get free key at fdc.nal.usda.gov |
| `LLM_API_URL` | — | Optional. OpenAI-compatible endpoint for ambiguous parsing |
| `LLM_API_KEY` | — | Optional. API key for LLM endpoint |
| `LLM_MODEL` | `gpt-4o-mini` | Model name for LLM fallback |
| `POSTGRES_PASSWORD` | `nutriapi_dev_password` | Change in production |
| `CACHE_TTL_SECONDS` | `86400` | Redis TTL for nutrition cache (24h) |
| `ALLOWED_ORIGINS` | `*` | CORS origins. Restrict in production |

### LLM fallback

The parser uses rule-based extraction by default (fast, no API cost).
If the rule-based result has confidence below 0.6, and an LLM endpoint is
configured, the parser calls the LLM to re-parse the input.

Supports any OpenAI-compatible endpoint:

```env
# OpenAI
LLM_API_URL=https://api.openai.com/v1
LLM_API_KEY=sk-...
LLM_MODEL=gpt-4o-mini

# Local Ollama (free, runs on your machine)
LLM_API_URL=http://host.docker.internal:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=llama3
```

---

## Running tests

No external dependencies needed. Tests run directly against the source files:

```bash
python3 run_tests.py
```

For the full pytest suite (requires FastAPI + httpx installed):

```bash
pip install -r tests/requirements.txt
pytest tests/ -v
```

Tests cover:
- Parser: quantity extraction, method/state/modifier detection, Unicode fractions
- Conversion: all unit families, density lookup, piece weights
- USDA mapper: all 29 nutrient field mappings, zero-value handling
- OFF mapper: macro/micro mapping, unit conversion (g→mg), confidence scoring
- Nutrient scaler: identity at 100g, linearity, None propagation
- Golden recipes: chicken rice bowl end-to-end calorie/protein/carb totals

---

## Data sources

**USDA FoodData Central** (primary)
- REST API: `https://api.nal.usda.gov/fdc/v1`
- Data types used: Foundation, SR Legacy, Survey (FNDDS)
- Default rate limit: 1,000 requests/hour per IP
- License: public domain — safe to redistribute in production
- Free API key: https://fdc.nal.usda.gov/api-key-signup.html

**Open Food Facts** (fallback for branded/packaged products)
- REST API: `https://world.openfoodfacts.org`
- Community-contributed data — may be incomplete or unreliable
- All OFF results are tagged with lower confidence (≤ 0.75)
- No API key required

Both providers are wrapped in their own adapter and their responses are
normalized to the same internal schema before any downstream service sees them.

---

## Project structure

```
nutrition-app/
├── docker-compose.yml          # Full stack definition
├── .env.example                # All config variables with docs
├── run_tests.py                # Zero-dependency test runner (95 tests)
├── pytest.ini
│
├── libs/
│   ├── shared-models/
│   │   └── models.py           # All Pydantic schemas shared across services
│   └── nutrient-mapper/
│       ├── usda_mapper.py      # USDA nutrientId → internal field mapping
│       └── off_mapper.py       # OFF nutriment key → internal field mapping
│
├── services/
│   ├── api-gateway/            # Port 8000 — public FastAPI gateway
│   │   ├── main.py
│   │   └── routers/
│   │       ├── nutrition.py    # /v1/nutrition/analyze
│   │       ├── recipes.py      # /v1/nutrition/recipe
│   │       └── health.py       # /health
│   ├── parser-service/         # Port 8001 — text → ParsedFood
│   │   └── main.py
│   ├── nutrition-service/      # Port 8002 — USDA/OFF + Redis cache + scaler
│   │   └── main.py
│   ├── conversion-service/     # Port 8003 — units → grams
│   │   └── main.py
│   └── recipe-service/         # Port 8004 — aggregation + saved recipes
│       └── main.py
│
├── infra/
│   ├── postgres/init.sql       # Schema: users, foods, recipes, audit_logs
│   └── redis/redis.conf        # 256MB LRU, AOF persistence, no dangerous cmds
│
└── tests/
    ├── conftest.py             # Shared fixtures + golden USDA/OFF payloads
    ├── test_parser.py
    ├── test_conversion.py
    ├── test_mappers.py
    ├── test_scaling.py
    └── test_integration.py
```

---

## Adding a new provider

1. Create `libs/nutrient-mapper/newprovider_mapper.py` with a `map_newprovider_food()` function that returns a `NutritionRecord`.
2. Add a `resolve_from_newprovider()` async function in `services/nutrition-service/main.py`.
3. Add it to the fallback chain in `resolve_and_scale()`.
4. Add golden fixture data and mapper tests.

---

## Production checklist

- [ ] Set a real `USDA_API_KEY` (DEMO_KEY is rate-limited to 30 req/hr)
- [ ] Set a strong `POSTGRES_PASSWORD`
- [ ] Restrict `ALLOWED_ORIGINS` to your domain
- [ ] Configure `CACHE_TTL_SECONDS` (default 24h is reasonable)
- [ ] Point `LLM_API_URL` + `LLM_API_KEY` at your preferred model if you want smart parsing
- [ ] Add a reverse proxy (nginx/Caddy) in front of port 8000 with TLS
- [ ] Set up log aggregation (all services emit structured JSON logs)
- [ ] Monitor Redis memory — eviction policy is `allkeys-lru` at 256MB
- [ ] The audit_log table grows unbounded — add a retention job or partition by month
