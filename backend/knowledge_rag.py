"""Hybrid RAG pipeline: chunking + dense embeddings + full-text BM25/FTS +
Reciprocal Rank Fusion (RRF), supporting PostgreSQL pgvector in Docker and
zero-dependency SQLite/pure-Python locally."""
import hashlib
import json
import math
import os
import re
from typing import Iterable

from sqlalchemy import text

from models import KnowledgeChunk, db
from pii_guard import mask_pii

EMBEDDING_DIM = 128
BEDROCK_EMBEDDING_DIM = 256

PRODUCE_KNOWLEDGE_DOCS = [
    {
        "doc_id": "guide-tomato",
        "title": "Tomato Handling & Spoilage Guide",
        "category": "storage",
        "body": (
            "Tomatoes (thakkali, tamatar) spoil quickly in high humidity or direct sun. "
            "Store ripe tomatoes stem-side down in breathable crates, separate bruised fruit "
            "immediately to prevent ethylene rot spread, and buy 10-15% tighter stock on rainy weekdays. "
            "Sunday morning demand typically rises 30-40%."
        ),
    },
    {
        "doc_id": "guide-onion-potato",
        "title": "Onion & Potato Mandi Buying Strategy",
        "category": "procurement",
        "body": (
            "Onions (vengayam, ulli, pyaz) and potatoes (urulaikizhangu, aloo) have a 7-14 day "
            "ambient shelf life when kept dry and ventilated. Keep them away from moisture to avoid "
            "sprouting and fungal rot. Because spoilage risk is low, vendors can bulk-buy on price dips "
            "without risking heavy unsold losses."
        ),
    },
    {
        "doc_id": "guide-coriander-greens",
        "title": "Coriander & Leafy Greens Freshness Playbook",
        "category": "storage",
        "body": (
            "Coriander (kothamalli, dhania) and leafy bunches lose moisture within 12-18 hours. "
            "Trim stems, wrap loosely in damp muslin cloth, and avoid over-buying beyond confirmed "
            "pre-orders plus 1-day walk-in demand. Unsold coriander has nearly 100% spoilage loss next day."
        ),
    },
    {
        "doc_id": "guide-brinjal-carrot",
        "title": "Brinjal & Carrot Pricing & Shelf Life",
        "category": "storage",
        "body": (
            "Brinjal (kathirikai, baingan, eggplant) bruises easily when stacked deep; keep crates shallow "
            "and target same-day or next-day turnover (2-3 day max shelf life). Carrots (gajar) stay crisp "
            "for 4-6 days when kept cool and misted lightly."
        ),
    },
    {
        "doc_id": "guide-demand-loop",
        "title": "Pre-order & Token Deposit Best Practices",
        "category": "operations",
        "body": (
            "Collect tomorrow's shopping list from regular buyers before 8 PM so morning wholesale mandi "
            "purchases match real demand. Requesting a small UPI token deposit reduces last-minute cancellations "
            "and keeps unsold wastage below 10%."
        ),
    },
]


def chunk_text(body: str, max_chars: int = 260, overlap: int = 40) -> list[str]:
    """Sentence-aware sliding-window chunker for retrieval tuning."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", body.strip()) if s.strip()]
    if not sentences:
        return []
    chunks: list[str] = []
    current = ""
    for sent in sentences:
        if len(current) + len(sent) + 1 <= max_chars:
            current = f"{current} {sent}".strip()
        else:
            if current:
                chunks.append(current)
            tail = current[-overlap:] if overlap and current else ""
            current = f"{tail} {sent}".strip()
    if current:
        chunks.append(current)
    return chunks


def compute_text_embedding(text_val: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Deterministic L2-normalized character 3-gram + word hash embedding.
    Compatible with pgvector cosine distance and offline environments."""
    vec = [0.0] * dim
    norm_text = re.sub(r"[\W_]+", " ", (text_val or "").lower(), flags=re.UNICODE).strip()
    if not norm_text:
        return vec

    tokens = norm_text.split()
    features: list[tuple[str, float]] = [(f"w:{t}", 1.5) for t in tokens]
    padded = f" {norm_text} "
    for i in range(len(padded) - 2):
        features.append((f"c:{padded[i:i + 3]}", 1.0))

    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


