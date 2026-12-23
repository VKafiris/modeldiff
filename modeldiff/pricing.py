"""Dynamic LLM pricing loader with 24h local cache and safe fallback."""

import json
import time
import urllib.request
from pathlib import Path
from typing import Optional, Tuple

LITELLM_URL = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
OPENROUTER_URL = "https://openrouter.ai/api/v1/models"
CACHE_DIR = Path.home() / ".cache" / "modeldiff"
CACHE_FILE = CACHE_DIR / "pricing_cache.json"
CACHE_TTL_SECONDS = 86400  # 24 hours

# Last-resort offline fallback (input_usd_per_1m, output_usd_per_1m)
FALLBACK_PRICING: dict[str, Tuple[float, float]] = {
    "gemini-4-hydrogen": (1.50, 7.50),
    "gemini-helium": (0.75, 3.75),
    "gemini-4-neon": (3.00, 15.00),
    "gpt-4o": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-5.6-terra": (1.50, 6.00),
    "gpt-6-luna": (1.00, 4.00),
}

_MEMORY_CACHE: Optional[dict[str, Tuple[float, float]]] = None


def _fetch_json(url: str, timeout: int = 10) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "modeldiff/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_pricing_table(force_refresh: bool = False) -> dict[str, Tuple[float, float]]:
    """Returns {model_id: (input_usd_per_1m, output_usd_per_1m)}."""
    global _MEMORY_CACHE
    if _MEMORY_CACHE is not None and not force_refresh:
        return _MEMORY_CACHE

    if not force_refresh and CACHE_FILE.exists():
        age = time.time() - CACHE_FILE.stat().st_mtime
        if age < CACHE_TTL_SECONDS:
            data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            _MEMORY_CACHE = {k: (float(v[0]), float(v[1])) for k, v in data.items()}
            return _MEMORY_CACHE

    table: dict[str, Tuple[float, float]] = {}

    # 1. Primary: LiteLLM public registry
    try:
        data = _fetch_json(LITELLM_URL)
        for model_id, info in data.items():
            if not isinstance(info, dict):
                continue
            in_cost = info.get("input_cost_per_token")
            out_cost = info.get("output_cost_per_token")
            if in_cost is not None and out_cost is not None:
                table[model_id] = (
                    round(float(in_cost) * 1_000_000, 4),
                    round(float(out_cost) * 1_000_000, 4),
                )
    except Exception:
        pass

    # 2. Secondary: OpenRouter public catalog (fills any gaps)
    try:
        data = _fetch_json(OPENROUTER_URL)
        for item in data.get("data", []):
            slug = item.get("id", "")
            short_name = slug.split("/")[-1]
            pricing = item.get("pricing", {})
            p_cost = float(pricing.get("prompt", 0) or 0) * 1_000_000
            c_cost = float(pricing.get("completion", 0) or 0) * 1_000_000
            if p_cost > 0 or c_cost > 0:
                rate = (round(p_cost, 4), round(c_cost, 4))
                table.setdefault(slug, rate)
                table.setdefault(short_name, rate)
    except Exception:
        pass

    if table:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(json.dumps(table), encoding="utf-8")

    # Merge offline fallback only for missing keys
    for model_id, rate in FALLBACK_PRICING.items():
        table.setdefault(model_id, rate)

    _MEMORY_CACHE = table
    return table


def get_model_price(model: str) -> Optional[Tuple[float, float]]:
    """Looks up (input_per_1m, output_per_1m) with provider-prefix fallback."""
    table = load_pricing_table()
    if model in table:
        return table[model]
    for prefix in ("gemini/", "google/", "openai/", "anthropic/"):
        key = f"{prefix}{model}"
        if key in table:
            return table[key]
    return None


def calculate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Calculates USD cost for a single completion based on live or fallback rates."""
    rate = get_model_price(model)
    if rate is None:
        return 0.0
    in_rate, out_rate = rate
    return (prompt_tokens / 1_000_000) * in_rate + (completion_tokens / 1_000_000) * out_rate