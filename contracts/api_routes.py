"""
Shared API route contract. All teammates build against these signatures.
Backend teammate implements them; Frontend teammate consumes them.
"""

# === Sessions ===
# POST /api/sessions         → CreateSessionResponse    (create a new chat session)
# GET  /api/sessions         → list[SessionSummary]     (list user's sessions)
# GET  /api/sessions/{id}    → SessionDetail             (get single session)
# DELETE /api/sessions/{id}  → 204 No Content            (soft-delete / cancel)

# === Messages ===
# GET  /api/sessions/{id}/messages → list[Message]       (paginated message history)

# === Agent Streaming ===
# POST /api/agent/stream     → EventSourceResponse (SSE) (send message + stream response)
#   Request body: {"content": str, "session_id": str}
#   Response: SSE stream (see contracts/sse_events.py)
#   Headers: Content-Type: text/event-stream, X-Accel-Buffering: no

# === Billing ===
# POST /api/billing/checkout  → {"url": str}             (create Stripe Checkout session)
# POST /api/billing/portal    → {"url": str}             (create Stripe Customer Portal)
# GET  /api/billing/usage     → {"messages_used": int, "messages_limit": int}
# POST /api/billing/webhook   → 200                      (Stripe webhook handler)