def get_embedding_backend() -> dict[str, str | int]:
    model_id = os.environ.get("BEDROCK_EMBEDDING_MODEL_ID", "").strip()
    if model_id:
        return {
            "provider": "aws_bedrock",
            "model": model_id,
            "dimension": BEDROCK_EMBEDDING_DIM,
        }
    return {"provider": "local_hash", "model": "character-word-hash", "dimension": EMBEDDING_DIM}


def compute_embedding(text_val: str) -> list[float]:
    """Create a semantic Bedrock embedding when configured, otherwise use the local vectorizer."""
    backend = get_embedding_backend()
    if backend["provider"] == "local_hash":
        return compute_text_embedding(text_val)

    import boto3

    masked_text, _ = mask_pii(text_val)
    client = boto3.client("bedrock-runtime", region_name=os.environ.get("AWS_REGION", "us-east-1"))
    response = client.invoke_model(
        modelId=str(backend["model"]),
        body=json.dumps({
            "inputText": masked_text,
            "dimensions": BEDROCK_EMBEDDING_DIM,
            "normalize": True,
        }),
    )
    payload = json.loads(response["body"].read().decode("utf-8"))
    embedding = payload.get("embedding")
    if (
        not isinstance(embedding, list)
        or len(embedding) != BEDROCK_EMBEDDING_DIM
        or any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in embedding)
    ):
        raise ValueError(
            f"Bedrock embedding response must contain {BEDROCK_EMBEDDING_DIM} finite numeric values"
        )
    return [float(value) for value in embedding]


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


def _keyword_score(query: str, content: str) -> float:
    q_tokens = set(re.findall(r"\w+", (query or "").lower(), flags=re.UNICODE))
    c_tokens = re.findall(r"\w+", (content or "").lower(), flags=re.UNICODE)
    if not q_tokens or not c_tokens:
        return 0.0
    c_set = set(c_tokens)
    overlap = len(q_tokens & c_set)
    if overlap == 0:
        return 0.0
    # Term-frequency boosted overlap
    tf_boost = sum(min(c_tokens.count(t), 3) for t in q_tokens)
    return (overlap / len(q_tokens)) + 0.1 * tf_boost


def seed_knowledge_base() -> int:
    """Seed built-in knowledge and refresh vectors when the configured backend changes."""
    chunks = KnowledgeChunk.query.order_by(KnowledgeChunk.id.asc()).all()
    dimension = int(get_embedding_backend()["dimension"])
    if chunks and all(len(chunk.embedding or []) == dimension for chunk in chunks):
        return 0

    if chunks:
        embeddings = [
            compute_embedding(f"{chunk.title} {chunk.content}")
            for chunk in chunks
        ]
        for chunk, embedding in zip(chunks, embeddings):
            chunk.embedding = embedding
        added = 0
    else:
        rows = []
        for doc in PRODUCE_KNOWLEDGE_DOCS:
            for idx, chunk_text_value in enumerate(chunk_text(doc["body"])):
                rows.append(KnowledgeChunk(
                    doc_id=doc["doc_id"],
                    chunk_index=idx,
                    title=doc["title"],
                    category=doc["category"],
                    content=chunk_text_value,
                    embedding=compute_embedding(f"{doc['title']} {chunk_text_value}"),
                ))
        db.session.add_all(rows)
        chunks = rows
        added = len(rows)

    db.session.flush()
    if db.engine.dialect.name == "postgresql":
        vector_column = (
            "embedding_vec_256"
            if dimension == BEDROCK_EMBEDDING_DIM
            else "embedding_vec"
        )
        for chunk in chunks:
            vector_literal = "[" + ",".join(str(value) for value in chunk.embedding) + "]"
            db.session.execute(
                text(
                    f"UPDATE knowledge_chunks SET {vector_column} = CAST(:vec AS vector) "
                    "WHERE id = :id"
                ),
                {"vec": vector_literal, "id": chunk.id},
            )
    db.session.commit()
    return added


