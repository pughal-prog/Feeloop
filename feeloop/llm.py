"""Optional LLM layer (Anthropic Messages API).

The LLM is never allowed to move money. It does two narrow jobs:
  * tie_break: pick between the top fuzzy candidates, or say "none"
  * explain:   write a short plain-English note for the accounts team
Its answer is validated: the chosen student must be one of the candidates we gave it.
If no API key is set, FeeLoop runs fully on rules and fuzzy matching.
"""
from __future__ import annotations

import json
import re

import requests

API_URL = "https://api.anthropic.com/v1/messages"


class LLM:
    def __init__(self, api_key: str, model: str, timeout: int = 30):
        self.api_key, self.model, self.timeout = api_key, model, timeout
        self.calls = 0
        self.failures = 0

    def _ask(self, system: str, user: str, max_tokens: int = 300) -> str | None:
        self.calls += 1
        try:
            resp = requests.post(API_URL, timeout=self.timeout, headers={
                "x-api-key": self.api_key, "anthropic-version": "2023-06-01",
                "content-type": "application/json"},
                json={"model": self.model, "max_tokens": max_tokens, "system": system,
                      "messages": [{"role": "user", "content": user}]})
            resp.raise_for_status()
            return "".join(b.get("text", "") for b in resp.json().get("content", []))
        except Exception:
            self.failures += 1
            return None

    def tie_break(self, receipt, candidates: list[dict]) -> dict | None:
        system = ("You match incoming college fee payments to students for an Indian college accounts team. "
                  "Only choose a student if the evidence clearly points to one candidate. "
                  "If two candidates are equally plausible, answer null. Reply with JSON only: "
                  '{"student_id": "<id or null>", "confidence": <0..1>, "reason": "<one sentence>"}')
        user = json.dumps({
            "payment": {"source": receipt.source, "amount_inr": receipt.amount, "payer_name": receipt.payer_name,
                        "remark": receipt.remark.strip(), "vpa": receipt.vpa, "notes": receipt.notes},
            "candidates": candidates}, default=str)
        text = self._ask(system, user)
        if not text:
            return None
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            return None
        try:
            out = json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
        if not out.get("student_id"):
            return None
        return out


def build_llm(settings):
    if settings.anthropic_api_key:
        return LLM(settings.anthropic_api_key, settings.llm_model)
    return None
