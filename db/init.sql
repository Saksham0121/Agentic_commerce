-- Enum for plan status
CREATE TYPE plan_status_enum AS ENUM ('DRAFT', 'PENDING_APPROVAL', 'APPROVED', 'EXECUTING', 'ACTIVE', 'COMPLETED', 'CANCELLED', 'EXPIRED', 'REJECTED', 'INSUFFICIENT_BALANCE');

CREATE TABLE plans (
    plan_id UUID PRIMARY KEY,
    user_id VARCHAR(255) NOT NULL,
    amount_cap_paise BIGINT NOT NULL,
    duration_days INT NOT NULL,
    billing_trigger VARCHAR(50) NOT NULL,
    debit_rule TEXT NOT NULL,
    human_summary TEXT NOT NULL,
    status plan_status_enum NOT NULL DEFAULT 'DRAFT',
    approved_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE TABLE mandates (
    mandate_id VARCHAR(255) PRIMARY KEY,
    plan_id UUID REFERENCES plans(plan_id),
    razorpay_mandate_ref VARCHAR(255),
    upi_vpa VARCHAR(255) NOT NULL,
    blocked_amount_paise BIGINT NOT NULL,
    status VARCHAR(50) NOT NULL,
    expiry TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE TABLE debits (
    debit_id VARCHAR(255) PRIMARY KEY,
    mandate_id VARCHAR(255) REFERENCES mandates(mandate_id),
    amount_paise BIGINT NOT NULL,
    usage_reference VARCHAR(255) NOT NULL,
    idempotency_key VARCHAR(255) UNIQUE NOT NULL,
    status VARCHAR(50) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE TABLE idempotency_cache (
    key VARCHAR(255) PRIMARY KEY,
    request_hash BIGINT NOT NULL,
    response_json JSONB NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL
);

CREATE TABLE webhook_events (
    event_id VARCHAR(255) PRIMARY KEY,
    razorpay_event_id VARCHAR(255) UNIQUE NOT NULL,
    event_type VARCHAR(255) NOT NULL,
    payload_json JSONB NOT NULL,
    verified_signature BOOLEAN NOT NULL,
    received_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE TABLE usage_events (
    usage_event_id VARCHAR(255) PRIMARY KEY,
    mandate_id VARCHAR(255) REFERENCES mandates(mandate_id),
    units INT NOT NULL,
    reported_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    processed BOOLEAN NOT NULL DEFAULT FALSE
);
