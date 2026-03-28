"""
Parser Service — Port 8001
Converts free-text food descriptions into structured ParsedFood objects.
Uses a fast rule-based pipeline first; falls back to the LLM for ambiguous inputs.
"""
from fastapi import FastAPI
from pydantic import BaseModel
import re
import os
import httpx
import json
import logging
import sys

sys.path.insert(0, "/app/libs/shared-models")
from models import ParsedFood, ParseRequest, ParseResponse

logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s","level":"%(levelname)s","service":"parser","msg":"%(message)s"}',
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Parser Service", version="1.0.0")

OPENAI_COMPATIBLE_URL = os.getenv("LLM_API_URL", "")
LLM_API_KEY           = os.getenv("LLM_API_KEY", "")
LLM_MODEL             = os.getenv("LLM_MODEL", "gpt-4o-mini")
USE_LLM               = bool(OPENAI_COMPATIBLE_URL and LLM_API_KEY)

# ─────────────────────────────────────────────
# Vocabulary tables
# ─────────────────────────────────────────────

COOKING_METHODS = {
    "grilled", "baked", "boiled", "fried", "deep-fried", "steamed", "roasted",
    "poached", "sauteed", "sautéed", "broiled", "smoked",
    "microwaved", "stir-fried", "stir fried", "scrambled", "toasted",
    "braised", "slow-cooked", "air-fried",
}

COOKING_STATES = {
    "cooked", "uncooked", "raw", "fresh", "dried", "dehydrated", "frozen",
    "canned", "pickled", "fermented", "marinated",
}

MODIFIERS = {
    "skinless", "boneless", "lean", "extra-lean", "low-fat", "nonfat",
    "whole-grain", "whole grain", "enriched", "fortified", "organic",
    "unsalted", "salted", "sweetened", "unsweetened", "light", "reduced-fat",
    "full-fat", "grass-fed", "free-range", "wild-caught", "farm-raised",
    "with skin", "without skin", "dark meat", "white meat",
}

UNITS = {
    "g", "gram", "grams",
    "kg", "kilogram", "kilograms",
    "oz", "ounce", "ounces",
    "lb", "pound", "pounds",
    "cup", "cups",
    "tbsp", "tablespoon", "tablespoons",
    "tsp", "teaspoon", "teaspoons",
    "ml", "milliliter", "milliliters", "millilitre", "millilitres",
    "l", "liter", "liters", "litre", "litres",
    "fl oz", "fluid ounce", "fluid ounces",
    "slice", "slices",
    "piece", "pieces",
    "medium piece", "large piece", "small piece",
    "medium", "large", "small",
    "serving", "servings",
    "handful", "pinch", "dash",
}

UNIT_ALIASES = {
    "gram": "g", "grams": "g",
    "kilogram": "kg", "kilograms": "kg",
    "ounce": "oz", "ounces": "oz",
    "pound": "lb", "pounds": "lb",
    "cup": "cup", "cups": "cup",
    "tablespoon": "tbsp", "tablespoons": "tbsp",
    "teaspoon": "tsp", "teaspoons": "tsp",
    "milliliter": "ml", "milliliters": "ml",
    "millilitre": "ml", "millilitres": "ml",
    "liter": "l", "liters": "l", "litre": "l", "litres": "l",
    "slice": "slice", "slices": "slice",
    "piece": "piece", "pieces": "piece",
    "medium": "medium_piece", "large": "large_piece", "small": "small_piece",
    "medium piece": "medium_piece", "large piece": "large_piece", "small piece": "small_piece",
}

NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "half": 0.5, "quarter": 0.25,
}

FRACTION_MAP = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 0.333, "⅔": 0.667}


# ─────────────────────────────────────────────
# Rule-based parser
# ─────────────────────────────────────────────

def _normalize_text(text: str) -> str:
    text = text.lower().strip()
    for frac, val in FRACTION_MAP.items():
        text = text.replace(frac, str(val))
    return text


def _extract_quantity_and_unit(text: str) -> tuple[float | None, str | None, str]:
    """Returns (quantity, unit, remainder_text)."""
    # Pattern: "150g chicken breast", "2 tbsp olive oil", "1 medium banana"
    pattern = r'^(\d+\.?\d*)\s*(' + '|'.join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True)) + r')\b\s*(.*)'
    m = re.match(pattern, text, re.IGNORECASE)
    if m:
        qty = float(m.group(1))
        unit = UNIT_ALIASES.get(m.group(2).lower(), m.group(2).lower())
        return qty, unit, m.group(3).strip()

    # Pattern: "two cups of rice"
    word_pattern = r'^(' + '|'.join(NUMBER_WORDS.keys()) + r')\s+(' + \
                   '|'.join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True)) + r')\b\s*(.*)'
    m2 = re.match(word_pattern, text, re.IGNORECASE)
    if m2:
        qty = NUMBER_WORDS[m2.group(1).lower()]
        unit = UNIT_ALIASES.get(m2.group(2).lower(), m2.group(2).lower())
        return qty, unit, m2.group(3).strip()

    # No quantity prefix — look for trailing quantity e.g. "chicken breast 200g"
    m3 = re.search(r'\b(\d+\.?\d*)\s*(' + '|'.join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True)) + r')\b', text, re.IGNORECASE)
    if m3:
        qty = float(m3.group(1))
        unit = UNIT_ALIASES.get(m3.group(2).lower(), m3.group(2).lower())
        remainder = (text[:m3.start()] + text[m3.end():]).strip()
        return qty, unit, remainder

    return None, None, text


