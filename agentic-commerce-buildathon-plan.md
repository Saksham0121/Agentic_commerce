# Agentic Commerce for Razorpay Buildathon — Build Plan

This is written as a direct instruction set. Follow it top to bottom. Each section says what to build, why, and what "done" looks like.

---

## 0. One-line pitch

An AI negotiates a payment plan in chat, pauses for one explicit human approval, then autonomously executes metered debits against a Razorpay UPI Reserve Pay mandate — with idempotent, auditable execution shown live in a developer console.

---

## 1. System architecture (what to build)

Five components, each a separate concern. Do not merge the Negotiation Agent and Execution Agent into one prompt — the separation is the entire security story of this project.

1. **Chat UI** — where the user negotiates.
2. **Negotiation Agent** — talks to the user, proposes terms. Has zero tool access to money movement.
3. **Conscious Pause Gate** — a UI + backend checkpoint. Renders the proposed plan in plain language and blocks until the human clicks Approve.
4. **Execution Agent** — only wakes up after approval. Its only job is to call the MCP tool bridge with correct, idempotent parameters.
5. **MCP tool bridge** — the only code allowed to hold Razorpay credentials. Wraps `create_mandate`, `capture_partial_debit`, `check_mandate_status`, `cancel_mandate`.
6. **Ledger + webhook listener** — Postgres source of truth. Every mandate, debit, and webhook event is written here before anything is shown as "succeeded" to the user.

Data flows one direction through a security boundary: **Negotiation Agent (untrusted, user-facing) → Conscious Pause (trust boundary) → Execution Agent (trusted, tool-calling) → MCP bridge (holds secrets) → Razorpay.** Nothing crosses that boundary backward except plain status text.

---

## 2. Tech stack

| Layer | Choice | Why |
|---|---|---|
| LLM | Claude (Anthropic API), Sonnet for negotiation, a cheaper/faster model or the same model with a narrow system prompt for execution | Strong tool-use reliability; you're already in the Claude ecosystem which matches Razorpay's own agentic-payments pilots |
| Orchestration | LangGraph (Python) | Explicit state machine between agents — you can draw the graph and point at it during judging, which matches "system design principles" |
| Backend API | FastAPI (Python) | Async, typed with Pydantic, fast to build, plays well with LangGraph |
| MCP server | Official Anthropic MCP Python SDK, deployed as its own process | Keeps Razorpay API keys out of the LLM's process entirely — a separate service, separate deploy, separate credentials |
| Database | Postgres | ACID guarantees for the ledger; this is a financial system, don't use anything eventually-consistent for money state |
| Cache / idempotency store | Redis | Store idempotency keys and their cached responses; also used for short-lived state (pending approvals) |
| Frontend | Next.js + Tailwind + shadcn/ui | Split-screen layout (chat left, dev console right) is easy in React; server components for the initial shell, client components for the streaming chat and log feed |
| Realtime | WebSocket (or SSE) from FastAPI to the frontend | Stream the dev console: agent reasoning steps, MCP calls, JSON payloads, idempotency headers, webhook events, as they happen |
| Task queue | Celery or a simple Redis-backed worker | Usage-triggered partial debits are asynchronous events, not request/response — model them as jobs |
| Secrets | `.env` for the hackathon, but architected for a real secrets manager (AWS Secrets Manager / Doppler) later | Never put Razorpay keys in the LLM's context, in frontend code, or in git |
| Observability | OpenTelemetry traces piped into the dev console panel | This is literally your demo — instrument it, don't fake it |
| Deployment (hackathon) | Docker Compose locally, or Railway/Render for the backend + Vercel for frontend | Fast to stand up, fast to tear down |

Don't add a vector DB, don't add a fake product catalog, don't build multi-tenant auth. Buildathon scope discipline matters more than stack sophistication.

---

## 3. Agent instructions (write these as literal system prompts)

### 3.1 Negotiation Agent — system prompt skeleton

