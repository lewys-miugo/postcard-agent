import base64
import json
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.db import (
    add_generation_log,
    add_ticket_logs,
    attach_generation_logs_to_order,
    create_generation_session,
    create_order,
    create_support_ticket,
    get_generation_logs_for_order,
    get_ticket_logs,
    init_db,
    list_orders,
    list_tickets,
    order_exists,
)
from app.engine import WorkflowRunner
from app.llm import llm_client
from app.models import (
    GenerateRequest,
    GenerateResponse,
    GenerationLogResponse,
    OrderResponse,
    PipelineResponse,
    PlaceOrderRequest,
    PostcardInput,
    RefineRequest,
    RefineResponse,
    SupportTicketRequest,
    TicketLogResponse,
    TicketResponse,
)
from app.steps import STEP_REGISTRY

app = FastAPI(title="Digital Postcard Agentic Platform")

WORKFLOW_QA_PATH = Path("workflows/moderation.yaml")
WORKFLOW_SUPPORT_PATH = Path("workflows/support_triage.yaml")
FRONTEND_DIR = Path("frontend")
RECEIPTS_DIR = Path("data/receipts")

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


def load_workflow(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Workflow config not found: {path}")
    return yaml.safe_load(path.read_text())


@app.on_event("startup")
def startup() -> None:
    init_db()
    RECEIPTS_DIR.mkdir(parents=True, exist_ok=True)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/")
def root() -> dict[str, str]:
    return {
        "message": "Digital Postcard Platform API is running",
        "ui": "/ui",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/ui")
def ui() -> FileResponse:
    html_path = FRONTEND_DIR / "index.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="Frontend not found")
    return FileResponse(html_path)


@app.post("/postcards/qa", response_model=PipelineResponse)
def run_postcard_qa(payload: PostcardInput) -> PipelineResponse:
    workflow = load_workflow(WORKFLOW_QA_PATH)
    runner = WorkflowRunner(STEP_REGISTRY)

    try:
        ctx = runner.run(workflow, {"message": payload.message, "recipient": payload.recipient})
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Pipeline execution failed: {exc}")

    moderation = ctx.get("moderation") or {"safe": False, "toxicity": 10, "tone": "offensive", "reason": "missing"}

    return PipelineResponse(
        status=ctx.get("status", "failed"),
        original_message=payload.message,
        final_message=ctx.get("final_message"),
        moderation=moderation,
        verification_passed=bool(ctx.get("verification_passed", False)),
        action=ctx.get("action", "none"),
        fallback_used=bool(ctx.get("fallback_used", False)),
    )


@app.post("/postcards/generate", response_model=GenerateResponse)
def generate_postcards(payload: GenerateRequest) -> GenerateResponse:
    generation_session = create_generation_session(payload.customer_name, payload.prompt)
    suggestions = llm_client.generate_postcards(payload.prompt)
    add_generation_log(
        generation_session,
        "generate_postcards",
        json.dumps(
            {
                "customer_name": payload.customer_name,
                "prompt": payload.prompt,
                "suggestions_count": len(suggestions),
            }
        ),
    )
    return GenerateResponse(prompt=payload.prompt, suggestions=suggestions, generation_session=generation_session)


@app.post("/postcards/refine", response_model=RefineResponse)
def refine_postcard(payload: RefineRequest) -> RefineResponse:
    refined = llm_client.refine_postcard(payload.selected_text, payload.edit_prompt)
    add_generation_log(
        payload.generation_session,
        "refine_postcard",
        json.dumps(
            {
                "edit_prompt": payload.edit_prompt,
                "original_excerpt": payload.selected_text[:120],
                "refined_excerpt": refined[:120],
            }
        ),
    )
    return RefineResponse(refined_text=refined)


@app.post("/orders", response_model=OrderResponse)
def place_order(payload: PlaceOrderRequest) -> OrderResponse:
    row = create_order(payload.customer_name, payload.original_prompt, payload.selected_postcard)
    attach_generation_logs_to_order(payload.generation_session, row["order_code"])
    add_generation_log(
        payload.generation_session,
        "place_order",
        json.dumps({"order_code": row["order_code"], "customer_name": payload.customer_name}),
        order_code=row["order_code"],
    )
    return OrderResponse(**row)


@app.get("/admin/orders", response_model=list[OrderResponse])
def admin_orders() -> list[OrderResponse]:
    return [OrderResponse(**row) for row in list_orders()]


@app.post("/support-ticket", response_model=TicketResponse)
def create_ticket(payload: SupportTicketRequest) -> TicketResponse:
    if not order_exists(payload.order_code):
        raise HTTPException(status_code=400, detail=f"Unknown order_code: {payload.order_code}")

    receipt_path: str | None = None
    if payload.receipt_filename and payload.receipt_b64:
        raw = base64.b64decode(payload.receipt_b64.encode("utf-8"))
        target = RECEIPTS_DIR / f"{payload.order_code}_{payload.receipt_filename}"
        target.write_bytes(raw)
        receipt_path = str(target)

    workflow = load_workflow(WORKFLOW_SUPPORT_PATH)
    runner = WorkflowRunner(STEP_REGISTRY)

    ctx = runner.run(
        workflow,
        {
            "customer_name": payload.customer_name,
            "order_code": payload.order_code,
            "message": payload.message,
            "receipt_path": receipt_path,
            "fallback_used": False,
        },
    )

    triage = ctx["triage"]

    ticket_row = create_support_ticket(
        {
            "customer_name": payload.customer_name,
            "order_code": payload.order_code,
            "message": payload.message,
            "receipt_path": receipt_path,
            "category": triage.get("issue_type", "human-review"),
            "urgency": triage.get("urgency", "high"),
            "sentiment": triage.get("sentiment", "negative"),
            "route_queue": ctx.get("route_queue", "human-review"),
            "next_action": ctx.get("next_action", "manual_triage"),
            "triage_confidence": float(triage.get("confidence", 0.0)),
            "status": ctx.get("status", "needs_manual_followup"),
            "ack_sent": bool(ctx.get("ack_sent", False)),
            "refund_triggered": bool(ctx.get("refund_triggered", False)),
        }
    )

    add_ticket_logs(ticket_row["ticket_code"], ctx.get("agent_logs", []))
    return TicketResponse(**ticket_row)


@app.get("/admin/tickets", response_model=list[TicketResponse])
def admin_tickets() -> list[TicketResponse]:
    return [TicketResponse(**row) for row in list_tickets()]


@app.get("/admin/tickets/{ticket_code}/logs", response_model=list[TicketLogResponse])
def admin_ticket_logs(ticket_code: str) -> list[TicketLogResponse]:
    logs = get_ticket_logs(ticket_code)
    return [TicketLogResponse(**row) for row in logs]


@app.get("/admin/orders/{order_code}/generation-logs", response_model=list[GenerationLogResponse])
def admin_order_generation_logs(order_code: str) -> list[GenerationLogResponse]:
    logs = get_generation_logs_for_order(order_code)
    return [GenerationLogResponse(**row) for row in logs]
