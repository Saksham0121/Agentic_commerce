# Agentic Commerce for Razorpay Buildathon

An AI negotiates a payment plan in chat, pauses for one explicit human approval, then autonomously executes metered debits against a Razorpay UPI Reserve Pay mandate — with idempotent, auditable execution shown live in a developer console.

## Architecture

Data flows one direction through a strict security boundary:
**Negotiation Agent (untrusted) → Conscious Pause (trust boundary) → Execution Agent (trusted) → MCP bridge (holds secrets) → Razorpay.**

1. **Chat UI (Next.js)**: Where the user negotiates with the AI.
2. **Negotiation Agent (FastAPI/LangGraph)**: Talks to the user, proposes terms. Has zero tool access to money movement.
3. **Conscious Pause Gate**: A UI + backend checkpoint. Renders the proposed plan and blocks until the human explicitly clicks Approve.
4. **Execution Agent (Python)**: Wakes up after approval. Only calls the MCP tool bridge with correct parameters.
5. **MCP Tool Bridge (Python)**: The isolated process allowed to hold Razorpay credentials. Executes `create_mandate`, `capture_partial_debit`, etc.
6. **Ledger (Postgres + Redis)**: Source of truth. Every mandate, debit, and webhook event is durably written.

## Directory Structure

```text
agentic_commerce/
├── backend/                  # FastAPI Application
│   ├── api/                  # API Routers (chat, plans, webhooks, console)
│   ├── core/                 # Config & DB connections
│   ├── schemas/              # Pydantic models
│   └── services/             # Negotiation Agent, Execution Agent, Usage Worker
├── frontend/                 # Next.js Application
│   ├── src/app/              # App router & split-screen UI (page.tsx)
│   └── src/components/       # shadcn-ui components
├── mcp_server/               # Isolated MCP Server
│   └── server.py             # Tools: create_mandate, check_mandate_status, etc.
├── db/                       # Database Initialization
│   └── init.sql              # Postgres schema (plans, mandates, debits, webhooks)
└── docker-compose.yml        # Services orchestration (Postgres, Redis)
```

## Security Principles Implemented

- **Least Privilege**: The Negotiation Agent never sees API keys. Only the isolated MCP Server holds Razorpay credentials.
- **Idempotency**: All network calls pass through a deterministic idempotency lock and cache (`idempotency_cache` table + Redis).
- **Hard Limits**: Amount (₹10,000 max) and duration limits are enforced on the backend via Python constraints, not just LLM prompts.
- **Conscious Pause**: Approval state is strictly managed in the database (`PENDING_APPROVAL` -> `APPROVED`), requiring a human UI click to proceed.

## Instructions to Run Locally

### 1. Start Infrastructure
Boot up the PostgreSQL ledger and Redis cache using Docker:
```bash
docker compose up -d
```

### 2. Start the Backend API
In a new terminal:
```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

### 3. Start the MCP Server
In a new terminal:
```bash
cd mcp_server
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python server.py
```

### 4. Start the Next.js Frontend
In a new terminal:
```bash
cd frontend
npm install
npm run dev
```

### 5. Access the App
Open your browser to [http://localhost:3000](http://localhost:3000).
- Negotiate a plan with the AI on the left screen.
- Click **Approve** when prompted.
- Watch the secure, idempotent execution events stream live into the Developer Console on the right!
