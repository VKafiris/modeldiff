#Deterministic diff engine comparing cost delta, JSON parse failures, tool-call name/key mismatches, output verbosity shift, and p95 latency.
import json
import math
from datetime import datetime, timezone
from typing import Any


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    sorted_vals = sorted(values)
    k = (len(sorted_vals) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(sorted_vals[int(k)], 2)
    return round(sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f), 2)


def _is_valid_json(text: str) -> bool:
    try:
        json.loads(text)
        return True
    except (json.JSONDecodeError, TypeError):
        return False


def build_report_data(
    results: list[dict[str, Any]],
    source_model: str,
    target_model: str,
    monthly_volume: int = 100_000,
) -> dict[str, Any]:
    """Aggregates raw replay pairs into an executive migration diff report."""
    n = len(results)
    if n == 0:
        raise ValueError("No samples to analyze.")

    src_costs = [r["source"]["cost_usd"] for r in results]
    tgt_costs = [r["target"]["cost_usd"] for r in results]
    src_avg_cost = sum(src_costs) / n
    tgt_avg_cost = sum(tgt_costs) / n

    delta_pct = (
        ((tgt_avg_cost - src_avg_cost) / src_avg_cost) * 100.0
        if src_avg_cost > 0
        else 0.0
    )

    proj_src_mo = src_avg_cost * monthly_volume
    proj_tgt_mo = tgt_avg_cost * monthly_volume
    proj_savings_mo = proj_src_mo - proj_tgt_mo

    src_out_tokens = [r["source"]["completion_tokens"] for r in results]
    tgt_out_tokens = [r["target"]["completion_tokens"] for r in results]
    src_latencies = [r["source"]["latency_ms"] for r in results if r["source"]["latency_ms"] > 0]
    tgt_latencies = [r["target"]["latency_ms"] for r in results if r["target"]["latency_ms"] > 0]

    json_fail_src = 0
    json_fail_tgt = 0
    tool_name_mismatches = 0
    tool_arg_key_mismatches = 0
    api_errors_tgt = 0
    regressions: list[dict[str, Any]] = []

    for r in results:
        src = r["source"]
        tgt = r["target"]

        if tgt.get("error"):
            api_errors_tgt += 1
            regressions.append({
                "id": r["id"],
                "type": "TARGET_API_ERROR",
                "severity": "HIGH",
                "detail": tgt["error"],
                "source_preview": src["content"][:200],
                "target_preview": f"ERROR: {tgt['error']}",
                "source_cost_usd": round(src["cost_usd"], 6),
                "target_cost_usd": round(tgt["cost_usd"], 6),
            })
            continue

        # 1. JSON Validity Check
        if r.get("expects_json"):
            src_ok = _is_valid_json(src["content"])
            tgt_ok = _is_valid_json(tgt["content"])
            if not src_ok:
                json_fail_src += 1
            if not tgt_ok:
                json_fail_tgt += 1
                regressions.append({
                    "id": r["id"],
                    "type": "JSON_PARSE_FAILURE",
                    "severity": "HIGH",
                    "detail": "Target model returned invalid JSON.",
                    "source_preview": src["content"][:300],
                    "target_preview": tgt["content"][:300],
                    "source_cost_usd": round(src["cost_usd"], 6),
                    "target_cost_usd": round(tgt["cost_usd"], 6),
                })

        # 2. Tool-Call Structural Diff
        src_tools = src.get("tool_calls", [])
        tgt_tools = tgt.get("tool_calls", [])
        src_names = [t["name"] for t in src_tools]
        tgt_names = [t["name"] for t in tgt_tools]

        if src_names != tgt_names:
            tool_name_mismatches += 1
            regressions.append({
                "id": r["id"],
                "type": "TOOL_NAME_MISMATCH",
                "severity": "HIGH",
                "detail": f"Expected tools {src_names}, got {tgt_names}",
                "source_preview": json.dumps(src_tools),
                "target_preview": json.dumps(tgt_tools),
                "source_cost_usd": round(src["cost_usd"], 6),
                "target_cost_usd": round(tgt["cost_usd"], 6),
            })
        else:
            for st, tt in zip(src_tools, tgt_tools):
                s_keys = sorted(st.get("arguments", {}).keys())
                t_keys = sorted(tt.get("arguments", {}).keys())
                if s_keys != t_keys:
                    tool_arg_key_mismatches += 1
                    regressions.append({
                        "id": r["id"],
                        "type": "TOOL_ARG_KEY_MISMATCH",
                        "severity": "MEDIUM",
                        "detail": f"Tool '{st['name']}' arg keys changed: {s_keys} -> {t_keys}",
                        "source_preview": json.dumps(st),
                        "target_preview": json.dumps(tt),
                        "source_cost_usd": round(src["cost_usd"], 6),
                        "target_cost_usd": round(tgt["cost_usd"], 6),
                    })

    high_count = sum(1 for reg in regressions if reg["severity"] == "HIGH")
    if high_count > 0:
        verdict = "BLOCKED"
    elif regressions or delta_pct > 25:
        verdict = "REVIEW_REQUIRED"
    else:
        verdict = "SAFE_TO_SWAP"

    avg_src_out = round(sum(src_out_tokens) / n, 1)
    avg_tgt_out = round(sum(tgt_out_tokens) / n, 1)
    out_token_delta_pct = (
        round(((avg_tgt_out - avg_src_out) / avg_src_out) * 100.0, 1)
        if avg_src_out > 0
        else 0.0
    )

    return {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "source_model": source_model,
            "target_model": target_model,
            "samples_tested": n,
            "projected_monthly_volume": monthly_volume,
        },
        "verdict": verdict,
        "cost_summary": {
            "source_avg_cost_usd": round(src_avg_cost, 6),
            "target_avg_cost_usd": round(tgt_avg_cost, 6),
            "delta_percent": round(delta_pct, 2),
            "projected_monthly_source_usd": round(proj_src_mo, 2),
            "projected_monthly_target_usd": round(proj_tgt_mo, 2),
            "projected_monthly_savings_usd": round(proj_savings_mo, 2),
        },
        "reliability_summary": {
            "api_errors_target": api_errors_tgt,
            "json_parse_failures": {"source": json_fail_src, "target": json_fail_tgt},
            "tool_name_mismatches": tool_name_mismatches,
            "tool_arg_key_mismatches": tool_arg_key_mismatches,
            "avg_output_tokens": {"source": avg_src_out, "target": avg_tgt_out, "delta_percent": out_token_delta_pct},
            "p95_latency_ms": {
                "source": _percentile(src_latencies, 95),
                "target": _percentile(tgt_latencies, 95),
            },
        },
        "regressions": regressions,
    }