def _strip_words(text: str, wordset: set[str]) -> tuple[list[str], str]:
    """Remove known vocabulary words from text, return (found_words, remainder)."""
    found = []
    # Try multi-word matches first
    for word in sorted(wordset, key=len, reverse=True):
        if re.search(r'\b' + re.escape(word) + r'\b', text, re.IGNORECASE):
            found.append(word)
            text = re.sub(r'\b' + re.escape(word) + r'\b', ' ', text, flags=re.IGNORECASE)
    text = re.sub(r'\s+', ' ', text).strip()
    return found, text


def _strip_filler(text: str) -> str:
    fillers = [r'\bof\b', r'\bwith\b', r'\band\b', r'\ba\b', r'\ban\b', r'\bthe\b',
               r'\bsome\b', r'\bcooked\b', r'\bfresh\b']
    for f in fillers:
        text = re.sub(f, ' ', text, flags=re.IGNORECASE)
    return re.sub(r'\s+', ' ', text).strip()


def parse_rule_based(text: str) -> ParsedFood:
    norm = _normalize_text(text)

    qty, unit, remainder = _extract_quantity_and_unit(norm)

    # Remove "of" connector ("2 cups of rice" → "rice")
    remainder = re.sub(r'^of\s+', '', remainder).strip()

    methods_found, remainder = _strip_words(remainder, COOKING_METHODS)
    states_found, remainder  = _strip_words(remainder, COOKING_STATES)
    mods_found, remainder    = _strip_words(remainder, MODIFIERS)

    base_food = _strip_filler(remainder).strip(" ,.")

    # Confidence heuristic: longer, cleaner name = more confident
    confidence = 0.85
    if len(base_food) < 3:
        confidence = 0.4
    if len(base_food) > 4 and not re.search(r'[^a-z0-9\s\-]', base_food):
        confidence = 0.9

    return ParsedFood(
        base_food=base_food or text,
        state=states_found[0] if states_found else None,
        method=methods_found[0] if methods_found else None,
        modifiers=mods_found,
        quantity=qty,
        unit=unit,
        confidence=confidence,
        raw_input=text,
    )


# ─────────────────────────────────────────────
# LLM fallback parser
# ─────────────────────────────────────────────

LLM_SYSTEM_PROMPT = """You are a food parsing engine. Given a text description of food, extract structured information.
Respond ONLY with valid JSON in this exact format:
{
  "base_food": "the core ingredient name, simplified",
  "state": "cooked|raw|dried|frozen|canned|null",
  "method": "grilled|baked|boiled|fried|roasted|steamed|raw|null",
  "modifiers": ["list of modifiers like skinless, low-fat, etc"],
  "quantity": null_or_number,
  "unit": "g|kg|oz|lb|cup|tbsp|tsp|ml|l|piece|slice|medium_piece|large_piece|small_piece|null",
  "confidence": 0.0_to_1.0
}
Do not add any explanation. Return ONLY the JSON object."""


async def parse_with_llm(text: str) -> ParsedFood:
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{OPENAI_COMPATIBLE_URL}/chat/completions",
            headers={
                "Authorization": f"Bearer {LLM_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": LLM_MODEL,
                "messages": [
                    {"role": "system", "content": LLM_SYSTEM_PROMPT},
                    {"role": "user", "content": text},
                ],
                "temperature": 0,
                "max_tokens": 256,
            },
            timeout=15.0,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"].strip()
        # Strip markdown fences if present
        content = re.sub(r'^```(?:json)?\s*', '', content)
        content = re.sub(r'\s*```$', '', content)
        data = json.loads(content)
        return ParsedFood(
            base_food=data.get("base_food", text),
            state=data.get("state"),
            method=data.get("method"),
            modifiers=data.get("modifiers", []),
            quantity=data.get("quantity"),
            unit=data.get("unit"),
            confidence=data.get("confidence", 0.8),
            raw_input=text,
        )


# ─────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────

@app.get("/health/ping")
async def ping():
    return {"status": "ok"}


@app.post("/parse", response_model=ParseResponse)
async def parse_food(req: ParseRequest):
    """Parse a food text input into a structured ParsedFood."""
    rule_result = parse_rule_based(req.text)

    # Use LLM if rule-based confidence is low and LLM is configured
    if rule_result.confidence < 0.6 and USE_LLM:
        try:
            llm_result = await parse_with_llm(req.text)
            if llm_result.confidence > rule_result.confidence:
                logger.info(f"LLM used for: {req.text!r}")
                return ParseResponse(parsed=llm_result)
        except Exception as e:
            logger.warning(f"LLM parse failed, using rule-based: {e}")

    return ParseResponse(parsed=rule_result)
