-- Document Chunks for BM25 and Relational Storage
CREATE TABLE IF NOT EXISTS document_chunks (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    event_id UUID REFERENCES corporate_action_events(id) ON DELETE CASCADE,
    chunk_index INT NOT NULL,
    text_content TEXT NOT NULL,
    token_count INT NOT NULL,
    char_offset_start INT NOT NULL,
    char_offset_end INT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Full-text search index for BM25
ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS search_vector tsvector GENERATED ALWAYS AS (to_tsvector('english', text_content)) STORED;
CREATE INDEX IF NOT EXISTS idx_document_chunks_search ON document_chunks USING GIN(search_vector);

-- Offset mappings to map markdown back to PDF
CREATE TABLE IF NOT EXISTS offset_mappings (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    chunk_id UUID REFERENCES document_chunks(id) ON DELETE CASCADE,
    markdown_char_start INT NOT NULL,
    markdown_char_end INT NOT NULL,
    pdf_char_start INT NOT NULL,
    pdf_char_end INT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_document_chunks_event ON document_chunks(event_id);
