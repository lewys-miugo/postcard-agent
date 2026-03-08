from pydantic import BaseModel, Field


class PostcardInput(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    recipient: str | None = None


class ModerationResult(BaseModel):
    safe: bool
    toxicity: int
    tone: str
    reason: str | None = None


class PipelineResponse(BaseModel):
    status: str
    original_message: str
    final_message: str | None = None
    moderation: ModerationResult
    verification_passed: bool
    action: str
    fallback_used: bool = False


class GenerateRequest(BaseModel):
    customer_name: str = Field(min_length=1, max_length=80)
    prompt: str = Field(min_length=3, max_length=500)


class GenerateResponse(BaseModel):
    prompt: str
    suggestions: list[str]
    generation_session: str


class RefineRequest(BaseModel):
    generation_session: str = Field(min_length=9, max_length=12)
    selected_text: str = Field(min_length=1, max_length=1000)
    edit_prompt: str = Field(min_length=2, max_length=400)


class RefineResponse(BaseModel):
    refined_text: str


class PlaceOrderRequest(BaseModel):
    customer_name: str = Field(min_length=1, max_length=80)
    original_prompt: str = Field(min_length=3, max_length=500)
    selected_postcard: str = Field(min_length=1, max_length=1000)
    generation_session: str = Field(min_length=9, max_length=12)


class OrderResponse(BaseModel):
    order_code: str
    customer_name: str
    original_prompt: str
    selected_postcard: str
    status: str
    created_at: str


class SupportTicketRequest(BaseModel):
    customer_name: str = Field(min_length=1, max_length=80)
    order_code: str = Field(min_length=9, max_length=12)
    message: str = Field(min_length=3, max_length=3000)
    receipt_filename: str | None = None
    receipt_b64: str | None = None


class TicketResponse(BaseModel):
    ticket_code: str
    customer_name: str
    order_code: str
    message: str
    receipt_path: str | None
    category: str
    urgency: str
    sentiment: str
    route_queue: str
    next_action: str
    triage_confidence: float
    status: str
    ack_sent: int
    refund_triggered: int
    created_at: str


class TicketLogResponse(BaseModel):
    ticket_code: str
    step_name: str
    detail_json: str
    created_at: str


class GenerationLogResponse(BaseModel):
    order_code: str
    session_code: str
    step_name: str
    detail_json: str
    created_at: str
