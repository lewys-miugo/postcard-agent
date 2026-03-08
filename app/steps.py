import json
import re
import time
from datetime import UTC, datetime
from typing import Any

from app.db import save_approved
from app.llm import LLMError, llm_client
from app.logger import get_logger

logger = get_logger("steps")

BANNED_WORDS = {"kill", "hate", "idiot", "stupid", "moron"}
ORDER_CODE_RE = re.compile(r"^ORD-\d{5}$")


def _log_agent(ctx: dict[str, Any], step: str, payload: dict[str, Any]) -> None:
    ctx.setdefault("agent_logs", []).append(
        {
            "step": step,
            "detail_json": json.dumps(
                {
                    "timestamp": datetime.now(UTC).isoformat(),
                    **payload,
                }
            ),
        }
    )


def _contains_banned_words(text: str) -> bool:
    low = text.lower()
    return any(word in low for word in BANNED_WORDS)


# Postcard QA steps

def moderate_input(ctx: dict[str, Any], step_cfg: dict[str, Any]) -> dict[str, Any]:
    prompt = step_cfg["prompt"]
    text = ctx["message"]

    try:
        moderation = llm_client.chat_json(prompt, text, retries=step_cfg.get("retries", 2))
        ctx["moderation"] = moderation
        ctx["fallback_used"] = False
    except LLMError:
        moderation = llm_client._heuristic_moderation(text)
        ctx["moderation"] = moderation
        ctx["fallback_used"] = True

    return ctx


def validate_rules(ctx: dict[str, Any], step_cfg: dict[str, Any]) -> dict[str, Any]:
    text = ctx["message"]
    moderation = ctx.get("moderation", {})

    if len(text) > step_cfg.get("max_length", 300):
        ctx["status"] = "rejected"
        ctx["action"] = "reject_length"
        return ctx

    if _contains_banned_words(text):
        ctx["status"] = "rejected"
        ctx["action"] = "reject_banned_words"
        return ctx

    tox = int(moderation.get("toxicity", 10))
    ctx["needs_rewrite"] = tox > step_cfg.get("toxicity_rewrite_threshold", 5)
    return ctx


def rewrite_if_needed(ctx: dict[str, Any], step_cfg: dict[str, Any]) -> dict[str, Any]:
    if not ctx.get("needs_rewrite", False):
        ctx["final_message"] = ctx["message"]
        return ctx

    text = ctx["message"]
    rewritten = llm_client.rewrite(text, retries=step_cfg.get("retries", 2))
    ctx["final_message"] = rewritten
    return ctx


def verify_output(ctx: dict[str, Any], step_cfg: dict[str, Any]) -> dict[str, Any]:
    text = ctx.get("final_message") or ctx["message"]
    prompt = step_cfg["prompt"]

    try:
        verification = llm_client.chat_json(prompt, text, retries=step_cfg.get("retries", 1))
    except LLMError:
        verification = llm_client._heuristic_moderation(text)
        ctx["fallback_used"] = True

    safe = bool(verification.get("safe", False))
    toxicity = int(verification.get("toxicity", 10))

    if not safe or toxicity > step_cfg.get("max_verified_toxicity", 5):
        ctx["status"] = "rejected"
        ctx["verification_passed"] = False
        ctx["action"] = "reject_verification_gate"
        return ctx

    ctx["verification_passed"] = True
    return ctx


def persist_approved(ctx: dict[str, Any], step_cfg: dict[str, Any]) -> dict[str, Any]:
    final_message = ctx.get("final_message") or ctx["message"]
    moderation_json = json.dumps(ctx.get("moderation", {}))

    record_id = save_approved(
        original_message=ctx["message"],
        final_message=final_message,
        moderation_json=moderation_json,
    )

    logger.info("saved_postcard", extra={"extra_json": {"record_id": record_id}})

    ctx["status"] = "approved"
    ctx["action"] = "stored_in_db"
    return ctx


# Support triage steps

def classify_ticket(ctx: dict[str, Any], step_cfg: dict[str, Any]) -> dict[str, Any]:
    payload = f"Ticket:\n{ctx['message']}\nOrder:{ctx['order_code']}"
    result = llm_client.classify_support_ticket(
        prompt=step_cfg["prompt"],
        text=payload,
        retries=step_cfg.get("retries", 2),
    )
    ctx["triage"] = result
    _log_agent(ctx, "classify_ticket", {"triage": result})
    return ctx


