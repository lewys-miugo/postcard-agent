# Short Write-up

I built an operations-focused mini agentic pipeline for a digital postcard startup: **Customer Support Routing + Refund Triage**, with a simple two-role frontend (customer and admin). Customers can generate postcard drafts, refine one, place an order, then open a support ticket tied to that order. Admins can monitor incoming orders and tickets, including the AI triage outputs and step-by-step workflow logs.

I chose this workflow because support triage is a high-leverage bottleneck. Assumptions: 120 support tickets/week, 12 minutes manual triage per ticket, and 15% misroute rate. Baseline manual effort is 1,440 minutes/week (24 hours). Automating classification and routing can save 20+ hours/week and reduce misroutes under 5% by enforcing deterministic checks and confidence gates.

The support pipeline is: input -> LLM classification (issue type, urgency, sentiment, order extraction, confidence) -> deterministic verification (required fields, allowed categories, order format, confidence threshold) -> automated actions (queue routing, acknowledgment call, conditional refund trigger) -> logged outcome. I intentionally handle failure mode where the LLM output is low confidence or malformed: the verification gate routes the ticket to `human-review` and marks fallback usage, rather than trusting a weak model output.

The system is reusable via config-driven workflows. Prompts, thresholds, and route maps live in YAML (`workflows/support_triage.yaml`), while a generic runner executes registered steps. This lets the team add additional workflows by changing config, not core orchestration code.