```
You are the Negotiation Agent for [product name]. Your only job is to have a
natural conversation with the user and arrive at a structured payment plan.

You have NO tools that move money. You cannot create mandates, debits, or
refunds. If the user asks you to "just pay now," explain that you'll draft
the plan and hand it to them for one-click approval — you never execute
directly.

When the terms are clear, emit a structured object and stop talking:

{
  "plan_id": "<uuid>",
  "amount_cap_inr": <int, must be <= 1000000 paise i.e. ₹10,000>,
  "mandate_duration_days": <int, must be <= 90>,
  "billing_trigger": "usage" | "calendar" | "milestone",
  "debit_rule": "<plain-language description of when/how much gets debited>",
  "human_summary": "<one paragraph, no jargon, that a non-technical user could
                      approve or reject in 10 seconds>"
}

Never fabricate a plan the user didn't actually agree to. Never increase the
amount cap or duration beyond what Razorpay's UPI Reserve Pay (SBMD) product
supports (₹10,000 max, 90 days max) — if the user wants more, tell them
explicitly and stop.
```

### 3.2 Conscious Pause — not a prompt, a gate

This is deliberately not an LLM step. It's a deterministic backend check plus a UI:

- Backend receives the structured plan object from the Negotiation Agent.
- Backend validates it against hard limits (amount ≤ ₹10,000, duration ≤ 90 days, schema valid) — reject anything else before it ever reaches a screen.
- Frontend renders `human_summary` plus a full breakdown, with **Approve** and **Reject** buttons.
- Only an explicit `Approve` click writes an `approved_at` timestamp and unlocks the Execution Agent for that `plan_id`. No timeout-based auto-approve, ever.

### 3.3 Execution Agent — system prompt skeleton

```
You are the Execution Agent. You act ONLY on plans that have a valid
"approved_at" timestamp attached, which you must verify before every tool
call by checking plan status via the MCP bridge.

You have exactly four tools: create_mandate, capture_partial_debit,
check_mandate_status, cancel_mandate. You have no other capabilities and
you do not talk to the end user directly — you only emit structured tool
calls and short status updates for the developer console.

For every single tool call:
1. Generate a fresh idempotency key (UUID v4, truncated to fit Razorpay's
   4-36 char requirement) UNLESS you are retrying an exact previous request,
   in which case reuse that request's original key.
2. Pass it in the X-Payout-Idempotency header.
3. Log the full request and response to the console stream before returning.

Never call create_mandate more than once for the same plan_id. Before
creating a mandate, call check_mandate_status first to confirm one doesn't
already exist for this plan.
```

### 3.4 MCP tool schemas (implement these in the MCP server)

```
create_mandate(plan_id, amount_cap_paise, duration_days, upi_vpa, idempotency_key)
  -> { mandate_id, status, upi_intent_url }

capture_partial_debit(mandate_id, amount_paise, usage_reference, idempotency_key)
  -> { debit_id, status, remaining_balance_paise }

check_mandate_status(mandate_id | plan_id)
  -> { mandate_id, status, blocked_amount_paise, expiry }

cancel_mandate(mandate_id, reason, idempotency_key)
  -> { mandate_id, status }
```

Every one of these tools, inside the MCP server implementation (not the LLM prompt):
- validates the idempotency key format before calling Razorpay,
- checks Redis for a cached response under that key and returns it directly on a repeat,
- writes the request and response to the Postgres ledger before returning to the caller,
- verifies the caller is an authenticated backend process, not a raw LLM completion (the LLM never sees Razorpay credentials — it only sees the MCP tool interface).

---

## 4. Data model (minimum viable)

```
plans(plan_id PK, user_id, amount_cap_paise, duration_days, billing_trigger,
      debit_rule, human_summary, status, approved_at, created_at)

mandates(mandate_id PK, plan_id FK, razorpay_mandate_ref, upi_vpa,
         blocked_amount_paise, status, expiry, created_at)

debits(debit_id PK, mandate_id FK, amount_paise, usage_reference,
       idempotency_key UNIQUE, status, created_at)

idempotency_cache(key PK, request_hash, response_json, expires_at)

webhook_events(event_id PK, razorpay_event_id UNIQUE, event_type,
               payload_json, verified_signature BOOLEAN, received_at)
```

`idempotency_key` on `debits` is `UNIQUE` at the database level — this is your actual double-charge protection, not just an application-layer check. Even if the application logic has a bug, the constraint stops a duplicate row from ever being written.

---

## 5. Security checklist (build these in, don't bolt them on)

