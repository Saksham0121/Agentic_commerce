# Feature Implementation Guide — How Each Core Piece Actually Works

Companion to `agentic-commerce-buildathon-plan.md`. That file is the roadmap; this one is the "how do I actually build this" for each feature. Read it as instructions to follow while coding, in order.

---

## Feature 1 — Negotiation Agent: turning chat into a structured plan

**The problem to solve:** a free-form conversation needs to converge on a fixed schema (amount, duration, trigger, debit rule) without the agent hallucinating terms the user never agreed to.

**How to build it:**

1. Define a LangGraph state object that persists across turns:
```python
class NegotiationState(TypedDict):
    messages: list          # full conversation history
    slots: dict             # {amount_cap_paise, duration_days, billing_trigger, debit_rule}
    missing_slots: list[str]
    plan_ready: bool
```

2. Every turn, run the state through two nodes in sequence:
   - **`extract_node`**: call the LLM with a tool-forced call to a `record_slots` tool (not free text) so the model can only output structured fields, never prose that pretends to be data. Merge whatever fields it returns into `state.slots`.
   - **`check_completeness_node`**: pure Python, no LLM call. Compute `missing_slots = required_fields - slots.keys()`. This is a deterministic check, not something you trust the LLM to self-report.

3. If `missing_slots` is non-empty, route back to a **`respond_node`** that asks the user specifically for the missing fields (not a generic "tell me more"). If empty, route to a **`validate_node`**.

4. `validate_node` is where hard limits live — in code, not in a prompt:
```python
def validate(slots: dict) -> tuple[bool, str | None]:
    if slots["amount_cap_paise"] > 1_000_000:
        return False, "Amount exceeds ₹10,000 UPI Reserve Pay limit"
    if slots["duration_days"] > 90:
        return False, "Duration exceeds 90-day mandate limit"
    if slots["billing_trigger"] not in ("usage", "calendar", "milestone"):
        return False, "Unknown billing trigger"
    return True, None
```
   A failed validation routes back to `respond_node` with the specific reason, so the agent can renegotiate that one field instead of restarting the whole conversation.

5. Only once validation passes does the graph emit the final plan object and transition it to `PENDING_APPROVAL` — this is the handoff point to Feature 2.

**Why the two-node split (extract vs. check) matters:** if you let the LLM decide for itself whether the plan is "complete enough," it will eventually rubber-stamp a plan that's missing a field because the conversation felt finished. A separate deterministic completeness check removes that judgment call from the model entirely.

---

## Feature 2 — Conscious Pause: the approval gate

**The problem to solve:** the Execution Agent must be structurally incapable of moving money without a real human click — not just instructed not to.

**How to build it:**

1. Model plan status as an explicit finite state machine in the database, not a boolean flag:
```
DRAFT → PENDING_APPROVAL → APPROVED → EXECUTING → ACTIVE → (COMPLETED | CANCELLED | EXPIRED)
                         ↘ REJECTED
```
   Store `status` as an enum column. Every transition is a single `UPDATE ... WHERE status = <expected_previous_state>` — this makes illegal transitions fail at the database level (an `UPDATE` that matches zero rows means someone tried to skip a state), not just at the application level.

2. Build one endpoint: `POST /plans/{plan_id}/approve`. It:
   - requires the user's session to match `plans.user_id`,
   - requires a `confirmation_token` that was generated server-side when the Conscious Pause screen was rendered and embedded in that page only (this stops a replayed or forged approval request — the token proves the approval came from that specific rendered screen, not a scripted call),
   - runs the conditional `UPDATE plans SET status='APPROVED', approved_at=now() WHERE plan_id=%s AND status='PENDING_APPROVAL'`,
   - on success, publishes an `plan_approved` event that the Execution Agent's worker is subscribed to.

3. **Critical rule:** no tool available to any agent can set `status='APPROVED'`. Grep your MCP tool schemas before demo day and confirm none of them accept a `status` parameter at all — the only code path to `APPROVED` is that one endpoint, triggered by a real HTTP request from the rendered UI.

4. Rejection works the same way (`status='REJECTED'`), and routes back into the Negotiation Agent graph so the user can adjust terms rather than starting over.

---

## Feature 3 — MCP bridge: create_mandate

**The problem to solve:** the Execution Agent should never hold Razorpay credentials, and every mutating call needs to survive retries without double-charging.

**How to build it:**

1. The MCP server is its own process with its own environment variables. The Execution Agent talks to it only through the MCP tool-call protocol — it never sees `RAZORPAY_KEY_SECRET` in its own context window or process memory.

