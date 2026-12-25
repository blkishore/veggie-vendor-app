-- Titan Text Embeddings V2 uses 256 dimensions for pgvector retrieval.
ALTER TABLE knowledge_chunks ADD COLUMN embedding_vec_256 VECTOR(256);
