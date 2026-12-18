"""Loop agent vs LangGraph agent: same scenarios, model and prompts.

python -m gate.compare_agents run --agent langgraph --prompt v1          # prints the plan only, no API calls
python -m gate.compare_agents run --agent langgraph --prompt v1 --go     # live Gemini calls (counts against quota)
python -m gate.compare_agents table [results.json ...]                   # offline; default runs/cmp/*/results.json

One cell = one agent on one prompt (23 scenarios). Run one cell per day on the free tier. The loop agent's
existing runs (runs/v1_b, runs/v2_broken) can go straight into `table` as its cells.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from . import compare as cmp
from .llm import make_llm
from .runner import run_all
from .scenario import load_scenarios

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = {"v1": "agent_v1.txt", "broken": "agent_v2_broken.txt"}
FREE_TIER_REQUESTS = 500


def run_cell(agent: str, prompt: str, make, root: Path = ROOT / "runs" / "cmp", scenarios: Path = ROOT / "scenarios"):
    os.environ["GATE_AGENT"] = agent  # read per scenario in runner.run_scenario
    llm = make()
    return run_all(load_scenarios(scenarios), llm, llm, llm, ROOT / "prompts" / PROMPTS[prompt], root / f"{agent}_{prompt}")


def _key(d: dict) -> tuple[str, str]:
    f = d["meta"]["prompt_file"]
    return d["meta"].get("agent_impl", "loop"), "broken" if "broken" in f else "v1" if "agent_v1" in f else f


def table(paths: list[Path]) -> str:
    cells = {}
    for p in paths:  # later paths win when two runs share a cell
        d = cmp.load(p)
        cells[_key(d)] = d
    rows = ["| Agent | Prompt | Passed / scored | p95 turn | Crashed |", "|---|---|---|---|---|"]
    for (a, pr), d in sorted(cells.items()):
        s = d["summary"]
        rows.append(f"| {a} | {pr} | {s['passed']}/{s['scored']} ({s['pass_rate']:.1%}) | {s['p95_turn_ms']:.0f} ms | {s['errored']} |")
    out = ["\n".join(rows), ""]
    for a in sorted({k[0] for k in cells}):
        if (a, "v1") in cells and (a, "broken") in cells:
            r = cmp.compare(cells[(a, "v1")], cells[(a, "broken")])
            out.append(f"- {a}: weakened prompt flips {len(r['regressions'])} scenario(s) from PASS to FAIL"
                       + (f" ({', '.join(r['regressions'])})" if r["regressions"] else ""))
    return "\n".join(out) + "\n"


def _cmd_run(a) -> int:
    n = len(load_scenarios(ROOT / "scenarios"))
    base = cmp.load(ROOT / "runs" / "v1_b" / "results.json")["summary"]["agent_turns"]
    print(f"Plan: agent={a.agent} prompt={a.prompt} scenarios={n}")
    print(f"Lower-bound requests: ~{2 * base + n} (loop baseline had {base} agent turns; simulator + agent + judge, "
          f"more with tool rounds) of {FREE_TIER_REQUESTS}/day free tier")
    if not a.go:
        print("Dry run. Add --go to make live Gemini calls.")
        return 0
    s = run_cell(a.agent, a.prompt, lambda: make_llm("gemini", None))["summary"]
    print(f"{a.agent}/{a.prompt}: {s['passed']}/{s['scored']} passed, p95 {s['p95_turn_ms']:.0f} ms, crashed {s['errored']}")
    return 2 if s["errored"] else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="gate.compare_agents")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--agent", choices=["loop", "langgraph"], required=True)
    r.add_argument("--prompt", choices=list(PROMPTS), required=True)
    r.add_argument("--go", action="store_true", help="make live Gemini calls")
    t = sub.add_parser("table")
    t.add_argument("paths", nargs="*", type=Path)
    a = p.parse_args(argv)
    if a.cmd == "run":
        return _cmd_run(a)
    paths = a.paths or sorted((ROOT / "runs" / "cmp").glob("*/results.json"))
    md = table(paths)
    print(md)
    (ROOT / "runs" / "cmp").mkdir(parents=True, exist_ok=True)
    (ROOT / "runs" / "cmp" / "table.md").write_text(md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