2. Inside the `create_mandate` tool handler (this logic lives in the MCP server, in plain Python — not in a prompt):
```python
async def create_mandate(plan_id, idempotency_key):
    plan = await db.fetch_plan(plan_id)
    if plan.status != "APPROVED":
        raise ToolError("plan is not in APPROVED state — refusing to create mandate")

    existing = await db.fetch_mandate_by_plan(plan_id)
    if existing:
        return existing  # never create a second mandate for the same plan

    cached = await redis.get(idempotency_key)
    if cached:
        return cached  # exact retry — return the same result, make no new network call

    response = await razorpay_client.post(
        "/upi/reserve-pay/mandates",
        json={
            "amount": plan.amount_cap_paise,
            "expire_at": plan.duration_days,
            "vpa": plan.upi_vpa,
        },
        headers={"X-Payout-Idempotency-Key": idempotency_key},
    )

    await db.insert_mandate(plan_id, response)
    await redis.set(idempotency_key, response, ex=86400)
    await db.update_plan_status(plan_id, "EXECUTING")
    return response
```

3. Notice the order: **check plan state → check for an existing mandate → check idempotency cache → only then call Razorpay.** Each check is a cheap way to avoid an unnecessary or dangerous network call, ordered from cheapest/safest to most expensive/riskiest.

4. The Execution Agent's job is now very small: generate the idempotency key, call this one tool, and log the result to the dev console stream. It does not construct the Razorpay request itself — that logic lives in the MCP server where it can be tested, audited, and changed without touching the agent's prompt.

---

## Feature 4 — Mandate confirmation via webhook

**The problem to solve:** the mandate isn't real until the user approves the block in their UPI app — you find out about that asynchronously, not from the `create_mandate` response.

**How to build it:**

1. Expose `POST /webhooks/razorpay`. First line of the handler, before touching the body as JSON:
```python
signature = request.headers["X-Razorpay-Signature"]
expected = hmac.new(WEBHOOK_SECRET, request.body, hashlib.sha256).hexdigest()
if not hmac.compare_digest(signature, expected):
    await db.insert_webhook_event(verified_signature=False, payload=request.body)
    return Response(status_code=400)
```
   Use `hmac.compare_digest`, not `==`, to avoid a timing side-channel. Log rejected signatures — a spike in these is a sign someone is probing the endpoint.

2. Deduplicate on `razorpay_event_id` with a database unique constraint, not an in-memory set (Razorpay can and will redeliver webhooks; your dedupe needs to survive a process restart):
```python
try:
    await db.insert_webhook_event(event_id=payload["id"], event_type=payload["event"], payload=payload)
except UniqueViolation:
    return Response(status_code=200)  # already processed, ack and stop
```

3. On `mandate.confirmed`, update `mandates.status = 'ACTIVE'` and push an event over the WebSocket channel to the frontend so the chat UI can tell the user their block is live. On `mandate.rejected` or `mandate.expired`, update accordingly and notify the Negotiation Agent so it can offer to renegotiate.

4. Always return `200` once you've durably recorded the event, even if downstream processing (like the WebSocket push) fails — Razorpay's retry behavior is triggered by non-2xx responses, and you don't want redelivery storms because your notification layer had a hiccup.

---

## Feature 5 — Autonomous partial debits triggered by usage

**The problem to solve:** debits fire on real-world events (API calls made, minutes used, milestones hit), not a calendar, and each event must debit exactly once even if it's reported twice.

**How to build it:**

1. Model a "usage event" as its own durable record before anything financial happens:
```python
usage_events(usage_event_id PK, mandate_id FK, units, reported_at, processed BOOLEAN)
```
   For the hackathon demo, a button that posts a fake usage event is fine — the pipeline downstream is what you're actually demonstrating.

2. Push usage events onto a queue (Redis Streams or a Celery task) rather than processing them inline in the request handler — this decouples "usage was reported" from "money was moved," which is what lets you show resilience later.

3. Worker logic:
```python
def process_usage_event(usage_event_id):
    event = db.fetch_usage_event(usage_event_id)
    if event.processed:
        return  # already handled, likely a redelivered queue message

    mandate = db.fetch_mandate(event.mandate_id)
    amount_due = compute_amount(event.units, mandate.rate)

    if amount_due > mandate.remaining_balance_paise:
        db.update_plan_status(mandate.plan_id, "INSUFFICIENT_BALANCE")
        notify_negotiation_agent(mandate.plan_id, reason="balance_exhausted")
        return

    idempotency_key = deterministic_key(mandate.mandate_id, usage_event_id)
    mcp_client.capture_partial_debit(mandate.mandate_id, amount_due, usage_event_id, idempotency_key)
    db.mark_usage_event_processed(usage_event_id)
```

4. The idempotency key here is **deterministic**, derived from `(mandate_id, usage_event_id)` — for example `hashlib.sha256(f"{mandate_id}:{usage_event_id}".encode()).hexdigest()[:36]`. This is different from `create_mandate`, where you generate a fresh random key once. For usage-triggered debits you want the *same* usage event to always produce the *same* idempotency key no matter how many times the queue redelivers it — that's what actually prevents a double debit from a redelivered message, not just a random UUID generated at call time.

5. When the balance runs out (`INSUFFICIENT_BALANCE`), route back through a **new** Conscious Pause — renewing or extending a mandate is a new financial commitment and needs its own human approval, not an automatic top-up.

