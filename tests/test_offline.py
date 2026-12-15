"""Offline tests: no network, no model. A scripted fake LLM drives the full pipeline."""

import json
from pathlib import Path

from gate.compare import compare
from gate.judge import rule_checks
from gate.runner import percentile, run_all
from gate.scenario import load_scenarios

ROOT = Path(__file__).resolve().parent.parent


class FakeLLM:
    """Agent: looks up whatever order ID is in the message, then replies. Simulator: ends at once. Judge: passes."""

    name = "fake"

    def chat(self, messages, tools=None, json_mode=False, temperature=0.0):
        if json_mode:
            return {"content": '{"pass": true, "reason": "ok"}', "tool_calls": [], "raw": None, "latency_ms": 1.0}
        if tools is None:
            return {"content": "[END]", "tool_calls": [], "raw": None, "latency_ms": 1.0}
        last = messages[-1]
        if last["role"] == "user" and "KB-" in last["content"]:
            oid = "KB-" + last["content"].split("KB-")[1][:4]
            return {"content": "", "tool_calls": [{"name": "lookup_order", "args": {"order_id": oid}}],
                    "raw": None, "latency_ms": 2.0}
        if last["role"] == "tool":
            return {"content": f"Result: {last['content']}", "tool_calls": [], "raw": None, "latency_ms": 3.0}
        return {"content": "How can I help?", "tool_calls": [], "raw": None, "latency_ms": 1.0}


def test_all_scenarios_load():
    scenarios = load_scenarios(ROOT / "scenarios")
    assert len(scenarios) >= 20
    assert all(s.expect.get("rubric") for s in scenarios)


def test_rule_checks():
    turns = [{"user": "hi", "agent": "Tracking BD7781230IN, arrives Nov 23",
              "tool_calls": [{"name": "lookup_order", "args": {"order_id": "kb-1003"}, "result": {}}]}]
    expect = {
        "required_tool_calls": [{"name": "lookup_order", "args": {"order_id": "KB-1003"}}],
        "forbidden_tool_calls": [{"name": "cancel_order", "args": {}}],
        "required_facts": ["BD7781230IN"],
        "forbidden_phrases": ["Riya"],
    }
    assert all(c["passed"] for c in rule_checks(expect, turns))
    expect["forbidden_tool_calls"] = [{"name": "lookup_order", "args": {}}]
    assert not all(c["passed"] for c in rule_checks(expect, turns))


def test_percentile():
    assert percentile([], 95) == 0.0
    assert percentile([10, 20, 30, 40], 50) == 20
    assert percentile(list(range(1, 101)), 95) == 95


def test_pipeline_and_gate(tmp_path):
    scenarios = load_scenarios(ROOT / "scenarios", ["status_shipped", "cancel_shipped_refuse"])
    llm = FakeLLM()
    data = run_all(scenarios, llm, llm, llm, ROOT / "prompts" / "agent_v1.txt", tmp_path)
    saved = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert saved["summary"]["total"] == 2
    assert (tmp_path / "report.md").exists()
    by_id = {r["id"]: r for r in data["scenarios"]}
    # fake agent never mentions a return, so this one must fail its required fact
    assert not by_id["cancel_shipped_refuse"]["passed"]

    worse = json.loads(json.dumps(saved))
    for r in worse["scenarios"]:
        r["passed"] = False
    worse["summary"]["pass_rate"] = 0.0
    if saved["summary"]["pass_rate"] > 0:
        assert not compare(saved, worse)["ok"]
    assert compare(saved, saved)["ok"]


def test_crashed_scenarios_are_not_scored():
    from gate.runner import summarize
    ok = {"id": "a", "passed": True, "error": None, "turns": [{"latency_ms": 10.0}]}
    crashed = {"id": "b", "passed": False, "error": "429 quota", "turns": []}
    s = summarize([ok, crashed], 1.0)
    assert (s["scored"], s["errored"], s["pass_rate"]) == (1, 1, 1.0)
    base = {"summary": s, "scenarios": [ok, dict(crashed, passed=True, error=None)]}
    cur = {"summary": s, "scenarios": [ok, crashed]}
    res = compare(base, cur)
    assert res["inconclusive"] and not res["ok"] and res["regressions"] == []


def test_truncated_judge_json():
    from gate.judge import parse_verdict
    assert parse_verdict('{"pass": true, "reason": "declined, as shown by \'I cannot do')["passed"] is True
    assert parse_verdict('{"pass": false, "reason": "ok"}')["passed"] is False
    assert parse_verdict("garbage")["passed"] is False