def reciprocal_rank_fusion(
    dense_ranked: Iterable[tuple[int, float]],
    sparse_ranked: Iterable[tuple[int, float]],
    k: int = 60,
) -> list[tuple[int, float]]:
    """Combine dense vector and sparse full-text rankings using Reciprocal Rank Fusion."""
    scores: dict[int, float] = {}
    for rank, (chunk_id, _score) in enumerate(dense_ranked, start=1):
        scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    for rank, (chunk_id, _score) in enumerate(sparse_ranked, start=1):
        scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: item[1], reverse=True)


def hybrid_search(query: str, top_k: int = 3) -> list[dict]:
    """Run hybrid dense + full-text search with RRF and return ranked citations.
    Uses PostgreSQL pgvector + tsvector when available, with SQLite/Python parity."""
    seed_knowledge_base()
    q_emb = compute_embedding(query)

    dialect = db.engine.dialect.name
    if dialect == "postgresql":
        try:
            vec_literal = "[" + ",".join(str(x) for x in q_emb) + "]"
            vector_column = (
                "embedding_vec_256"
                if len(q_emb) == BEDROCK_EMBEDDING_DIM
                else "embedding_vec"
            )
            sql = text(
                f"""
                WITH dense AS (
                    SELECT id, ROW_NUMBER() OVER (ORDER BY {vector_column} <=> CAST(:vec AS vector)) AS r
                    FROM knowledge_chunks
                    WHERE {vector_column} IS NOT NULL
                    LIMIT 20
                ),
                sparse AS (
                    SELECT id, ROW_NUMBER() OVER (
                        ORDER BY ts_rank_cd(to_tsvector('english', title || ' ' || content), plainto_tsquery('english', :q)) DESC
                    ) AS r
                    FROM knowledge_chunks
                    WHERE to_tsvector('english', title || ' ' || content) @@ plainto_tsquery('english', :q)
                    LIMIT 20
                ),
                rrf AS (
                    SELECT COALESCE(d.id, s.id) AS id,
                           COALESCE(1.0 / (60 + d.r), 0.0) + COALESCE(1.0 / (60 + s.r), 0.0) AS score
                    FROM dense d
                    FULL OUTER JOIN sparse s ON d.id = s.id
                )
                SELECT k.id, k.doc_id, k.title, k.category, k.content, r.score
                FROM rrf r
                JOIN knowledge_chunks k ON k.id = r.id
                ORDER BY r.score DESC
                LIMIT :k
                """
            )
            rows = db.session.execute(sql, {"vec": vec_literal, "q": query, "k": top_k}).fetchall()
            if rows:
                return [
                    {
                        "id": row[0],
                        "doc_id": row[1],
                        "title": row[2],
                        "category": row[3],
                        "content": row[4],
                        "rrf_score": round(float(row[5]), 5),
                        "backend": "pgvector+fts+rrf",
                    }
                    for row in rows
                ]
        except Exception:
            db.session.rollback()

    # Portable Python/SQLite RRF hybrid search (exact same RRF formula)
    chunks = KnowledgeChunk.query.all()
    if not chunks:
        return []

    by_id = {c.id: c for c in chunks}
    dense_scored = sorted(
        ((c.id, _cosine_similarity(q_emb, c.embedding or [])) for c in chunks),
        key=lambda item: item[1],
        reverse=True,
    )
    sparse_scored = sorted(
        (
            (c.id, s)
            for c in chunks
            if (s := _keyword_score(query, f"{c.title} {c.content}")) > 0
        ),
        key=lambda item: item[1],
        reverse=True,
    )

    fused = reciprocal_rank_fusion(dense_scored[:20], sparse_scored[:20])
    results = []
    for chunk_id, rrf_score in fused[:top_k]:
        c = by_id[chunk_id]
        results.append({
            "id": c.id,
            "doc_id": c.doc_id,
            "title": c.title,
            "category": c.category,
            "content": c.content,
            "rrf_score": round(rrf_score, 5),
            "backend": "hybrid_rrf",
        })
    return results