def validate_triage(ctx: dict[str, Any], step_cfg: dict[str, Any]) -> dict[str, Any]:
    triage = ctx.get("triage", {})
    issue_type = str(triage.get("issue_type", "")).strip().lower()
    urgency = str(triage.get("urgency", "")).strip().lower()
    confidence = float(triage.get("confidence", 0.0))

    allowed_categories = set(step_cfg.get("allowed_categories", ["billing", "delivery", "design"]))
    allowed_urgency = {"low", "medium", "high"}
    min_conf = float(step_cfg.get("min_confidence", 0.7))

    extracted = triage.get("extracted_order_id")
    if extracted and isinstance(extracted, str) and ORDER_CODE_RE.match(extracted):
        ctx["order_code"] = extracted

    valid_order = bool(ORDER_CODE_RE.match(ctx["order_code"]))
    valid_issue = issue_type in allowed_categories
    valid_urgency = urgency in allowed_urgency

    missing = not issue_type or not urgency or "sentiment" not in triage

    if not valid_order or missing or not valid_issue or not valid_urgency or confidence < min_conf:
        ctx["triage"] = {
            "issue_type": "human-review",
            "urgency": "high",
            "sentiment": triage.get("sentiment", "negative"),
            "confidence": confidence,
            "refund_requested": bool(triage.get("refund_requested", False)),
            "reason": "verification_gate_failed",
        }
        ctx["fallback_used"] = True

    _log_agent(
        ctx,
        "validate_triage",
        {
            "valid_order": valid_order,
            "final_issue": ctx["triage"]["issue_type"],
            "confidence": float(ctx["triage"].get("confidence", 0.0)),
            "fallback_used": bool(ctx.get("fallback_used", False)),
        },
    )
    return ctx


def route_ticket(ctx: dict[str, Any], step_cfg: dict[str, Any]) -> dict[str, Any]:
    triage = ctx["triage"]
    issue_type = triage["issue_type"]
    queue_map = step_cfg.get(
        "queue_map",
        {
            "billing": "billing",
            "delivery": "delivery",
            "design": "design",
            "human-review": "human-review",
        },
    )

    queue = queue_map.get(issue_type, "human-review")
    ctx["route_queue"] = queue
    _log_agent(ctx, "route_ticket", {"route_queue": queue, "issue_type": issue_type})
    return ctx


def _simulate_external_api(name: str, success_rate: float = 0.85) -> bool:
    # Deterministic enough for demo: fail first attempt if timestamp millisecond is odd.
    millis = int(time.time() * 1000)
    if (millis % 2) == 1 and success_rate < 0.95:
        return False
    return True


def perform_actions(ctx: dict[str, Any], step_cfg: dict[str, Any]) -> dict[str, Any]:
    retries = int(step_cfg.get("api_retries", 3))
    refund_policy_max_days = int(step_cfg.get("refund_policy_max_days", 14))

    ack_sent = False
    refund_triggered = False

    for attempt in range(1, retries + 1):
        if _simulate_external_api("ack", success_rate=0.95):
            ack_sent = True
            break
        time.sleep(0.2 * attempt)

    triage = ctx["triage"]
    wants_refund = bool(triage.get("refund_requested", False))

    if ctx["route_queue"] == "billing" and wants_refund:
        # Hypothetical rule: treat provided order age as 7 days in this demo.
        order_age_days = 7
        if order_age_days <= refund_policy_max_days:
            for attempt in range(1, retries + 1):
                if _simulate_external_api("refund", success_rate=0.8):
                    refund_triggered = True
                    break
                time.sleep(0.2 * attempt)

    if not ack_sent:
        ctx["route_queue"] = "human-review"
        ctx["status"] = "needs_manual_followup"
        next_action = "manual_ack_and_triage"
    elif ctx["route_queue"] == "human-review":
        ctx["status"] = "needs_manual_followup"
        next_action = "manual_triage"
    else:
        ctx["status"] = "triaged"
        next_action = "triggered_refund" if refund_triggered else "queued_for_agent"

    ctx["ack_sent"] = ack_sent
    ctx["refund_triggered"] = refund_triggered
    ctx["next_action"] = next_action

    _log_agent(
        ctx,
        "perform_actions",
        {
            "ack_sent": ack_sent,
            "refund_triggered": refund_triggered,
            "next_action": next_action,
            "status": ctx["status"],
        },
    )
    return ctx


STEP_REGISTRY = {
    "moderate_input": moderate_input,
    "validate_rules": validate_rules,
    "rewrite_if_needed": rewrite_if_needed,
    "verify_output": verify_output,
    "persist_approved": persist_approved,
    "classify_ticket": classify_ticket,
    "validate_triage": validate_triage,
    "route_ticket": route_ticket,
    "perform_actions": perform_actions,
}
