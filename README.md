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
git clone [https://github.com/VKafiris/modeldiff.git](https://github.com/VKafiris/modeldiff.git)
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
