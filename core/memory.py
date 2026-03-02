"""LanceDB-backed semantic memory for Hal.

Embeddings: sentence-transformers all-MiniLM-L6-v2 (384 dims, local, no API key).
All public methods are async; synchronous calls are wrapped in run_in_executor.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Any, Optional

import pyarrow as pa

# Embedding model — downloaded once to ~/.cache/huggingface/
EMBEDDING_MODEL_NAME = "all-MiniLM-L6-v2"
EMBEDDING_DIM = 384

SCHEMA = pa.schema([
    pa.field("id",              pa.utf8()),
    pa.field("content",         pa.utf8()),
    pa.field("embedding",       pa.list_(pa.float32(), EMBEDDING_DIM)),
    pa.field("type",            pa.utf8()),
    pa.field("source",          pa.utf8()),
    pa.field("tags",            pa.utf8()),
    pa.field("importance",      pa.int32()),
    pa.field("retrieval_count", pa.int32()),
    pa.field("session_id",      pa.utf8()),
    pa.field("created_at",      pa.utf8()),
    pa.field("last_accessed",   pa.utf8()),
    pa.field("expires_at",      pa.utf8()),
])

TABLE_NAME = "memories"

# Module-level model cache — loaded once, shared across all Memory instances
_embedding_model: Any = None


def _get_embedding_model() -> Any:
    global _embedding_model
    if _embedding_model is None:
        from sentence_transformers import SentenceTransformer
        # local_files_only=True prevents any network calls to Hugging Face.
        # The model must already be cached at ~/.cache/huggingface/hub/.
        # Run without this flag once if you need to download a new model.
        _embedding_model = SentenceTransformer(EMBEDDING_MODEL_NAME, local_files_only=True)
    return _embedding_model


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Memory:
    """Async interface to the LanceDB memory store."""

    def __init__(self, db_path: str | Path, model_name: str = EMBEDDING_MODEL_NAME) -> None:
        self._db_path = Path(db_path).expanduser()
        self._model_name = model_name
        self._db: Any = None
        self._table: Any = None

    def _sync_connect(self) -> None:
        import lancedb
        self._db_path.mkdir(parents=True, exist_ok=True)
        self._db = lancedb.connect(str(self._db_path))
        existing = self._db.table_names()
        if TABLE_NAME not in existing:
            self._table = self._db.create_table(TABLE_NAME, schema=SCHEMA)
        else:
            self._table = self._db.open_table(TABLE_NAME)
        # Warm up model on connect so first search isn't slow
        _get_embedding_model()

    async def connect(self) -> None:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._sync_connect)

    def _sync_embed(self, text: str) -> list[float]:
        model = _get_embedding_model()
        return model.encode(text, convert_to_numpy=True).tolist()

    async def _embed(self, text: str) -> list[float]:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, partial(self._sync_embed, text))

    def _sync_store(
        self,
        content: str,
        type: str,
        source: str,
        tags: str,
        importance: int,
        session_id: str,
        expires_at: str,
        embedding: list[float],
    ) -> str:
        record_id = str(uuid.uuid4())
        now = _now_iso()
        row = {
            "id":              record_id,
            "content":         content,
            "embedding":       embedding,
            "type":            type,
            "source":          source,
            "tags":            tags,
            "importance":      importance,
            "retrieval_count": 0,
            "session_id":      session_id,
            "created_at":      now,
            "last_accessed":   now,
            "expires_at":      expires_at,
        }
        self._table.add([row])
        return record_id

    async def store(
        self,
        content: str,
        type: str,
        source: str = "hal",
        tags: str = "",
        importance: int = 5,
        session_id: Optional[str] = None,
        expires_at: Optional[str] = None,
    ) -> str:
        """Embed content and store in LanceDB. Returns UUID."""
        embedding = await self._embed(content)
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            partial(
                self._sync_store,
                content, type, source, tags, importance,
                session_id or "", expires_at or "", embedding,
            ),
        )

    def _sync_search(
        self,
        query_vec: list[float],
        type_filter: Optional[str],
        limit: int,
    ) -> list[dict]:
        query = self._table.search(query_vec).metric("cosine")
        if type_filter:
            query = query.where(f"type = '{type_filter}'")
        return query.limit(limit).to_list()

    def _sync_increment_retrieval(self, ids: list[str]) -> None:
        now = _now_iso()
        df = self._table.to_pandas()
        for record_id in ids:
            mask = df["id"] == record_id
            if mask.any():
                new_count = int(df.loc[mask, "retrieval_count"].iloc[0]) + 1
                self._table.update(
                    where=f"id = '{record_id}'",
                    values={"retrieval_count": new_count, "last_accessed": now},
                )

    async def search(
        self,
        query: str,
        type: Optional[str] = None,
        limit: int = 10,
    ) -> list[dict]:
        """Semantic search. Increments retrieval_count for hits."""
        query_vec = await self._embed(query)
        loop = asyncio.get_running_loop()
        results = await loop.run_in_executor(
            None, partial(self._sync_search, query_vec, type, limit)
        )
        if results:
            ids = [r["id"] for r in results]
            await loop.run_in_executor(
                None, partial(self._sync_increment_retrieval, ids)
            )
        return results

    def _sync_list_recent(self, limit: int) -> list[dict]:
        df = self._table.to_pandas().sort_values("created_at", ascending=False).head(limit)
        return df.to_dict(orient="records")

    async def list_recent(self, limit: int = 20) -> list[dict]:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, partial(self._sync_list_recent, limit))

    def _sync_delete(self, record_id: str) -> bool:
        try:
            self._table.delete(f"id = '{record_id}'")
            return True
        except Exception:
            return False

    async def delete(self, record_id: str) -> bool:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, partial(self._sync_delete, record_id))

    def _sync_stats(self) -> dict:
        df = self._table.to_pandas()
        if df.empty:
            return {"total": 0, "by_type": {}, "oldest": None, "newest": None}
        return {
            "total": len(df),
            "by_type": df.groupby("type").size().to_dict(),
            "oldest": df["created_at"].min(),
            "newest": df["created_at"].max(),
        }

    async def stats(self) -> dict:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._sync_stats)

    async def consolidate(self) -> list[dict]:
        """Return all memories for Claude to analyze."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, lambda: self._table.to_pandas().to_dict(orient="records")
        )

    async def get_conversation_context(
        self,
        channel_id: str,
        user_id: str,
        n: int = 20,
    ) -> list[dict]:
        """Return recent conversation entries as Claude message format."""
        results = await self.search(
            f"conversation with {user_id} on {channel_id}",
            type="conversation",
            limit=n,
        )
        messages = []
        for r in reversed(results):
            role = "user" if r.get("source") == "shane" else "assistant"
            messages.append({"role": role, "content": r["content"]})
        return messages

    async def count(self) -> int:
        s = await self.stats()
        return s["total"]
