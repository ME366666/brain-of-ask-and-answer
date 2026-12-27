-- 已有数据库也可单独执行。按授权库与版本精确计算余弦距离。
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS qa_bge_chunks (
  tenant_id text NOT NULL,
  kb_id text NOT NULL,
  model_version text NOT NULL,
  snapshot text NOT NULL,
  ordinal integer NOT NULL,
  doc_id text NOT NULL,
  chunk_id text NOT NULL,
  embedding vector(512) NOT NULL,
  PRIMARY KEY (tenant_id, kb_id, model_version, doc_id, chunk_id),
  UNIQUE (tenant_id, kb_id, model_version, ordinal)
);
