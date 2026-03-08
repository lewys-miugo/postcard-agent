# Digital Postcard Agentic Platform

A mini end-to-end automation platform for a digital postcard startup with two UI personas:
- Customer view: generate postcards, refine text, place orders, and open support tickets
- Admin view: monitor orders, ticket triage outputs, and workflow logs for both ticket handling and postcard generation

## Chosen Workflow (Operations)
**Customer Support Routing + Refund Triage**

Pipeline coverage:
- Input: `POST /support-ticket`
- LLM step: classify issue type, urgency, sentiment, refund intent, and optional order extraction
- Deterministic step: order format validation, allowed category/urgency checks, confidence threshold gate
- Automated actions: queue routing, acknowledgment call (simulated), refund trigger call (simulated)
- Failure handling: structured logs + retries for external actions + fallback to `human-review`
- Verification gate: low-confidence or malformed triage is forced to `human-review`

## Extra Product Flow Implemented
In addition to support triage, the platform includes postcard generation/order flow:
- `POST /postcards/generate` -> returns 3 generated suggestions + `generation_session`
- `POST /postcards/refine` -> refines selected suggestion
- `POST /orders` -> places order and links generation logs to that order

## Reusable System Design
Config-driven workflows loaded at runtime:
- `workflows/moderation.yaml`
- `workflows/support_triage.yaml`
- `workflows/support.yaml` (template)

Reusable orchestration components:
- `app/engine.py` (generic workflow runner)
- `app/steps.py` (step registry + deterministic/LLM steps)

## Run Locally
1. Clone the repository:
```bash
# HTTPS
git clone https://github.com/lewys-miugo/postcard-agent
cd postcard-agent

# or SSH
git clone git@github.com:lewys-miugo/postcard-agent.git
cd postcard-agent
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Configure environment (recommended):
```bash
cp .env.example .env
```
Set in env or `.env`:
```bash
OPENAI_API_KEY=your_key
OPENAI_MODEL=gpt-4o-mini
```
If key is missing, deterministic fallbacks are used, thus set up key for a fulfilling experience. View open api api docs for instructions [here](https://platform.openai.com/api-keys).

4. Start server:
```bash
uvicorn app.main:app --reload
```

5. Open:
- UI: `http://127.0.0.1:8000/ui`
- API docs: `http://127.0.0.1:8000/docs`

## Main API Endpoints
Core:
- `GET /`
- `GET /health`
- `GET /ui`

Postcard flow:
- `POST /postcards/generate`
- `POST /postcards/refine`
- `POST /orders`

Support flow:
- `POST /support-ticket`

Admin read endpoints:
- `GET /admin/orders`
- `GET /admin/orders/{order_code}/generation-logs`
- `GET /admin/tickets`
- `GET /admin/tickets/{ticket_code}/logs`

## UI Behavior
### Customer View
1. Enter required `Customer Name` and `Generation Prompt` (required markers shown as red `*`)
2. Generate 3 postcard options
3. Select one option
4. Optionally refine it with an edit prompt
5. Place order
6. Open support ticket with required `Customer Name`, `Order Code`, `Ticket Message`, and optional receipt file

Validation errors are shown in red in the UI result panels.

### Admin View
1. Refresh Orders to view placed orders
2. Click `View Gen Logs` to inspect generation/refinement/order placement logs
3. Refresh Tickets to view triaged ticket records
4. Click `View Logs` to inspect support-triage workflow logs

## Data Storage
SQLite database: `data/postcards.db`

Main tables:
- `orders`
- `support_tickets`
- `ticket_logs`
- `generation_sessions`
- `generation_logs`
- `approved_postcards` (legacy QA pipeline)

## Project Structure
```text
app/
  main.py
  db.py
  llm.py
  engine.py
  steps.py
  models.py
frontend/
  index.html
  styles.css
  app.js
workflows/
  moderation.yaml
  support_triage.yaml
  support.yaml
data/
  postcards.db
```

## Notes
- External ack/refund actions are currently simulated in code for demo purposes.
- Role separation is implemented at UI level; admin endpoints are not auth-protected yet.