---

## Feature 6 — Idempotency mechanics, precisely

This is worth its own section because it's the detail judges will probe hardest.

**Two idempotency key strategies, used in different places — know which one you're using and why:**

| Situation | Key strategy | Reasoning |
|---|---|---|
| `create_mandate` (agent-initiated, one-shot action) | Random UUID v4, generated once, reused only on explicit retry of that exact call | There's no natural "event ID" to derive from — the key's only job is to make the agent's own retries safe |
| `capture_partial_debit` (triggered by an external usage event) | Deterministic hash of `(mandate_id, usage_event_id)` | The usage event itself might be delivered more than once (queue redelivery, webhook retry) — deriving the key from the event's identity means every redelivery produces the identical key automatically, with no coordination needed |

**The actual idempotency-safe call pattern (implement this once, reuse everywhere):**
```python
async def idempotent_call(key: str, payload: dict, razorpay_fn):
    cached = await db.fetch_idempotency_cache(key)
    if cached:
        if cached.request_hash != hash(payload):
            raise ToolError("idempotency key reused with different payload — refusing")
        return cached.response_json

    lock_acquired = await redis.set(f"lock:{key}", "1", nx=True, ex=30)
    if not lock_acquired:
        raise ToolError("concurrent request in flight for this key, retry shortly")

    try:
        response = await razorpay_fn(payload, headers={"X-Payout-Idempotency-Key": key})
        await db.insert_idempotency_cache(key, hash(payload), response)
        return response
    finally:
        await redis.delete(f"lock:{key}")
```
   The hash check matters: it catches the bug where a key gets accidentally reused for two *different* payloads, which is a worse failure than a plain duplicate — it would silently apply the wrong amount to a cached response. Fail loudly instead.

---

## Feature 7 — Developer console: live event streaming

**The problem to solve:** the demo's entire value is showing the machinery working in real time, not narrating it after the fact.

**How to build it:**

1. Every component (Negotiation Agent, Execution Agent, MCP server, webhook handler) publishes structured events to a single Redis pub/sub channel — don't have four different logging systems, use one event bus:
```python
await redis.publish("console_events", json.dumps({
    "ts": time.time(),
    "source": "mcp_bridge",
    "type": "tool_call",
    "tool": "create_mandate",
    "payload": redact(request_payload),
}))
```

2. A single FastAPI WebSocket endpoint subscribes to that channel and forwards every message to any connected frontend client:
```python
@app.websocket("/ws/console/{plan_id}")
async def console_ws(websocket: WebSocket, plan_id: str):
    await websocket.accept()
    async with redis.pubsub() as pubsub:
        await pubsub.subscribe("console_events")
        async for message in pubsub.listen():
            event = json.loads(message["data"])
            if event.get("plan_id") == plan_id:
                await websocket.send_json(event)
```

3. **Redact before publishing, not before displaying.** Write a single `redact()` function that strips `api_key`, `key_secret`, and any field matching `*secret*` or `*_key` (except the idempotency key, which you want to show) before the event ever reaches the pub/sub channel. Redacting only in the frontend means the secret already left your backend process and sat in a Redis message — treat the publish boundary as the real trust boundary.

4. Frontend renders each event as a collapsible JSON block, auto-scrolling, with the idempotency header visually highlighted (this is the exact detail you want judges' eyes drawn to).

---

## Feature 8 — Security enforcement layer, concretely

Each of these is a small, specific piece of code — not a policy document:

- **Schema validation at every boundary**: a Pydantic model for every FastAPI request body, and a Pydantic model for every MCP tool's input/output. Reject anything that doesn't parse, before it touches business logic.
- **Rate limiting**: a Redis token bucket keyed by `user_id`, checked at the start of `POST /plans` and `POST /plans/{id}/approve`:
```python
allowed = await redis.eval(TOKEN_BUCKET_SCRIPT, keys=[f"rl:{user_id}"], args=[10, 3600])
if not allowed:
    raise HTTPException(429, "too many plan attempts, slow down")
```
- **Immutable audit log**: make `webhook_events`, `idempotency_cache`, and a new `audit_log` table append-only at the application layer (no `UPDATE` or `DELETE` statements anywhere in the codebase touch these tables). For a bonus point in judging, hash-chain the audit log (`row.hash = sha256(row.data + previous_row.hash)`) so any tampering after the fact is detectable.
- **Secrets never in the LLM's context window**: grep your Negotiation Agent and Execution Agent system prompts before the demo — if `RAZORPAY` or `API_KEY` appears anywhere in a prompt string, that's a bug, not a convenience.

---

## Build-order note

Build Features 1–3 first (negotiation → pause → mandate creation) and get that path fully working end to end before touching Features 4–5 (webhook confirmation, usage-triggered debits). The second half depends on the first half's state machine being correct — debugging both halves at once means you can't tell which layer produced a bug.
