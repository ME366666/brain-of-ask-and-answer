-- 独立开发库。演示概念向量有 11 维，切换模型后新建对应维度的表。
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS qa_demo_chunks (
  tenant_id text NOT NULL,
  kb_id text NOT NULL,
  doc_id text NOT NULL,
  chunk_id text NOT NULL,
  embedding vector(11) NOT NULL,
  PRIMARY KEY (tenant_id,kb_id,doc_id,chunk_id)
);
