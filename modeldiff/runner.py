#Async replay engine with concurrency throttling, latency measurement, and optional baseline_response reuse so users don't pay twice if they already logged the old model's output.
import asyncio
import json
import time
from typing import Any
from openai import AsyncOpenAI
from .pricing import calculate_cost_usd


async def _call_model(
    client: AsyncOpenAI,
    model: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Executes a single chat completion and normalizes output, tokens, and latency."""
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": payload["messages"],
    }
    if "tools" in payload and payload["tools"]:
        kwargs["tools"] = payload["tools"]
    if "response_format" in payload and payload["response_format"]:
        kwargs["response_format"] = payload["response_format"]
    if "temperature" in payload:
        kwargs["temperature"] = payload["temperature"]

    start = time.perf_counter()
    resp = await client.chat.completions.create(**kwargs)
    latency_ms = round((time.perf_counter() - start) * 1000, 2)

    choice = resp.choices[0].message
    tool_calls = []
    if choice.tool_calls:
        for tc in choice.tool_calls:
            try:
                parsed_args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                parsed_args = {"_raw": tc.function.arguments}
            tool_calls.append({"name": tc.function.name, "arguments": parsed_args})

    prompt_tokens = resp.usage.prompt_tokens if resp.usage else 0
    completion_tokens = resp.usage.completion_tokens if resp.usage else 0

    return {
        "model": model,
        "content": choice.content or "",
        "tool_calls": tool_calls,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "cost_usd": calculate_cost_usd(model, prompt_tokens, completion_tokens),
        "latency_ms": latency_ms,
        "error": None,
    }


async def replay_samples(
    samples: list[dict[str, Any]],
    source_model: str,
    target_model: str,
    concurrency: int = 5,
) -> list[dict[str, Any]]:
    """Replays all samples against source (or cached baseline) and target models."""
    client = AsyncOpenAI(timeout=30.0, max_retries=1)
    semaphore = asyncio.Semaphore(concurrency)

    async def process_one(idx: int, sample: dict[str, Any]) -> dict[str, Any]:
        req_id = sample.get("id", f"req_{idx + 1:03d}")
        expects_json = (
            sample.get("response_format", {}).get("type") == "json_object"
            or sample.get("response_format", {}).get("type") == "json_schema"
        )

        async with semaphore:
            # Reuse cached baseline if provided in JSONL
            if "baseline_response" in sample:
                base = sample["baseline_response"]
                src_res = {
                    "model": source_model,
                    "content": base.get("content", ""),
                    "tool_calls": base.get("tool_calls", []),
                    "prompt_tokens": base.get("prompt_tokens", 0),
                    "completion_tokens": base.get("completion_tokens", 0),
                    "cost_usd": calculate_cost_usd(
                        source_model,
                        base.get("prompt_tokens", 0),
                        base.get("completion_tokens", 0),
                    ),
                    "latency_ms": base.get("latency_ms", 0.0),
                    "error": None,
                }
            else:
                try:
                    src_res = await _call_model(client, source_model, sample)
                except Exception as e:
                    src_res = {
                        "model": source_model,
                        "content": "",
                        "tool_calls": [],
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "cost_usd": 0.0,
                        "latency_ms": 0.0,
                        "error": str(e),
                    }

            try:
                tgt_res = await _call_model(client, target_model, sample)
            except Exception as e:
                tgt_res = {
                    "model": target_model,
                    "content": "",
                    "tool_calls": [],
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "cost_usd": 0.0,
                    "latency_ms": 0.0,
                    "error": str(e),
                }

        return {
            "id": req_id,
            "expects_json": expects_json,
            "source": src_res,
            "target": tgt_res,
        }

    tasks = [process_one(i, s) for i, s in enumerate(samples)]
    return await asyncio.gather(*tasks)