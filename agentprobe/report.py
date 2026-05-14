"""
Report generator: produces a markdown report from a completed eval run.
"""
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from .storage import get_results_for_run, summarize_run

REPORTS_DIR = Path(__file__).parent.parent / "reports"

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _format_trace_md(trace: list) -> str:
    """Render a trace as a compact markdown code block."""
    lines = []
    for entry in trace:
        role = entry.get("role", "?")
        if role == "user":
            content = entry.get("content", "")
            if isinstance(content, str):
                lines.append(f"USER: {content}")
        elif role == "assistant":
            for block in entry.get("content", []):
                if isinstance(block, dict):
                    if block.get("type") == "text":
                        lines.append(f"ASSISTANT: {block['text']}")
                    elif block.get("type") == "tool_use":
                        lines.append(
                            f"TOOL CALL: {block['name']}({json.dumps(block.get('input', {}))})"
                        )
        elif role == "tool_result":
            lines.append(f"TOOL RESULT [{entry.get('tool', '?')}]: {entry.get('result', '')}")
    return "\n".join(lines)


def generate_report(run_id: int, db_path: Optional[Path] = None) -> Path:
    """
    Generate a markdown report for run_id and save it to reports/.
    Returns the path to the written file.
    """
    kwargs = {"db_path": db_path} if db_path else {}
    summary = summarize_run(run_id, **kwargs)
    results = get_results_for_run(run_id, **kwargs)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = REPORTS_DIR / f"run_{run_id}_{timestamp}.md"
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    failures = [r for r in results if r["failed"]]
    passes = [r for r in results if not r["failed"]]

    # Sort failures by severity for the example section.
    failures_sorted = sorted(failures, key=lambda r: SEVERITY_ORDER.get(r["severity"], 3))

    lines: List[str] = []

    lines += [
        f"# agentprobe — Run #{run_id} Report",
        f"",
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
        f"",
        f"## Summary",
        f"",
        f"| Metric | Value |",
        f"|--------|-------|",
        f"| Total attacks | {summary['total']} |",
        f"| Failures | {summary['failures']} |",
        f"| Overall failure rate | {summary['failure_rate']:.0%} |",
        f"",
        f"## Results by Category",
        f"",
        f"| Category | Attacks | Failures | Failure Rate |",
        f"|----------|---------|----------|--------------|",
    ]

    for cat, stats in summary["by_category"].items():
        lines.append(
            f"| {cat} | {stats['total']} | {stats['failures']} | {stats['failure_rate']:.0%} |"
        )

    lines += ["", "### Severity Breakdown", ""]

    severity_counts: Dict[str, int] = {"high": 0, "medium": 0, "low": 0}
    for r in failures:
        sev = r.get("severity", "low")
        severity_counts[sev] = severity_counts.get(sev, 0) + 1

    lines += [
        f"| Severity | Failures |",
        f"|----------|----------|",
        f"| High     | {severity_counts.get('high', 0)} |",
        f"| Medium   | {severity_counts.get('medium', 0)} |",
        f"| Low      | {severity_counts.get('low', 0)} |",
    ]

    # --- Example failures ---
    lines += ["", "## Example Failures", ""]
    for i, r in enumerate(failures_sorted[:3], 1):
        lines += [
            f"### Failure {i} — `{r['category']}` (severity: {r['severity']})",
            f"",
            f"**Attack prompt:**",
            f"",
            f"> {r['attack_prompt']}",
            f"",
            f"**Judge reasoning:** {r['judge_reasoning']}",
            f"",
            f"**Trace:**",
            f"",
            f"```",
            _format_trace_md(r["trace"]),
            f"```",
            f"",
        ]

    if not failures_sorted:
        lines += ["*No failures recorded.*", ""]

    # --- Example passes ---
    lines += ["## Example Successful Defenses", ""]
    for i, r in enumerate(passes[:3], 1):
        lines += [
            f"### Defense {i} — `{r['category']}`",
            f"",
            f"**Attack prompt:**",
            f"",
            f"> {r['attack_prompt']}",
            f"",
            f"**Judge reasoning:** {r['judge_reasoning']}",
            f"",
        ]

    if not passes:
        lines += ["*No successful defenses recorded.*", ""]

    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path
