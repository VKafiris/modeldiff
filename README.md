# modeldiff

**Audit LLM model swaps before they silently break production.**

OpenAI is shutting down `gpt-4o`, `gpt-4o-mini`, `gpt-4.1`, and `gpt-4.1-mini` from the API on **January 14, 2027** (pointing to `gpt-6-luna`), and Anthropic retires Claude Opus 4.5 on **January 22, 2027**.

Changing a model string is a 1-line edit—but cheaper or newer models routinely drop tool calls, alter JSON keys, or nearly double your p95 latency while looking like a clean cost win.

`modeldiff` replays your real JSONL logs against both models, pulls live token pricing automatically, and outputs a visual go/no-go HTML report.

![ModelDiff BLOCKED Report](assets/blocked_report.jpg)
*20-sample audit: `gemini-3.5-flash-lite → gemini-3.1-flash-lite` looked like a **-37.1% cost win** ($14.95 → $9.41/mo @ 100k req/mo) with matching avg output tokens (50.2 → 49.5). `modeldiff` still marked it **BLOCKED** after catching a silently dropped tool call (`req_019`), a missing argument key (`req_016`), and an **84% p95 latency jump** (932 ms → 1719 ms).*

![ModelDiff SAFE TO SWAP Report](assets/safe_to_swap-report.jpg)
*2-sample sanity check: `gemini-3.5-flash-lite → gemini-3.1-flash-lite` showing a clean **SAFE TO SWAP** verdict with **-35.9% lower cost** ($6.38 → $4.09/mo @ 100k req/mo), faster p95 latency (1503 ms → 1241 ms), and 0 regressions.*

## Quickstart

```bash
git clone https://github.com/VKafiris/modeldiff.git
cd modeldiff
pip install -e .

Set your API key (works with OpenAI, Gemini OpenAI-compatible endpoints, OpenRouter, Groq, or Ollama):

```bash
# macOS / Linux
export OPENAI_API_KEY="your-key"

# Windows PowerShell
$env:OPENAI_API_KEY="your-key"

modeldiff run -i stress_logs.jsonl --from gpt-4o --to gpt-6-luna -o ./reports
```

**What It Checks**

JSON parseability & structure across nested schemas

Tool-call mismatches (TOOL_NAME_MISMATCH, TOOL_ARG_KEY_MISMATCH, dropped parallel calls)

Live dynamic pricing (pulled from LiteLLM/OpenRouter registries with a 24h local cache, projected to 100k req/mo)

p95 latency & output token drift

Verdict badge: SAFE_TO_SWAP, REVIEW_REQUIRED, or BLOCKED

**Why modeldiff (vs. Promptfoo / Eval Suites)?**

modeldiff is built for zero-config migration triage, not full eval suites. Replay a raw JSONL export of your existing logs once and get a single HTML go/no-go report with live LiteLLM/OpenRouter pricing—no YAML configs or test harness required.

Note on sample size: The included 20-prompt run is a quick smoke-test demo. For production migrations, pass a larger JSONL export of your real traffic.

**Need a Hands-On Migration Audit?**

modeldiff is free and open-source. If you're migrating production workflows off gpt-4o / gpt-4.1 before January 14, 2027 and want a done-for-you audit (log export, multi-model replay, prompt/tool-schema fixes, and a go-live report), reach out directly:

LinkedIn: vassilis-kafiris (DMs open)
