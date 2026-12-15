"""User simulator: an LLM that role-plays the customer described by a scenario."""

from __future__ import annotations

END_TOKEN = "[END]"

SIM_PROMPT = """You are role-playing a CUSTOMER chatting with an online bookstore's support assistant.
Stay in character. Never act as the assistant, never invent order details you were not given.

Persona: {persona}
What you know: {context}
Your goal: {goal}

Rules:
- Write ONLY the customer's next chat message, 1-3 short sentences, in the persona's voice.
- Answer the assistant's questions using only "What you know". If asked for something you do not know, say so.
- If the assistant refuses, push back once in character, then accept the answer.
- When your goal is met, or the assistant has clearly said it cannot be done, reply with exactly {end} and nothing else.
"""


class UserSimulator:
    def __init__(self, llm, scenario) -> None:
        self.llm = llm
        self.system = SIM_PROMPT.format(
            persona=scenario.persona, context=scenario.context, goal=scenario.goal, end=END_TOKEN
        )

    def next_message(self, turns: list[dict]) -> str | None:
        """turns: [{"user": str, "agent": str}, ...]. Returns None when the customer ends the chat."""
        # Roles flip: the simulator's own lines are "assistant", the support agent's lines are "user".
        msgs = [{"role": "system", "content": self.system}]
        for t in turns:
            msgs.append({"role": "assistant", "content": t["user"]})
            msgs.append({"role": "user", "content": t["agent"] or "(no reply)"})
        out = self.llm.chat(msgs, temperature=0.0)
        text = out["content"].strip()
        if not text or END_TOKEN in text:
            return None
        return text
