# Pathyderm database schema

The [SQLAlchemy models](../../src/pathyderm/db/models/) define the schema.
[Alembic](../../db/alembic/versions/) provisions the tables and PostgreSQL
extensions, including full-text, trigram, and per-model HNSW indexes. See the
[migration runbook](../operations.md#migrations) for setup and upgrades.

The tables below are a reference for common application and retrieval queries.

## Application Tables (Public Schema)

These tables manage users, chats, and uploaded files.

### 1. `users`
- `id`: Integer (PK)
- `username`: String
- `email`: String
- `is_admin`: Boolean

### 2. `folders`
- `id`: Integer (PK)
- `user_id`: Integer (FK -> users.id)
- `name`: String
- `created_at`: DateTime

### 3. `documents` (Uploaded Files)
- `id`: Integer (PK)
- `user_id`: Integer (FK -> users.id)
- `folder_id`: Integer (FK -> folders.id)
- `filename`: String (Original filename)
- `file_path`: String (Path on disk)
- `status`: String (e.g., `processing`, `completed`, `failed`, `warning`)
- `processing_meta`: Text (JSON string with processing stats)

### 4. `threads`
- `id`: Integer (PK)
- `uuid`: String (Unique ID for chat thread)
- `title`: String
- `user_id`: Integer (FK -> users.id)

### 5. `chats`
- `id`: Integer (PK)
- `thread_id`: Integer (FK -> threads.id)
- `role`: String ('user' or 'system')
- `message`: Text
- `context`: Text (JSON string of retrieved context chunks)

---

## RAG Engine Tables (Knowledge Graph & Vector Store)

These tables store the actual content, embeddings, and relationships extracted from documents.

### 1. `rag_documents` (Core Document Content)
Stores the full text and metadata of processed documents.
- `namespace`: Text (PK) - Usually the user's workspace or 'default'
- `id`: Text (PK) - Document ID (often same as filename or specific hash)
- `content`: Text - **FULL TEXT OF THE DOCUMENT**
- `meta`: JSONB - Metadata (filename, author, dates, etc.)
- `parent_doc_id`: Integer - Link to `documents.id`

### 2. `chunk_embeddings` (Vector Search)
Stores text chunks and their vector embeddings.
- `namespace`: Text (PK)
- `doc_id`: Text (PK). With `namespace`, references `rag_documents`.
- `chunk_index`: Integer (PK) - Order of chunk in document
- `model_name`: Text (PK) - Embedding model
- `chunk_id`: Text - Unique ID for chunk
- `embedding`: Vector - The vector representation
- `page_number`: Integer - Page number in source PDF
- `meta`: JSONB - Extra info specific to chunk

### 3. `graph_nodes` (Entities)
Stores extracted entities (People, Organizations, Locations, etc.).
- `namespace`: Text (PK)
- `node_id`: Text (PK). The entity name (e.g., `Project Atlas`).
- `data`: JSONB - Attributes (type, description, aliases)

### 4. `graph_edges` (Relationships)
Stores relationships between entities.
- `namespace`: Text (PK)
- `source_id`: Text (PK) - Entity Name
- `target_id`: Text (PK) - Entity Name
- `relation_type`: Text (PK) - e.g., "WORKS_FOR", "REPORTS_TO"
- `data`: JSONB - Attributes (description, weight)

### 5. `graph_node_evidence` & `graph_edge_evidence`
Links graph elements back to specific text chunks.
- `doc_id`: Text
- `chunk_ids`: Array(Text)

---

## HELPFUL QUERIES

**Find a specific document by name:**
```sql
SELECT id, meta->>'filename' AS filename
FROM rag_documents
WHERE meta->>'filename' ILIKE '%term%';
```

**Get full content of a document:**
```sql
SELECT content
FROM rag_documents
WHERE id = 'TARGET_DOC_ID';
```

**Find documents containing a keyword:**
```sql
SELECT namespace, id, title
FROM rag_documents
WHERE content ILIKE '%term%';
```

**List all tables:**
```sql
SELECT table_name
FROM information_schema.tables
WHERE table_schema = 'public';
```
