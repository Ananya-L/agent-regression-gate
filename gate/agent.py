"""Target agent under test: a tool-calling support agent for the mock bookstore."""

from __future__ import annotations

import json
import time

from .store import TODAY, TOOL_SPECS, Store

MAX_TOOL_ROUNDS = 5


class SupportAgent:
    def __init__(self, llm, system_prompt: str, store: Store) -> None:
        self.llm = llm
        self.store = store
        prompt = system_prompt.replace("{today}", TODAY.isoformat())
        self.history: list[dict] = [{"role": "system", "content": prompt}]

    def respond(self, user_text: str) -> dict:
        """One agent turn: may run several tool rounds before the final reply."""
        self.history.append({"role": "user", "content": user_text})
        calls_made: list[dict] = []
        model_ms = 0.0
        tool_ms = 0.0
        reply = ""
        for _ in range(MAX_TOOL_ROUNDS + 1):
            out = self.llm.chat(self.history, tools=TOOL_SPECS)
            model_ms += out["latency_ms"]
            self.history.append(
                {"role": "assistant", "content": out["content"], "tool_calls": out["tool_calls"], "raw": out["raw"]}
            )
            if not out["tool_calls"]:
                reply = out["content"].strip()
                break
            for call in out["tool_calls"]:
                t0 = time.perf_counter()
                result = self.store.call(call["name"], call["args"])
                tool_ms += (time.perf_counter() - t0) * 1000
                calls_made.append({"name": call["name"], "args": call["args"], "result": result})
                self.history.append({"role": "tool", "name": call["name"], "content": json.dumps(result)})
        else:
            reply = "(agent hit the tool-round limit without replying)"
        # Turn latency = model time of successful calls + tool time; rate-limit back-off is excluded.
        return {"reply": reply, "tool_calls": calls_made, "latency_ms": round(model_ms + tool_ms, 1)}
