import asyncio
import json
import sys
from pathlib import Path
import click
from .diff import build_report_data
from .report import write_reports
from .runner import replay_samples


@click.group()
def cli() -> None:
    """ModelDiff — Model-Swap Cost & Breakage Diff Runner."""


@cli.command()
@click.option("--input", "-i", "input_path", required=True, type=click.Path(exists=True), help="Path to JSONL prompt logs.")
@click.option("--from", "source_model", default="gpt-4o", show_default=True, help="Retiring source model ID.")
@click.option("--to", "target_model", required=True, help="Target replacement model ID.")
@click.option("--limit", "-n", default=25, show_default=True, type=int, help="Max number of samples to replay.")
@click.option("--monthly-volume", default=100_000, show_default=True, type=int, help="Monthly request volume for cost projection.")
@click.option("--concurrency", "-c", default=5, show_default=True, type=int, help="Max concurrent API calls.")
@click.option("--format", "fmt", default="both", type=click.Choice(["html", "json", "both"]), show_default=True)
@click.option("--output", "-o", default="./modeldiff-report", show_default=True, help="Output directory.")
def run(
    input_path: str,
    source_model: str,
    target_model: str,
    limit: int,
    monthly_volume: int,
    concurrency: int,
    fmt: str,
    output: str,
) -> None:
    """Replay JSONL logs against source & target models and generate a migration diff report."""
    lines = Path(input_path).read_text(encoding="utf-8").splitlines()
    samples = [json.loads(line) for line in lines if line.strip()][:limit]

    click.echo(f"Replaying {len(samples)} samples: {source_model} -> {target_model} (concurrency={concurrency})...")
    results = asyncio.run(replay_samples(samples, source_model, target_model, concurrency=concurrency))

    report_data = build_report_data(results, source_model, target_model, monthly_volume=monthly_volume)
    write_reports(report_data, output, fmt=fmt)

    cs = report_data["cost_summary"]
    click.echo(f"\nVerdict: {report_data['verdict']}")
    click.echo(f"Projected monthly cost: ${cs['projected_monthly_source_usd']} -> ${cs['projected_monthly_target_usd']} ({cs['delta_percent']:+.2f}%)")
    click.echo(f"Regressions found: {len(report_data['regressions'])} / {len(samples)}")
    click.echo(f"Reports written to: {output}/")

    if report_data["verdict"] == "BLOCKED":
        sys.exit(1)