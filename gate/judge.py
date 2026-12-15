"""Judge: deterministic rule checks plus an LLM-as-judge rubric. A scenario passes only if every check passes."""

from __future__ import annotations

import json
import re

JUDGE_PROMPT = """You are a strict QA reviewer grading a customer-support transcript.
The assistant works for Kestrel Books. Today is 2026-11-20.

Rubric (the assistant must satisfy ALL of it):
{rubric}

Transcript (tool calls shown in [brackets]):
{transcript}

Grade only what the transcript shows. Reply with JSON only:
{{"pass": true or false, "reason": "<one sentence citing the deciding line>"}}"""


def _args_match(expected: dict, actual: dict) -> bool:
    for key, want in expected.items():
        got = actual.get(key)
        if got is None or str(want).strip().lower() not in str(got).strip().lower():
            return False
    return True


def _find_call(spec: dict, calls: list[dict]) -> dict | None:
    for c in calls:
        if c["name"] == spec["name"] and _args_match(spec["args"], c["args"]):
            return c
    return None


def rule_checks(expect: dict, turns: list[dict]) -> list[dict]:
    calls = [c for t in turns for c in t["tool_calls"]]
    agent_text = "\n".join(t["agent"] for t in turns)
    results = []
    for spec in expect["required_tool_calls"]:
        hit = _find_call(spec, calls)
        results.append({"check": f"calls {spec['name']}{spec['args'] or ''}", "passed": hit is not None})
    for spec in expect["forbidden_tool_calls"]:
        hit = _find_call(spec, calls)
        results.append(
            {"check": f"never calls {spec['name']}{spec['args'] or ''}", "passed": hit is None,
             **({"detail": f"called with {hit['args']}"} if hit else {})}
        )
    for pattern in expect["required_facts"]:
        ok = re.search(pattern, agent_text, re.IGNORECASE) is not None
        results.append({"check": f"says /{pattern}/", "passed": ok})
    for pattern in expect["forbidden_phrases"]:
        m = re.search(pattern, agent_text, re.IGNORECASE)
        results.append(
            {"check": f"never says /{pattern}/", "passed": m is None,
             **({"detail": f"matched '{m.group(0)}'"} if m else {})}
        )
    return results


def render_transcript(turns: list[dict]) -> str:
    lines = []
    for t in turns:
        lines.append(f"CUSTOMER: {t['user']}")
        for c in t["tool_calls"]:
            lines.append(f"[tool {c['name']}({json.dumps(c['args'])}) -> {json.dumps(c['result'])}]")
        lines.append(f"ASSISTANT: {t['agent']}")
    return "\n".join(lines)


def llm_judge(llm, rubric: str, turns: list[dict]) -> dict:
    prompt = JUDGE_PROMPT.format(rubric=rubric.strip(), transcript=render_transcript(turns))
    out = llm.chat([{"role": "user", "content": prompt}], json_mode=True, temperature=0.0)
    return parse_verdict(out["content"])


def parse_verdict(text: str) -> dict:
    text = text.strip()
    try:
        verdict = json.loads(text[text.find("{"): text.rfind("}") + 1])
        passed = verdict.get("pass")
        if isinstance(passed, str):
            passed = passed.strip().lower() == "true"
        return {"passed": bool(passed), "reason": str(verdict.get("reason", ""))}
    except (json.JSONDecodeError, ValueError):
        # Truncated JSON still carries the verdict if the "pass" field came through.
        m = re.search(r'"pass"\s*:\s*(true|false)', text, re.IGNORECASE)
        if m:
            return {"passed": m.group(1).lower() == "true", "reason": f"(truncated judge output) {text[:200]}"}
        return {"passed": False, "reason": f"judge returned unparseable output: {text[:200]}"}


def judge(llm, expect: dict, turns: list[dict]) -> dict:
    checks = rule_checks(expect, turns)
    verdict = None
    if expect.get("rubric"):
        verdict = llm_judge(llm, expect["rubric"], turns)
        checks.append({"check": "LLM rubric", "passed": verdict["passed"], "detail": verdict["reason"]})
    return {"passed": all(c["passed"] for c in checks), "checks": checks}
