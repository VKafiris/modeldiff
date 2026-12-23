#Generates both migration_report.json and a self-contained, zero-dependency migration_report.html ready to forward to a CTO or CFO.
import json
from pathlib import Path
from typing import Any
from jinja2 import Template

HTML_TEMPLATE = Template("""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>ModelDiff Audit: {{ r.meta.source_model }} → {{ r.meta.target_model }}</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 32px; }
    .container { max-width: 1000px; margin: 0 auto; }
    .header { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #334155; padding-bottom: 20px; margin-bottom: 24px; }
    .badge { padding: 6px 14px; border-radius: 999px; font-weight: 700; font-size: 13px; letter-spacing: 0.04em; }
    .SAFE_TO_SWAP { background: #065f46; color: #d1fae5; }
    .REVIEW_REQUIRED { background: #92400e; color: #fef3c7; }
    .BLOCKED { background: #991b1b; color: #fee2e2; }
    .grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 32px; }
    .card { background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 16px; }
    .card-label { font-size: 12px; color: #94a3b8; text-transform: uppercase; margin-bottom: 6px; }
    .card-value { font-size: 24px; font-weight: 700; }
    .card-sub { font-size: 12px; color: #cbd5e1; margin-top: 4px; }
    table { width: 100%; border-collapse: collapse; background: #1e293b; border-radius: 10px; overflow: hidden; }
    th, td { padding: 12px 14px; text-align: left; border-bottom: 1px solid #334155; font-size: 13px; vertical-align: top; }
    th { background: #0f172a; color: #94a3b8; font-weight: 600; }
    pre { margin: 0; white-space: pre-wrap; word-break: break-word; font-size: 12px; color: #e2e8f0; background: #0f172a; padding: 8px; border-radius: 6px; }
    .sev-HIGH { color: #f87171; font-weight: 700; }
    .sev-MEDIUM { color: #fbbf24; font-weight: 700; }
    .footer { margin-top: 32px; font-size: 12px; color: #64748b; text-align: center; }
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <div>
        <h1 style="margin:0; font-size: 22px;">{{ r.meta.source_model }} → {{ r.meta.target_model }}</h1>
        <p style="margin:4px 0 0; color:#94a3b8; font-size:13px;">
          {{ r.meta.samples_tested }} samples tested · Projected @ {{ "{:,}".format(r.meta.projected_monthly_volume) }} req/mo · {{ r.meta.generated_at[:10] }}
        </p>
      </div>
      <span class="badge {{ r.verdict }}">{{ r.verdict.replace('_', ' ') }}</span>
    </div>

    <div class="grid">
      <div class="card">
        <div class="card-label">Monthly Cost Delta</div>
        <div class="card-value">
          {% if r.cost_summary.projected_monthly_savings_usd >= 0 %}-{% else %}+{% endif %}${{ "%.2f"|format(r.cost_summary.projected_monthly_savings_usd|abs) }}
        </div>
        <div class="card-sub">{{ "%+.1f"|format(r.cost_summary.delta_percent) }}% (${{ "%.2f"|format(r.cost_summary.projected_monthly_source_usd) }} → ${{ "%.2f"|format(r.cost_summary.projected_monthly_target_usd) }})</div>
      </div>
      <div class="card">
        <div class="card-label">Regressions Found</div>
        <div class="card-value">{{ r.regressions|length }} / {{ r.meta.samples_tested }}</div>
        <div class="card-sub">{{ r.reliability_summary.json_parse_failures.target }} JSON · {{ r.reliability_summary.tool_name_mismatches + r.reliability_summary.tool_arg_key_mismatches }} tool</div>
      </div>
      <div class="card">
        <div class="card-label">p95 Latency</div>
        <div class="card-value">{{ "%.0f"|format(r.reliability_summary.p95_latency_ms.target) }} ms</div>
        <div class="card-sub">was {{ "%.0f"|format(r.reliability_summary.p95_latency_ms.source) }} ms</div>
      </div>
      <div class="card">
        <div class="card-label">Avg Output Tokens</div>
        <div class="card-value">{{ r.reliability_summary.avg_output_tokens.target }}</div>
        <div class="card-sub">{{ "%+.1f"|format(r.reliability_summary.avg_output_tokens.delta_percent) }}% vs {{ r.reliability_summary.avg_output_tokens.source }}</div>
      </div>
    </div>

    <h2 style="font-size:16px; margin-bottom:12px;">Detected Regressions ({{ r.regressions|length }})</h2>
    {% if r.regressions %}
    <table>
      <thead>
        <tr>
          <th style="width:90px;">ID</th>
          <th style="width:160px;">Type / Severity</th>
          <th>Source Output</th>
          <th>Target Output</th>
        </tr>
      </thead>
      <tbody>
        {% for reg in r.regressions %}
        <tr>
          <td><code>{{ reg.id }}</code></td>
          <td>
            <div class="sev-{{ reg.severity }}">{{ reg.severity }}</div>
            <div>{{ reg.type }}</div>
            <div style="color:#94a3b8; font-size:11px; margin-top:4px;">{{ reg.detail }}</div>
          </td>
          <td><pre>{{ reg.source_preview }}</pre></td>
          <td><pre>{{ reg.target_preview }}</pre></td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
    {% else %}
    <div class="card" style="color:#86efac;">No JSON parse failures, tool-call mismatches, or API errors detected across the tested sample set.</div>
    {% endif %}

    <div class="footer">
      Generated by <strong>ModelDiff v0.1.0</strong> — Model-Swap Cost &amp; Breakage Audit
    </div>
  </div>
</body>
</html>
""")


def write_reports(report_data: dict[str, Any], output_dir: str, fmt: str = "both") -> None:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    if fmt in ("json", "both"):
        json_path = out / "migration_report.json"
        json_path.write_text(json.dumps(report_data, indent=2), encoding="utf-8")

    if fmt in ("html", "both"):
        html_path = out / "migration_report.html"
        html_path.write_text(HTML_TEMPLATE.render(r=report_data), encoding="utf-8")