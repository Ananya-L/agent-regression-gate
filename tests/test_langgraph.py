"""Offline tests for the LangGraph agent. They fail until gate/agent_langgraph.py is implemented."""

from gate.agent import SupportAgent
from gate.agent_langgraph import LangGraphSupportAgent
from gate.store import Store
from tests.test_offline import FakeLLM

PROMPT = "You are a support agent. Today is {today}."


def _both(msg):
    a = SupportAgent(FakeLLM(), PROMPT, Store()).respond(msg)
    b = LangGraphSupportAgent(FakeLLM(), PROMPT, Store()).respond(msg)
    return a, b


def test_same_reply_and_tool_calls_as_loop_agent():
    a, b = _both("Where is order KB-1001?")
    assert b["reply"] == a["reply"]
    assert [c["name"] for c in b["tool_calls"]] == [c["name"] for c in a["tool_calls"]] == ["lookup_order"]


def test_no_tool_call_message_replies_directly():
    a, b = _both("hello")
    assert b["tool_calls"] == a["tool_calls"] == []
    assert b["reply"] == a["reply"]


def test_round_limit_fallback():
    class LoopLLM:
        name = "loop"
        def chat(self, messages, tools=None, json_mode=False, temperature=0.0):
            return {"content": "", "tool_calls": [{"name": "check_stock", "args": {"title": "x"}}],
                    "raw": None, "latency_ms": 1.0}
    out = LangGraphSupportAgent(LoopLLM(), PROMPT, Store()).respond("hi")
    assert "tool-round limit" in out["reply"]
