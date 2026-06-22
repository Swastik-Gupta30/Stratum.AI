-- Core Extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "vector";

-- Corporate Action Event Master Tracking Ledger (Indian Equity Domain)
CREATE TABLE IF NOT EXISTS corporate_action_events (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    exchange_broadcast_id VARCHAR(100) UNIQUE NOT NULL,  -- BSE/NSE Broadcast Sequencer ID
    isin VARCHAR(12) NOT NULL,                           -- International Securities Identification Number
    ticker VARCHAR(20) NOT NULL,                         -- Exchange Scrip Code / Trading Symbol
    company_name VARCHAR(255) NOT NULL,
    event_type VARCHAR(50) NOT NULL,                     -- DEMERGER, BUYBACK, OPEN_OFFER, RIGHTS_ISSUE
    processing_status VARCHAR(50) NOT NULL DEFAULT 'INGESTED',  -- PROCESSING, HUMAN_REVIEW, COMPLETED, FAILED
    raw_document_url TEXT NOT NULL,
    cleaned_markdown_path TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Variable Extractions Table
CREATE TABLE IF NOT EXISTS extracted_variables (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    event_id UUID REFERENCES corporate_action_events(id) ON DELETE CASCADE,
    variable_key VARCHAR(100) NOT NULL,
    extracted_value_json JSONB NOT NULL,
    citation_source_text TEXT NOT NULL,
    char_offset_start INT NOT NULL,
    char_offset_end INT NOT NULL,
    extraction_confidence NUMERIC(4,3) NOT NULL,
    verified_by_human BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- LangGraph State Persistence Checkpoint Store
CREATE TABLE IF NOT EXISTS graph_checkpoints (
    thread_id VARCHAR(255) NOT NULL,
    checkpoint_id VARCHAR(255) NOT NULL,
    parent_id VARCHAR(255),
    checkpoint_data BYTEA NOT NULL,
    metadata_json JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (thread_id, checkpoint_id)
);

-- Operational Audit & Execution Tracking Ledger
CREATE TABLE IF NOT EXISTS operational_audit_logs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    event_id UUID REFERENCES corporate_action_events(id) ON DELETE CASCADE,
    node_name VARCHAR(100) NOT NULL,
    agent_type VARCHAR(100) NOT NULL,
    tokens_consumed_input INT DEFAULT 0,
    tokens_consumed_output INT DEFAULT 0,
    execution_cost NUMERIC(10,6) DEFAULT 0.000000,
    tool_calls_json JSONB DEFAULT '[]'::jsonb,
    node_execution_latency_ms INT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Human Correction History (Feeds Long-Term Memory)
CREATE TABLE IF NOT EXISTS human_corrections (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    event_id UUID REFERENCES corporate_action_events(id) ON DELETE CASCADE,
    variable_key VARCHAR(100) NOT NULL,
    original_value JSONB NOT NULL,
    corrected_value JSONB NOT NULL,
    correction_reason TEXT NOT NULL,
    corrected_by VARCHAR(100) NOT NULL,
    correction_embedded BOOLEAN DEFAULT FALSE,  -- Tracks if correction was vectorized
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Challenge Mitigations Registry
CREATE TABLE IF NOT EXISTS challenge_mitigations (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    challenge_key VARCHAR(100) UNIQUE NOT NULL,
    challenge_description TEXT NOT NULL,
    mitigation_steps JSONB NOT NULL,
    applies_to_agent VARCHAR(100) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_corp_action_ticker ON corporate_action_events(ticker);
CREATE INDEX IF NOT EXISTS idx_corp_action_status ON corporate_action_events(processing_status);
CREATE INDEX IF NOT EXISTS idx_extracted_vars_lookup ON extracted_variables(event_id, variable_key);
CREATE INDEX IF NOT EXISTS idx_audit_log_event ON operational_audit_logs(event_id);
CREATE INDEX IF NOT EXISTS idx_corrections_event ON human_corrections(event_id);
