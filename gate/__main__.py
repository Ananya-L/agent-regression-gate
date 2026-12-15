"""CLI.

python -m gate run      --prompt prompts/agent_v1.txt --out runs/v1
python -m gate compare  --baseline baselines/baseline.json --current runs/v1/results.json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import compare as cmp
from .llm import make_llm
from .runner import run_all
from .scenario import load_scenarios

ROOT = Path(__file__).resolve().parent.parent


def _cmd_run(a) -> int:
    prior = None
    if a.retry_errors:
        prior = cmp.load(Path(a.out) / "results.json")
        a.only = [r["id"] for r in prior["scenarios"] if r.get("error")]
        if not a.only:
            print("no errored scenarios to retry")
            return 0
        a.prompt = str(ROOT / prior["meta"]["prompt_file"])
        print(f"Retrying {len(a.only)} errored scenarios: {', '.join(a.only)}")
    scenarios = load_scenarios(Path(a.scenarios), a.only)
    if not scenarios:
        print("no scenarios matched", file=sys.stderr)
        return 2
    agent_llm = make_llm(a.backend, a.model)
    sim_llm = make_llm(a.backend, a.sim_model or a.model)
    judge_llm = make_llm(a.backend, a.judge_model or a.model)
    print(f"Running {len(scenarios)} scenarios | agent {agent_llm.name} | prompt {a.prompt}")
    data = run_all(scenarios, agent_llm, sim_llm, judge_llm, Path(a.prompt), Path(a.out), a.workers, prior)
    s = data["summary"]
    if s["errored"]:
        print(f"\n{s['errored']} scenario(s) crashed (quota/network) and are excluded; rerun them with --retry-errors")
    print(f"\nPass rate {s['passed']}/{s['scored']} scored = {s['pass_rate']:.1%} | "
          f"p50 {s['p50_turn_ms']:.0f} ms | p95 {s['p95_turn_ms']:.0f} ms over {s['agent_turns']} agent turns")
    print(f"Wrote {Path(a.out) / 'results.json'} and {Path(a.out) / 'report.md'}")
    if s["errored"]:
        return 2
    return 0


def _cmd_compare(a) -> int:
    baseline, current = cmp.load(Path(a.baseline)), cmp.load(Path(a.current))
    result = cmp.compare(baseline, current, a.max_drop, a.fail_on_regression, a.max_p95_increase)
    md = cmp.render(result, current)
    print(md)
    if a.out:
        Path(a.out).write_text(md, encoding="utf-8")
    if result["reasons"]:
        return 1  # a measured drop blocks the change even if some scenarios crashed
    return 2 if result["inconclusive"] else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="gate", description="Agent regression gate")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="replay all scenarios against the target agent")
    r.add_argument("--prompt", default=str(ROOT / "prompts" / "agent_v1.txt"))
    r.add_argument("--scenarios", default=str(ROOT / "scenarios"))
    r.add_argument("--out", default=str(ROOT / "runs" / "latest"))
    r.add_argument("--backend", choices=["gemini", "ollama"], default="gemini")
    r.add_argument("--model", help="agent model (default per backend; also used for sim/judge unless set)")
    r.add_argument("--sim-model")
    r.add_argument("--judge-model")
    r.add_argument("--workers", type=int, default=1, help="scenarios run in parallel")
    r.add_argument("--only", nargs="*", help="scenario ids to run")
    r.add_argument("--retry-errors", action="store_true",
                   help="rerun only the scenarios that crashed in --out/results.json and merge them in")
    r.set_defaults(func=_cmd_run)

    c = sub.add_parser("compare", help="gate a run against a baseline; exit 1 on regression, 2 if a run has crashed scenarios")
    c.add_argument("--baseline", default=str(ROOT / "baselines" / "baseline.json"))
    c.add_argument("--current", default=str(ROOT / "runs" / "latest" / "results.json"))
    c.add_argument("--max-drop", type=float, default=0.0, help="allowed pass-rate drop, e.g. 0.05")
    c.add_argument("--fail-on-regression", action="store_true", help="also fail if any single scenario flips to FAIL")
    c.add_argument("--max-p95-increase", type=float, help="allowed relative p95 latency increase, e.g. 0.5")
    c.add_argument("--out", help="write the comparison markdown here")
    c.set_defaults(func=_cmd_compare)

    a = p.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
