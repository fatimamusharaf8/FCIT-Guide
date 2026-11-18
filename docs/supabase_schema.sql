-- ============================================================
-- FCIT Guide: Supabase PostgreSQL + pgvector Schema
-- Execute this script in your Supabase SQL Editor
-- ============================================================

-- 1. Enable the pgvector extension
CREATE EXTENSION IF NOT EXISTS vector;

-- 2. Knowledge chunks table (shared, read-only for public)
CREATE TABLE IF NOT EXISTS knowledge_chunks (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    chunk_id          TEXT UNIQUE NOT NULL,
    text              TEXT NOT NULL,
    raw_text          TEXT NOT NULL,
    embedding         VECTOR(384),
    url               TEXT,
    title             TEXT,
    department        TEXT,
    program           TEXT,
    degree_level      TEXT,
    doc_type          TEXT,
    academic_session  TEXT,
    chunk_index       INT,
    total_chunks      INT,
    scrape_date       DATE,
    content_hash      TEXT,
    created_at        TIMESTAMPTZ DEFAULT NOW()
);

-- 3. HNSW vector index for high-speed cosine similarity search
CREATE INDEX IF NOT EXISTS knowledge_chunks_embedding_hnsw_idx
    ON knowledge_chunks
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- 4. Fast metadata filtering indexes
CREATE INDEX IF NOT EXISTS knowledge_chunks_department_idx ON knowledge_chunks (department);
CREATE INDEX IF NOT EXISTS knowledge_chunks_doc_type_idx ON knowledge_chunks (doc_type);
CREATE INDEX IF NOT EXISTS knowledge_chunks_degree_level_idx ON knowledge_chunks (degree_level);

-- 5. Row Level Security: public read access
ALTER TABLE knowledge_chunks ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Public read knowledge chunks"
    ON knowledge_chunks
    FOR SELECT
    USING (true);

-- 6. RPC Function for cosine similarity matching
CREATE OR REPLACE FUNCTION match_knowledge_chunks(
    query_embedding  VECTOR(384),
    match_count      INT DEFAULT 6,
    threshold        FLOAT DEFAULT 0.35
)
RETURNS TABLE (
    chunk_id         TEXT,
    raw_text         TEXT,
    title            TEXT,
    url              TEXT,
    department       TEXT,
    program          TEXT,
    degree_level     TEXT,
    doc_type         TEXT,
    academic_session TEXT,
    similarity       FLOAT
)
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
BEGIN
    RETURN QUERY
    SELECT
        kc.chunk_id,
        kc.raw_text,
        kc.title,
        kc.url,
        kc.department,
        kc.program,
        kc.degree_level,
        kc.doc_type,
        kc.academic_session,
        (1 - (kc.embedding <=> query_embedding))::FLOAT AS similarity
    FROM knowledge_chunks kc
    WHERE (1 - (kc.embedding <=> query_embedding)) >= threshold
    ORDER BY kc.embedding <=> query_embedding
    LIMIT match_count;
END;
$$;

-- ============================================================
-- Phase 5: Conversations & Messages Schema (RLS Enforced)
-- ============================================================

CREATE TABLE IF NOT EXISTS conversations (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID REFERENCES auth.users(id) ON DELETE CASCADE,
    title       TEXT DEFAULT 'New Conversation',
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    updated_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS messages (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id  UUID REFERENCES conversations(id) ON DELETE CASCADE,
    role             TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content          TEXT NOT NULL,
    sources          JSONB DEFAULT '[]'::jsonb,
    created_at       TIMESTAMPTZ DEFAULT NOW()
);

ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE messages ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users access own conversations"
    ON conversations
    FOR ALL
    USING (auth.uid() = user_id);

CREATE POLICY "Users access messages in own conversations"
    ON messages
    FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM conversations c
            WHERE c.id = messages.conversation_id
            AND c.user_id = auth.uid()
        )
    );
