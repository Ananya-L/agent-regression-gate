"""Regression gate: compare a run against a saved baseline and decide pass/fail."""

from __future__ import annotations

import json
from pathlib import Path


def compare(baseline: dict, current: dict, max_drop: float = 0.0, fail_on_regression: bool = False,
            max_p95_increase: float | None = None) -> dict:
    # Only scenarios that ran to completion count; crashed ones make the verdict inconclusive.
    b_res = {r["id"]: r["passed"] for r in baseline["scenarios"] if not r.get("error")}
    c_res = {r["id"]: r["passed"] for r in current["scenarios"] if not r.get("error")}
    errored = sorted({r["id"] for r in baseline["scenarios"] + current["scenarios"] if r.get("error")})
    common = sorted(set(b_res) & set(c_res))
    regressions = [i for i in common if b_res[i] and not c_res[i]]
    fixes = [i for i in common if not b_res[i] and c_res[i]]
    b_rate, c_rate = baseline["summary"]["pass_rate"], current["summary"]["pass_rate"]
    b_p95, c_p95 = baseline["summary"]["p95_turn_ms"], current["summary"]["p95_turn_ms"]

    reasons = []
    if c_rate < b_rate - max_drop - 1e-9:
        reasons.append(f"pass rate fell {b_rate:.1%} -> {c_rate:.1%} (allowed drop {max_drop:.1%})")
    if fail_on_regression and regressions:
        reasons.append(f"{len(regressions)} scenario(s) regressed")
    if max_p95_increase is not None and b_p95 and c_p95 > b_p95 * (1 + max_p95_increase):
        reasons.append(f"p95 turn latency rose {b_p95:.0f} -> {c_p95:.0f} ms (allowed +{max_p95_increase:.0%})")
    return {
        "ok": not reasons and not errored,
        "inconclusive": bool(errored),
        "errored": errored,
        "reasons": reasons,
        "baseline_pass_rate": b_rate,
        "current_pass_rate": c_rate,
        "baseline_p95_ms": b_p95,
        "current_p95_ms": c_p95,
        "regressions": regressions,
        "fixes": fixes,
        "only_in_baseline": sorted(set(b_res) - set(c_res)),
        "only_in_current": sorted(set(c_res) - set(b_res)),
    }


def render(result: dict, current: dict) -> str:
    verdict = "FAIL" if result["reasons"] else ("INCONCLUSIVE" if result["inconclusive"] else "PASS")
    lines = [
        f"# Regression gate: {verdict}",
        "",
        "| Metric | Baseline | Current |",
        "|---|---|---|",
        f"| Pass rate | {result['baseline_pass_rate']:.1%} | {result['current_pass_rate']:.1%} |",
        f"| p95 turn latency | {result['baseline_p95_ms']:.0f} ms | {result['current_p95_ms']:.0f} ms |",
        "",
    ]
    for r in result["reasons"]:
        lines.append(f"- BLOCKED: {r}")
    if result["errored"]:
        lines.append(f"- {len(result['errored'])} scenario(s) crashed (API quota or network) and were not scored: "
                     + ", ".join(f"`{e}`" for e in result["errored"]) + ". Rerun with `python -m gate run --retry-errors`.")
    if result["regressions"]:
        by_id = {r["id"]: r for r in current["scenarios"]}
        lines += ["", "## Regressed scenarios (passed in baseline, fail now)", ""]
        for sid in result["regressions"]:
            failed = [c for c in by_id[sid]["checks"] if not c["passed"]]
            why = "; ".join(c["check"] + (f" ({c['detail']})" if c.get("detail") else "") for c in failed)
            lines.append(f"- `{sid}`: {why}")
    if result["fixes"]:
        lines += ["", "## Newly passing", ""] + [f"- `{s}`" for s in result["fixes"]]
    return "\n".join(lines) + "\n"


def load(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
