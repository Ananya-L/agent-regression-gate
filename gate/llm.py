"""Thin LLM backends with one neutral message format.

Neutral message: {"role": "system"|"user"|"assistant"|"tool", "content": str,
                  "tool_calls": [{"name", "args"}] (assistant only),
                  "name": str (tool only), "raw": provider object (assistant only)}
chat() returns {"content": str, "tool_calls": [...], "raw": ..., "latency_ms": float}.
latency_ms covers only the successful attempt, so rate-limit back-off sleeps do
not inflate the turn latency numbers.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request


class LLMError(RuntimeError):
    pass


class OllamaLLM:
    def __init__(self, model: str, host: str | None = None, seed: int = 7) -> None:
        self.model = model
        self.host = (host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")).rstrip("/")
        if not self.host.startswith("http"):
            self.host = "http://" + self.host
        self.seed = seed
        self.name = f"ollama:{model}"

    def _to_wire(self, messages: list[dict]) -> list[dict]:
        out = []
        for m in messages:
            if m["role"] == "assistant":
                wm = {"role": "assistant", "content": m.get("content") or ""}
                if m.get("tool_calls"):
                    wm["tool_calls"] = [
                        {"function": {"name": c["name"], "arguments": c["args"]}} for c in m["tool_calls"]
                    ]
                out.append(wm)
            elif m["role"] == "tool":
                out.append({"role": "tool", "content": m["content"], "tool_name": m["name"]})
            else:
                out.append({"role": m["role"], "content": m["content"]})
        return out

    def chat(self, messages, tools=None, json_mode=False, temperature=0.0):
        body = {
            "model": self.model,
            "messages": self._to_wire(messages),
            "stream": False,
            "options": {"temperature": temperature, "seed": self.seed, "num_ctx": 8192},
        }
        if tools:
            body["tools"] = [{"type": "function", "function": t} for t in tools]
        if json_mode:
            body["format"] = "json"
        req = urllib.request.Request(
            f"{self.host}/api/chat",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                data = json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            raise LLMError(f"ollama HTTP {exc.code}: {exc.read()[:300]!r}") from exc
        except urllib.error.URLError as exc:
            raise LLMError(f"cannot reach ollama at {self.host}: {exc}") from exc
        latency = (time.perf_counter() - t0) * 1000
        msg = data.get("message", {})
        calls = []
        for c in msg.get("tool_calls") or []:
            fn = c.get("function", {})
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            calls.append({"name": fn.get("name", ""), "args": args})
        return {"content": msg.get("content") or "", "tool_calls": calls, "raw": None, "latency_ms": latency}


_TRANSIENT_NAMES = {"ConnectError", "ConnectTimeout", "ReadTimeout", "ReadError", "RemoteProtocolError", "PoolTimeout"}


def _is_transient(exc: Exception) -> bool:
    return isinstance(exc, (OSError, TimeoutError)) or type(exc).__name__ in _TRANSIENT_NAMES


class GeminiLLM:
    """Gemini via the google-genai SDK. Reads the key from GEMINI_API_KEY or GOOGLE_API_KEY."""

    RETRY_CODES = {429, 500, 503}

    def __init__(self, model: str, max_retries: int = 8) -> None:
        from google import genai  # imported lazily so the Ollama path needs no Google deps

        key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise LLMError("set GEMINI_API_KEY (or GOOGLE_API_KEY) to use the gemini backend")
        self.client = genai.Client(api_key=key)
        self.model = model
        self.max_retries = max_retries
        self.name = f"gemini:{model}"

    def _contents(self, messages):
        from google.genai import types

        system = None
        contents = []
        for m in messages:
            role = m["role"]
            if role == "system":
                system = m["content"]
            elif role == "user":
                contents.append(types.Content(role="user", parts=[types.Part(text=m["content"])]))
            elif role == "assistant":
                if m.get("raw") is not None:
                    contents.append(m["raw"])  # keeps thought signatures intact
                else:
                    parts = []
                    if m.get("content"):
                        parts.append(types.Part(text=m["content"]))
                    for c in m.get("tool_calls") or []:
                        parts.append(types.Part(function_call=types.FunctionCall(name=c["name"], args=c["args"])))
                    contents.append(types.Content(role="model", parts=parts))
            elif role == "tool":
                contents.append(
                    types.Content(
                        role="user",
                        parts=[types.Part.from_function_response(name=m["name"], response={"result": json.loads(m["content"])})],
                    )
                )
        return system, contents

    def chat(self, messages, tools=None, json_mode=False, temperature=0.0):
        from google.genai import errors, types

        system, contents = self._contents(messages)
        cfg = {"temperature": temperature, "system_instruction": system}
        if tools:
            cfg["tools"] = [
                types.Tool(
                    function_declarations=[
                        types.FunctionDeclaration(
                            name=t["name"], description=t["description"], parameters_json_schema=t["parameters"]
                        )
                        for t in tools
                    ]
                )
            ]
            cfg["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(disable=True)
        if json_mode:
            cfg["response_mime_type"] = "application/json"
        config = types.GenerateContentConfig(**cfg)

        delay = 4.0
        for attempt in range(self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                resp = self.client.models.generate_content(model=self.model, contents=contents, config=config)
                latency = (time.perf_counter() - t0) * 1000
                break
            except errors.APIError as exc:
                daily_quota = exc.code == 429 and "per day" in str(exc.message)
                if exc.code in self.RETRY_CODES and not daily_quota and attempt < self.max_retries:
                    time.sleep(delay)
                    delay = min(delay * 2, 60)
                    continue
                raise LLMError(f"gemini {exc.code}: {exc.message}") from exc
            except Exception as exc:  # DNS / connection drops; the SDK's transport class varies by version
                if _is_transient(exc) and attempt < self.max_retries:
                    time.sleep(delay)
                    delay = min(delay * 2, 60)
                    continue
                raise

        cand = resp.candidates[0] if resp.candidates else None
        content = cand.content if cand and cand.content else types.Content(role="model", parts=[])
        text, calls = [], []
        for p in content.parts or []:
            if p.function_call:
                calls.append({"name": p.function_call.name, "args": dict(p.function_call.args or {})})
            elif p.text and not p.thought:
                text.append(p.text)
        return {"content": "".join(text), "tool_calls": calls, "raw": content, "latency_ms": latency}


def make_llm(backend: str, model: str | None):
    if backend == "ollama":
        return OllamaLLM(model or os.environ.get("GATE_OLLAMA_MODEL", "qwen2.5:3b"))
    if backend == "gemini":
        return GeminiLLM(model or os.environ.get("GATE_GEMINI_MODEL", "gemini-3.5-flash-lite"))
    raise ValueError(f"unknown backend {backend}")
