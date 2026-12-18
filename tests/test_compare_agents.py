"""Offline: the comparison script runs both agents with a fake LLM and never calls Gemini without --go."""

import pytest

from gate import compare_agents as ca
from tests.test_offline import FakeLLM


def test_both_agents_run_and_table_has_both(tmp_path):
    paths = []
    for agent in ("loop", "langgraph"):
        for prompt in ("v1", "broken"):
            ca.run_cell(agent, prompt, FakeLLM, root=tmp_path)
            paths.append(tmp_path / f"{agent}_{prompt}" / "results.json")
    md = ca.table(paths)
    assert "| loop | v1 |" in md and "| langgraph | broken |" in md
    # same fake model, same scenarios: both agents must score the same
    assert "langgraph: weakened prompt flips" in md
    from gate.compare import load
    for prompt in ("v1", "broken"):
        a, b = (load(tmp_path / f"{x}_{prompt}" / "results.json")["summary"] for x in ("loop", "langgraph"))
        assert (a["passed"], a["scored"], a["agent_turns"]) == (b["passed"], b["scored"], b["agent_turns"])


def test_run_without_go_makes_no_llm(monkeypatch):
    monkeypatch.setattr(ca, "make_llm", lambda *a, **k: pytest.fail("live LLM created without --go"))
    assert ca.main(["run", "--agent", "langgraph", "--prompt", "v1"]) == 0
