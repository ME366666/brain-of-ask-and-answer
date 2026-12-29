CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE knowledge_chunk_vector (
    id bigserial PRIMARY KEY,
    chunk_id integer NOT NULL UNIQUE,
    kb_id integer NOT NULL,
    document_id integer,
    parent_chunk_id integer,
    chunk_type varchar(20),
    title_path varchar(500),
    content text,
    embedding vector(1024),
    create_time timestamp DEFAULT CURRENT_TIMESTAMP,
    update_time timestamp DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_knowledge_chunk_vector_doc ON knowledge_chunk_vector (document_id);
CREATE INDEX idx_knowledge_chunk_vector_kb ON knowledge_chunk_vector (kb_id, chunk_type);
CREATE INDEX idx_knowledge_chunk_vector_embedding ON knowledge_chunk_vector
    USING ivfflat (embedding vector_cosine_ops) WITH (lists=100);

-- Local text features are deliberately isolated from text-embedding-v4.
CREATE TABLE demo_chunk_vector (
    chunk_id integer PRIMARY KEY,
    kb_id integer NOT NULL,
    document_id integer NOT NULL,
    content text NOT NULL,
    embedding vector(1024) NOT NULL
);
