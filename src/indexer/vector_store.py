import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone

from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings

from src.indexer.chunker import TextChunk


@dataclass
class SearchResult:
    text: str
    page_id: str
    page_title: str
    section_name: str
    notebook_name: str
    web_url: str
    relevance_score: float
    chunk_index: int


class OneNoteVectorStore:
    _STATS_FILE = "index_stats.json"

    def __init__(
        self,
        store_path: str,
        embedding_model: str = "Qwen/Qwen3-Embedding-0.6B",
        top_k: int = 5,
    ):
        self._store_path = store_path
        self._top_k = top_k
        cache_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".model_cache")
        self._embeddings = HuggingFaceEmbeddings(
            model_name=embedding_model,
            model_kwargs={"device": "mps"},
            encode_kwargs={"normalize_embeddings": True},
            cache_folder=cache_dir,
        )
        self._store: FAISS | None = None

    def build(self, chunks: list[TextChunk]) -> None:
        if not chunks:
            raise ValueError("No chunks provided to build the index.")

        print(f"Building index from {len(chunks)} chunks...")
        documents = [
            Document(page_content=chunk.text, metadata=chunk.metadata)
            for chunk in chunks
        ]

        batch_size = 50
        if len(documents) <= batch_size:
            self._store = FAISS.from_documents(documents, self._embeddings)
        else:
            print(f"Processing in batches of {batch_size}...")
            self._store = FAISS.from_documents(documents[:batch_size], self._embeddings)
            for i in range(batch_size, len(documents), batch_size):
                batch = documents[i: i + batch_size]
                batch_store = FAISS.from_documents(batch, self._embeddings)
                self._store.merge_from(batch_store)
                processed = min(i + batch_size, len(documents))
                print(f"  Embedded {processed}/{len(documents)} chunks")

        os.makedirs(self._store_path, exist_ok=True)
        self._store.save_local(self._store_path)
        self._save_stats(len(chunks))
        print(f"Index saved to {self._store_path}")

    def load(self) -> bool:
        index_file = os.path.join(self._store_path, "index.faiss")
        if not os.path.exists(index_file):
            return False
        self._store = FAISS.load_local(
            self._store_path,
            self._embeddings,
            allow_dangerous_deserialization=True,
        )
        return True

    def search(self, query: str, top_k: int = None) -> list[SearchResult]:
        if self._store is None:
            raise RuntimeError("Vector store not loaded. Call build() or load() first.")

        k = top_k or self._top_k
        docs_with_scores = self._store.similarity_search_with_score(query, k=k)

        results = []
        for doc, score in docs_with_scores:
            m = doc.metadata
            results.append(
                SearchResult(
                    text=doc.page_content,
                    page_id=m.get("page_id", ""),
                    page_title=m.get("title", ""),
                    section_name=m.get("section_name", ""),
                    notebook_name=m.get("notebook_name", ""),
                    web_url=m.get("web_url", ""),
                    relevance_score=float(score),
                    chunk_index=m.get("chunk_index", 0),
                )
            )
        return results

    def is_built(self) -> bool:
        return os.path.exists(os.path.join(self._store_path, "index.faiss"))

    def get_stats(self) -> dict:
        stats_path = os.path.join(self._store_path, self._STATS_FILE)
        if os.path.exists(stats_path):
            with open(stats_path) as f:
                return json.load(f)
        return {"total_chunks": 0, "last_built": None}

    def _save_stats(self, total_chunks: int) -> None:
        stats = {
            "total_chunks": total_chunks,
            "last_built": datetime.now(timezone.utc).isoformat(),
        }
        with open(os.path.join(self._store_path, self._STATS_FILE), "w") as f:
            json.dump(stats, f, indent=2)
