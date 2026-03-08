# Short Write-up

I built a small automation system for a digital postcard startup. The main workflow is **Customer Support Routing + Refund Triage**. The app has two views: customer and admin.

Customers can generate postcard text, edit it, place an order, and then open a support ticket. Admins can see orders, tickets, ticket category, urgency, queue, and workflow logs.

I chose this workflow because support triage is often slow and repetitive. My assumptions were: 120 tickets per week, 12 minutes manual triage per ticket, and 15% misroute rate. That is 1,440 minutes (24 hours) each week. With automation, this can save about 20+ hours per week and reduce misroutes to below 5%.

The support flow is: ticket input -> AI classification -> rule checks -> routing/actions -> logs. The AI step classifies issue type, urgency, sentiment, and refund intent. Then deterministic checks validate required fields, confidence score, and order format. If confidence is too low or output is bad, the ticket is sent to `human-review`.

One important failure case handled is bad or low-confidence AI output. Instead of trusting it, the system falls back to a safer manual route.

The workflow is reusable because prompts and thresholds are stored in `workflows/support_triage.yaml`, and the runner executes steps from config.

I also noticed we cannot create tickets for non-existing orders. Because of that, I added the postcard generation and order placement flow first, so users can place an order before opening a ticket.
