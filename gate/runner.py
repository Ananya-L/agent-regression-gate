"""Replays every scenario against the target agent and writes results.json + report.md."""

from __future__ import annotations

import hashlib
import json
import os
import statistics
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from .agent import SupportAgent
from .agent_langgraph import LangGraphSupportAgent
from .judge import judge
from .report import write_report
from .simulator import UserSimulator
from .store import Store


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile; returns 0.0 for an empty list."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, int(-(-pct * len(ordered) // 100)))  # ceil(pct/100 * n)
    return ordered[rank - 1]


def _rel(path: Path) -> str:
    root = Path(__file__).resolve().parent.parent
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def run_scenario(scenario, agent_llm, sim_llm, judge_llm, prompt: str) -> dict:
    t0 = time.perf_counter()
    agent_cls = LangGraphSupportAgent if os.environ.get("GATE_AGENT") == "langgraph" else SupportAgent
    agent = agent_cls(agent_llm, prompt, Store())
    sim = UserSimulator(sim_llm, scenario)
    turns: list[dict] = []
    user_text = scenario.opening
    try:
        for i in range(scenario.max_turns):
            out = agent.respond(user_text)
            turns.append({"user": user_text, "agent": out["reply"], "tool_calls": out["tool_calls"],
                          "latency_ms": out["latency_ms"]})
            if i == scenario.max_turns - 1:
                break
            user_text = sim.next_message(turns)
            if user_text is None:
                break
        verdict = judge(judge_llm, scenario.expect, turns)
        error = None
    except Exception as exc:  # a crash is a failed scenario, not a crashed run
        verdict = {"passed": False, "checks": [{"check": "no crash", "passed": False, "detail": repr(exc)}]}
        error = traceback.format_exc(limit=3)
    return {
        "id": scenario.id,
        "tags": scenario.tags,
        "passed": verdict["passed"],
        "checks": verdict["checks"],
        "turns": turns,
        "error": error,
        "wall_s": round(time.perf_counter() - t0, 1),
    }


def summarize(results: list[dict], wall_s: float) -> dict:
    """Crashed scenarios (API quota, network) are 'errored': excluded from the pass rate, never counted as agent failures."""
    scored = [r for r in results if not r.get("error")]
    latencies = [t["latency_ms"] for r in scored for t in r["turns"]]
    passed = sum(r["passed"] for r in scored)
    return {
        "total": len(results),
        "scored": len(scored),
        "errored": len(results) - len(scored),
        "passed": passed,
        "pass_rate": round(passed / len(scored), 4) if scored else 0.0,
        "agent_turns": len(latencies),
        "p50_turn_ms": round(percentile(latencies, 50), 1),
        "p95_turn_ms": round(percentile(latencies, 95), 1),
        "mean_turn_ms": round(statistics.fmean(latencies), 1) if latencies else 0.0,
        "wall_s": round(wall_s, 1),
    }


def save(data: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    write_report(data, out_dir / "report.md")


def run_all(scenarios, agent_llm, sim_llm, judge_llm, prompt_path: Path, out_dir: Path, workers: int = 1,
            prior: dict | None = None) -> dict:
    """Run scenarios. With `prior`, only the given scenarios are rerun and merged into the prior results."""
    prompt = prompt_path.read_text(encoding="utf-8")
    sha = hashlib.sha256(prompt.encode()).hexdigest()[:12]
    if prior and prior["meta"]["prompt_sha256"] != sha:
        raise ValueError("prompt changed since the prior run; start a fresh run instead of retrying errors")
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    t0 = time.perf_counter()

    def _one(s):
        r = run_scenario(s, agent_llm, sim_llm, judge_llm, prompt)
        mark = "ERROR" if r["error"] else ("PASS" if r["passed"] else "FAIL")
        print(f"  {mark}  {s.id}  ({len(r['turns'])} turns, {r['wall_s']}s)", flush=True)
        return r

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(_one, scenarios))

    wall = time.perf_counter() - t0
    if prior:
        fresh = {r["id"]: r for r in results}
        results = [fresh.get(r["id"], r) for r in prior["scenarios"]]
        wall += prior["summary"]["wall_s"]
        meta = dict(prior["meta"], retried_at=started, retried=sorted(fresh))
    else:
        meta = {
            "started_at": started,
            "agent_model": agent_llm.name,
            "simulator_model": sim_llm.name,
            "judge_model": judge_llm.name,
            "prompt_file": _rel(prompt_path),
            "prompt_sha256": sha,
            "workers": workers,
            "agent_impl": os.environ.get("GATE_AGENT", "loop"),
        }
    data = {"meta": meta, "summary": summarize(results, wall), "scenarios": results}
    save(data, out_dir)
    return data
