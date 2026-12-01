# ================================================================
# File: vector_store.py
#
# Purpose:
# Handles storage and retrieval of document embeddings using
# ChromaDB.
#
# Responsibilities:
# - Connect to the ChromaDB vector database.
# - Store document chunks and their embeddings.
# - Store metadata associated with each chunk.
# - Later, perform similarity searches for user questions.
#
# This file keeps vector database operations separate from
# document processing and API route logic.
# ================================================================

import chromadb
import re
from rank_bm25 import BM25Okapi

client = chromadb.PersistentClient(
    path="./chroma_db"
)

collection = client.get_or_create_collection(
    name="enterprise_documents"
)

def add_documents(
    chunks: list[str],
    embeddings: list[list[float]],
    user_id: int,
    filename: str,
    document_id: int
):
    ids = [
        f"{document_id}_{i}"
        for i in range(len(chunks))
    ]

    metadatas = [
        {
            "user_id": str(user_id),
            "document_id": str(document_id),
            "filename": filename
        }
        for _ in chunks
    ]

    collection.add(
        ids=ids,
        documents=chunks,
        embeddings=embeddings,
        metadatas=metadatas
    )

def search_documents(
    query_embedding: list[float],
    user_id: int,
    top_k: int = 5
):
     results = collection.query(
     query_embeddings=[query_embedding],
     n_results=top_k,
     where={
        "user_id": str(user_id)
        }
    )

     return results

def delete_document(document_id: int):
    collection.delete(
        where={
            "document_id": str(document_id)
        }
    )

def _tokenize(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def hybrid_search_documents(
    query: str,
    query_embedding: list[float],
    user_id: int,
    top_k: int = 5,
    candidates: int = 20,
):
    # 1. Vector ranking (meaning)
    vec = collection.query(
        query_embeddings=[query_embedding],
        n_results=candidates,
        where={"user_id": str(user_id)},
    )
    vec_ids = vec["ids"][0]

    # 2. Keyword ranking (BM25) over this user's chunks only
    everything = collection.get(
        where={"user_id": str(user_id)},
        include=["documents", "metadatas"],
    )
    all_ids = everything["ids"]
    all_docs = everything["documents"]
    all_meta = everything["metadatas"]

    if not all_ids:
        return {"documents": [[]], "metadatas": [[]]}

    bm25 = BM25Okapi([_tokenize(d) for d in all_docs])
    scores = bm25.get_scores(_tokenize(query))
    ranked = sorted(range(len(all_ids)), key=lambda i: scores[i], reverse=True)
    bm25_ids = [all_ids[i] for i in ranked[:candidates] if scores[i] > 0]

    # 3. Reciprocal Rank Fusion
    fused = {}
    for ranking in (vec_ids, bm25_ids):
        for rank, chunk_id in enumerate(ranking):
            fused[chunk_id] = fused.get(chunk_id, 0) + 1 / (60 + rank + 1)

    best_ids = sorted(fused, key=fused.get, reverse=True)[:top_k]

    by_id = {cid: (doc, meta) for cid, doc, meta in zip(all_ids, all_docs, all_meta)}
    documents = [by_id[cid][0] for cid in best_ids if cid in by_id]
    metadatas = [by_id[cid][1] for cid in best_ids if cid in by_id]

    return {"documents": [documents], "metadatas": [metadatas]}


def get_user_chunks(user_id: int, limit: int = 12):
    """Return the first `limit` chunks of this user's documents (no search)."""
    results = collection.get(
        where={"user_id": str(user_id)},
        limit=limit,
        include=["documents", "metadatas"],
    )
    return results["documents"], results["metadatas"]

def _scope(user_id: int):
    """A user can see their own chunks and the company-wide shared ones."""
    return {"$or": [{"user_id": str(user_id)}, {"user_id": "shared"}]}