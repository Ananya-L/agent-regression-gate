"""Markdown report for a single run."""

from __future__ import annotations

import json
from pathlib import Path


def _transcript_md(r: dict) -> str:
    lines = []
    for i, t in enumerate(r["turns"], 1):
        lines.append(f"**Turn {i}** ({t['latency_ms']:.0f} ms)  ")
        lines.append(f"> **Customer:** {t['user']}")
        for c in t["tool_calls"]:
            lines.append(f">\n> `{c['name']}({json.dumps(c['args'], ensure_ascii=False)})` -> `{json.dumps(c['result'], ensure_ascii=False)}`")
        lines.append(f">\n> **Agent:** {t['agent']}\n")
    return "\n".join(lines)


def write_report(data: dict, path: Path) -> None:
    m, s = data["meta"], data["summary"]
    out = [
        "# Agent regression run",
        "",
        f"- Agent model: `{m['agent_model']}` | simulator: `{m['simulator_model']}` | judge: `{m['judge_model']}`",
        f"- Prompt: `{m['prompt_file']}` (sha256 `{m['prompt_sha256']}`)",
        f"- Started: {m['started_at']} | wall time {s['wall_s']} s",
        "",
        "| Scenarios | Crashed (not scored) | Passed | Pass rate | Agent turns | p50 turn latency | p95 turn latency |",
        "|---|---|---|---|---|---|---|",
        f"| {s['total']} | {s.get('errored', 0)} | {s['passed']}/{s.get('scored', s['total'])} | {s['pass_rate']:.1%} | {s['agent_turns']} | {s['p50_turn_ms']:.0f} ms | {s['p95_turn_ms']:.0f} ms |",
        "",
        "## Per scenario",
        "",
        "| Scenario | Result | Turns | Failed checks |",
        "|---|---|---|---|",
    ]
    for r in data["scenarios"]:
        failed = "; ".join(c["check"] for c in r["checks"] if not c["passed"]) or "-"
        res = "ERROR" if r.get("error") else ("PASS" if r["passed"] else "**FAIL**")
        out.append(f"| `{r['id']}` | {res} | {len(r['turns'])} | {failed} |")
    fails = [r for r in data["scenarios"] if not r["passed"]]  # includes crashed ones, with traceback
    if fails:
        out += ["", "## Failures", ""]
        for r in fails:
            out.append(f"### `{r['id']}`\n")
            for c in r["checks"]:
                if not c["passed"]:
                    detail = f" - {c['detail']}" if c.get("detail") else ""
                    out.append(f"- FAILED: {c['check']}{detail}")
            out.append("")
            out.append(_transcript_md(r))
            if r.get("error"):
                out.append(f"```\n{r['error']}\n```")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
