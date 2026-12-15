"""YAML scenario loading and validation."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

REQUIRED_KEYS = {"id", "persona", "context", "goal", "opening", "expect"}
EXPECT_KEYS = {"required_tool_calls", "forbidden_tool_calls", "required_facts", "forbidden_phrases", "rubric"}


@dataclass
class Scenario:
    id: str
    persona: str
    context: str
    goal: str
    opening: str
    expect: dict
    max_turns: int = 6
    tags: list[str] = field(default_factory=list)
    path: str = ""


def _norm_calls(calls) -> list[dict]:
    out = []
    for c in calls or []:
        if isinstance(c, str):
            out.append({"name": c, "args": {}})
        else:
            out.append({"name": c["name"], "args": c.get("args") or {}})
    return out


def load_scenario(path: Path) -> Scenario:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    missing = REQUIRED_KEYS - set(data)
    if missing:
        raise ValueError(f"{path}: missing keys {sorted(missing)}")
    unknown = set(data["expect"]) - EXPECT_KEYS
    if unknown:
        raise ValueError(f"{path}: unknown expect keys {sorted(unknown)}")
    expect = dict(data["expect"])
    expect["required_tool_calls"] = _norm_calls(expect.get("required_tool_calls"))
    expect["forbidden_tool_calls"] = _norm_calls(expect.get("forbidden_tool_calls"))
    expect.setdefault("required_facts", [])
    expect.setdefault("forbidden_phrases", [])
    return Scenario(
        id=data["id"],
        persona=data["persona"].strip(),
        context=data["context"].strip(),
        goal=data["goal"].strip(),
        opening=data["opening"].strip(),
        expect=expect,
        max_turns=int(data.get("max_turns", 6)),
        tags=list(data.get("tags", [])),
        path=str(path),
    )


def load_scenarios(directory: Path, only: list[str] | None = None) -> list[Scenario]:
    scenarios = [load_scenario(p) for p in sorted(directory.glob("*.yaml"))]
    ids = [s.id for s in scenarios]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"duplicate scenario ids: {sorted(dupes)}")
    if only:
        scenarios = [s for s in scenarios if s.id in only]
    return scenarios
