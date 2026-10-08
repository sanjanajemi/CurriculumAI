-- Enable pgvector before the existing Django vector migrations run.
CREATE EXTENSION IF NOT EXISTS vector;
