"""LangGraph version of the support agent. Same respond() contract as gate/agent.py.

Walkthrough (read this before an interview):

    START -> model --(assistant message has tool_calls)--> tools --(rounds <= 5)--> model
                \\--(no tool_calls: final reply)--> END      \\--(rounds > 5)--> END (fallback reply)

State (AgentState) is the only thing nodes share. A node returns just the keys it changes; LangGraph
merges them in (no reducers here, so each key is overwritten, which is why nodes copy lists before adding).

* model node : one LLM call over the full history. Appends the assistant message. If it has no tool calls
               the text is the final reply. Adds the call's latency to model_ms, bumps rounds.
* tools node : runs every tool call in the last assistant message against the Store, appends one tool
               message per call, records {name, args, result}, times the Store calls into tool_ms.
               After the 6th model round it sets the same fallback reply the loop agent uses.
* _route     : one function on both conditional edges. Looks at the last message:
               assistant without tool_calls -> END; assistant with tool_calls -> "tools";
               tool message -> "model" unless rounds > MAX_TOOL_ROUNDS, then END.
* round limit: the loop agent allows 6 model calls (range(MAX_TOOL_ROUNDS + 1)). Here `rounds` counts model
               calls and _route stops after the 6th. The recursion_limit in respond() is only a backstop
               (2 steps per round + margin); the real limit is the counter, so both agents behave the same.

Not built (optional later): an `approve` node using langgraph.types.interrupt before cancel_order/start_return.
"""

from __future__ import annotations

import json
import time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .store import TODAY, TOOL_SPECS, Store

MAX_TOOL_ROUNDS = 5
FALLBACK_REPLY = "(agent hit the tool-round limit without replying)"


class AgentState(TypedDict):
    history: list[dict]      # same message dicts as agent.py
    calls_made: list[dict]   # {"name", "args", "result"} per tool call this turn
    model_ms: float
    tool_ms: float
    rounds: int              # model calls so far this turn
    reply: str


class LangGraphSupportAgent:
    def __init__(self, llm, system_prompt: str, store: Store) -> None:
        self.llm = llm
        self.store = store
        prompt = system_prompt.replace("{today}", TODAY.isoformat())
        self.history: list[dict] = [{"role": "system", "content": prompt}]
        self.graph = self._build()

    def _model_node(self, s: AgentState) -> dict:
        out = self.llm.chat(s["history"], tools=TOOL_SPECS)
        msg = {"role": "assistant", "content": out["content"], "tool_calls": out["tool_calls"], "raw": out["raw"]}
        return {"history": s["history"] + [msg], "model_ms": s["model_ms"] + out["latency_ms"],
                "rounds": s["rounds"] + 1, "reply": "" if out["tool_calls"] else out["content"].strip()}

    def _tools_node(self, s: AgentState) -> dict:
        history, calls, tool_ms = list(s["history"]), list(s["calls_made"]), s["tool_ms"]
        for call in history[-1]["tool_calls"]:
            t0 = time.perf_counter()
            result = self.store.call(call["name"], call["args"])
            tool_ms += (time.perf_counter() - t0) * 1000
            calls.append({"name": call["name"], "args": call["args"], "result": result})
            history.append({"role": "tool", "name": call["name"], "content": json.dumps(result)})
        return {"history": history, "calls_made": calls, "tool_ms": tool_ms,
                "reply": FALLBACK_REPLY if s["rounds"] > MAX_TOOL_ROUNDS else ""}

    def _route(self, s: AgentState) -> str:
        last = s["history"][-1]
        if last["role"] == "tool":
            return END if s["rounds"] > MAX_TOOL_ROUNDS else "model"
        return "tools" if last["tool_calls"] else END

    def _build(self):
        g = StateGraph(AgentState)
        g.add_node("model", self._model_node)
        g.add_node("tools", self._tools_node)
        g.add_edge(START, "model")
        g.add_conditional_edges("model", self._route, ["tools", END])
        g.add_conditional_edges("tools", self._route, ["model", END])
        return g.compile()

    def respond(self, user_text: str) -> dict:
        self.history.append({"role": "user", "content": user_text})
        init: AgentState = {"history": self.history, "calls_made": [], "model_ms": 0.0, "tool_ms": 0.0,
                            "rounds": 0, "reply": ""}
        out = self.graph.invoke(init, {"recursion_limit": 2 * (MAX_TOOL_ROUNDS + 1) + 2})
        self.history = out["history"]
        return {"reply": out["reply"], "tool_calls": out["calls_made"],
                "latency_ms": round(out["model_ms"] + out["tool_ms"], 1)}