- **Least-privilege credentials.** The MCP server holds the only Razorpay API key. The Negotiation Agent, the frontend, and any LLM prompt never see it.
- **Idempotency everywhere financial.** Every mutating Razorpay call carries `X-Payout-Idempotency-Key`, 4–36 chars, generated once per logical operation and reused on retry, not regenerated.
- **Webhook signature verification.** Verify Razorpay's webhook HMAC signature before trusting any inbound event; reject and log anything that fails verification, don't process it.
- **Hard limits enforced server-side.** ₹10,000 cap and 90-day duration are checked in backend validation code, not just described in the system prompt. Prompts guide behavior; they are not a security boundary.
- **Conscious pause cannot be skipped programmatically.** The Execution Agent's first tool call is gated on an `approved_at` field that only a real UI click can set — never settable via a tool call itself.
- **No PII in LLM context beyond what's needed.** Don't pass full user profiles into the negotiation prompt; pass only what's needed to negotiate the plan.
- **Sandbox mode only for the demo.** Use Razorpay's test/sandbox credentials and clearly label the UI as a demo environment — do not process real payments in a hackathon build.
- **Structured logging without secrets.** The dev console shows request/response JSON — redact the API key field specifically before it ever reaches the log stream or the frontend.
- **Input validation on every boundary.** Pydantic models for all FastAPI request bodies; never trust a JSON blob from the LLM without schema validation before it reaches the MCP tools.
- **Rate limiting.** Cap mandate creation attempts per user per hour, even in the demo, to show you've thought about abuse.

---

## 6. Sequence flow (what actually happens end to end)

1. User chats with Negotiation Agent, arrives at agreed terms.
2. Negotiation Agent emits a structured plan object; backend validates hard limits.
3. Conscious Pause screen renders `human_summary`; user clicks Approve.
4. Execution Agent calls `check_mandate_status` (confirm none exists) then `create_mandate` with a fresh idempotency key.
5. Razorpay returns a UPI intent/mandate link; user approves the block in their UPI app.
6. Webhook fires; backend verifies signature, writes to `webhook_events`, updates `mandates.status`.
7. A usage event occurs (simulate this with a button or timer for the demo — "usage happened").
8. Execution Agent calls `capture_partial_debit` with a fresh idempotency key, logs the call to the dev console.
9. Repeat step 7–8 until the mandate is exhausted or expires; then `cancel_mandate` or let it lapse.

---

## 7. What NOT to build

- No fake storefront or product catalog UI.
- No multi-tenant auth system, no OAuth provider — a single demo user is fine.
- No custom LLM fine-tuning — prompt engineering is enough for a hackathon.
- No real money movement — sandbox only.
- No attempt to support payment methods beyond UPI Reserve Pay — depth beats breadth here.

---

## 8. Demo script (spend 90% of your pitch time here)

Split screen: chat on the left, dev console on the right (raw JSON, idempotency headers, webhook events, streaming as they happen — don't pre-render, actually stream them live via WebSocket).

1. Negotiate a plan in chat (30 seconds, keep it snappy).
2. Point at the Conscious Pause screen: "the agent never touches money until a human clicks this."
3. Click Approve — immediately cut to the dev console: show `create_mandate` firing, the JSON payload, the `X-Payout-Idempotency` header value.
4. Trigger a simulated usage event — show `capture_partial_debit` firing with a new idempotency key.
5. Kill the network mid-request (or simulate a retry) and show the exact same idempotency key being reused, and the cached response coming back instead of a duplicate charge — this is the single most impressive 15 seconds of the whole demo.
6. Close by explicitly naming Razorpay's "conversation to completion" framing and stating that your architecture separates negotiation from execution as a safety boundary, not just a code organization choice.

---

## 9. Suggested build order (24-hour timeline)

1. **Hours 0–3**: Postgres schema, FastAPI skeleton, MCP server skeleton with mocked Razorpay responses.
2. **Hours 3–6**: Negotiation Agent prompt + LangGraph state machine, basic chat UI.
3. **Hours 6–9**: Conscious Pause gate (backend validation + approval UI).
4. **Hours 9–13**: Execution Agent + real Razorpay UPI Reserve Pay sandbox integration + idempotency handling.
5. **Hours 13–16**: Webhook listener + signature verification + ledger writes.
6. **Hours 16–19**: Dev console UI with WebSocket streaming of agent/tool/webhook events.
7. **Hours 19–22**: End-to-end test of the full sequence flow, including the retry/idempotency demo moment.
8. **Hours 22–24**: Pitch rehearsal, cut anything not needed for the demo script above.
