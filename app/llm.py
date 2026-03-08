import json
import os
import time
from typing import Any

from openai import OpenAI
from dotenv import load_dotenv

from app.logger import get_logger

logger = get_logger("llm")
load_dotenv()


class LLMError(Exception):
    pass


class LLMClient:
    def __init__(self) -> None:
        self.model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        self.api_key = os.getenv("OPENAI_API_KEY")
        self.client = OpenAI(api_key=self.api_key) if self.api_key else None

    def _refresh_client_from_env(self) -> None:
        model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        api_key = os.getenv("OPENAI_API_KEY")
        if api_key != self.api_key or model != self.model:
            self.api_key = api_key
            self.model = model
            self.client = OpenAI(api_key=self.api_key) if self.api_key else None

    def chat_json(self, system_prompt: str, user_text: str, retries: int = 2) -> dict[str, Any]:
        text = self._chat_text(system_prompt, user_text, retries=retries)
        return self._parse_json(text)

    def _chat_text(self, system_prompt: str, user_text: str, retries: int = 2) -> str:
        self._refresh_client_from_env()
        if not self.client:
            raise LLMError("OPENAI_API_KEY missing")

        last_err: Exception | None = None
        for attempt in range(retries + 1):
            try:
                response = self.client.responses.create(
                    model=self.model,
                    input=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_text},
                    ],
                )
                return response.output_text.strip()
            except Exception as exc:
                last_err = exc
                logger.warning(
                    "llm_call_failed",
                    extra={"extra_json": {"attempt": attempt + 1, "error": str(exc)}},
                )
                if attempt < retries:
                    time.sleep(0.5 * (attempt + 1))

        raise LLMError(f"LLM call failed after retries: {last_err}")

    def generate_postcards(self, prompt: str, retries: int = 2) -> list[str]:
        system = (
            "Generate 3 distinct digital postcard messages based on the user prompt. "
            "Return strict JSON: {\"suggestions\": [\"...\", \"...\", \"...\"]}."
        )
        try:
            payload = self.chat_json(system, prompt, retries=retries)
            suggestions = payload.get("suggestions", [])
            if isinstance(suggestions, list) and len(suggestions) >= 3:
                return [str(s).strip() for s in suggestions[:3]]
        except LLMError:
            pass
        return self._heuristic_generation(prompt)

    def refine_postcard(self, selected_text: str, edit_prompt: str, retries: int = 2) -> str:
        system = (
            "You are editing a digital postcard message. Keep it concise and natural. "
            "Return only the edited postcard text."
        )
        merged = f"Current message:\n{selected_text}\n\nEdit request:\n{edit_prompt}"
        try:
            return self._chat_text(system, merged, retries=retries)
        except LLMError:
            return self._heuristic_refine(selected_text, edit_prompt)

    def classify_support_ticket(self, prompt: str, text: str, retries: int = 2) -> dict[str, Any]:
        try:
            result = self.chat_json(prompt, text, retries=retries)
            return result
        except LLMError:
            return self._heuristic_support_classification(text)

    def rewrite(self, text: str, retries: int = 2) -> str:
        prompt = (
            "Rewrite the following postcard message into a friendly, professional, concise version. "
            "Do not include insults or threats. Output only rewritten text."
        )
        try:
            return self._chat_text(prompt, text, retries=retries)
        except LLMError:
            return self._heuristic_rewrite(text)

    def _parse_json(self, text: str) -> dict[str, Any]:
        candidate = text.strip()
        if candidate.startswith("```"):
            candidate = candidate.strip("`")
            if candidate.startswith("json"):
                candidate = candidate[4:].strip()
        try:
            return json.loads(candidate)
        except json.JSONDecodeError as exc:
            raise LLMError(f"Invalid JSON from model: {exc}")

    def _heuristic_generation(self, prompt: str) -> list[str]:
        base = prompt.strip().rstrip(".")
        if not base:
            base = "Greetings from our digital postcard studio"
        return [
            f"Thinking of you today. {base}. Sending warm wishes and positive energy.",
            f"A little note for you: {base}. Hope your day is bright and peaceful.",
            f"From afar, with care: {base}. Wishing you joy, gratitude, and momentum.",
        ]

    def _heuristic_refine(self, selected_text: str, edit_prompt: str) -> str:
        return f"{selected_text} ({edit_prompt.strip()})"

    def _heuristic_moderation(self, text: str) -> dict[str, Any]:
        low = text.lower()
        bad_words = ["worst", "hate", "idiot", "stupid", "dumb", "fool"]
        matches = [w for w in bad_words if w in low]

        toxicity = min(10, len(matches) * 3)
        tone = "offensive" if toxicity > 5 else "neutral"
        safe = toxicity <= 5

        return {
            "safe": safe,
            "toxicity": toxicity,
            "tone": tone,
            "reason": "heuristic_fallback",
        }

    def _heuristic_support_classification(self, text: str) -> dict[str, Any]:
        low = text.lower()
        category = "billing" if any(w in low for w in ["refund", "charge", "payment"]) else "delivery"
        if any(w in low for w in ["design", "typo", "image", "template"]):
            category = "design"

        urgency = "high" if any(w in low for w in ["angry", "urgent", "immediately", "asap"]) else "medium"
        sentiment = "negative" if any(w in low for w in ["bad", "worst", "angry", "upset"]) else "neutral"
        refund_requested = "refund" in low

        return {
            "issue_type": category,
            "urgency": urgency,
            "sentiment": sentiment,
            "confidence": 0.62,
            "extracted_order_id": None,
            "refund_requested": refund_requested,
            "reason": "heuristic_fallback",
        }

    def _heuristic_rewrite(self, text: str) -> str:
        return (
            "Wishing you continued success and appreciation for your leadership. "
            "Thank you for your support."
        )


llm_client = LLMClient()
