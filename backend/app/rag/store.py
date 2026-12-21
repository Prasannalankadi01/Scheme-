"""PDF/JSON ingestion, chunking and local FAISS keyword retrieval."""
import hashlib
import logging
import re
from functools import lru_cache

import faiss
import numpy as np
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from ..catalog import load_schemes
from ..core.config import settings

log = logging.getLogger(__name__)
DIMENSIONS = 1024
STOPWORDS = set(
    "a an and are am as at be by can do does for from get give how i in is it me my of on or "
    "the there their to what which who with you your any some this that have has scheme schemes "
    "yojana".split()
)


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9\u0c00-\u0c7f]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words if w not in STOPWORDS]


def local_embed(texts: list[str]) -> np.ndarray:
    matrix = np.zeros((len(texts), DIMENSIONS), dtype="float32")
    for row, text in enumerate(texts):
        for word in tokenize(text):
            matrix[row, int(hashlib.md5(word.encode()).hexdigest(), 16) % DIMENSIONS] += 1.0
    return matrix


def normalize(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.where(norms == 0, 1, norms)


def scheme_pages(scheme: dict) -> list[tuple[int, str]]:
    """Real PDF pages if the file exists, else pre-extracted pages stored in JSON."""
    pdf = settings.data_dir / "schemes" / scheme["source_document"]
    if pdf.is_file():
        pages = [(n, page.extract_text() or "") for n, page in enumerate(PdfReader(pdf).pages, 1)]
        if not any(text.strip() for _, text in pages):
            log.warning("%s has no extractable text (scanned PDF?)", pdf.name)
        return pages
    if scheme.get("pages"):
        return [(p["page"], p["text"]) for p in scheme.get("pages", [])]
    if not scheme.get("demo"):
        log.debug("No pages or PDF for %s: %s", scheme["id"], pdf.name)
    return []


class VectorStore:
    def __init__(self) -> None:
        splitter = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=120)
        self.chunks: list[dict] = []
        self._first_chunk_by_scheme: dict[str, int] = {}
        self._scheme_index: list[tuple[str, str, str, str, set[str]]] = []

        for scheme in load_schemes().values():
            name_lower = scheme["name"].lower()
            slug_lower = (scheme.get("slug") or scheme["id"]).lower()
            state_lower = scheme["state"].lower()
            self._scheme_index.append((
                scheme["id"],
                name_lower,
                slug_lower,
                state_lower,
                set(tokenize(f"{scheme['name']} {slug_lower}")),
            ))
            for page, text in scheme_pages(scheme):
                for piece in splitter.split_text(text):
                    idx = len(self.chunks)
                    self._first_chunk_by_scheme.setdefault(scheme["id"], idx)
                    self.chunks.append({
                        "scheme_id": scheme["id"],
                        "scheme_name": scheme["name"],
                        "state": scheme["state"],
                        "level": scheme.get("level", "State"),
                        "category": scheme.get("category", "other"),
                        "document": scheme["source_document"],
                        "source_url": scheme.get("official_url"),
                        "page": page,
                        "text": piece,
                        "demo": scheme.get("demo", False),
                    })

        texts = [
            f"{c['scheme_name']}. {c['state']}. {c['category']}. {c['text']}"
            for c in self.chunks
        ]
        matrix = local_embed(texts)
        self.index = faiss.IndexFlatIP(DIMENSIONS)
        if texts:
            self.index.add(normalize(matrix))

    def search(self, query: str, k: int = 12) -> list[dict]:
        """Hybrid local FAISS keyword-hash + exact scheme name/slug/state retrieval."""
        if not self.chunks:
            return []
        q_clean = re.sub(r"\s+", " ", query.strip().lower())
        q_tokens = set(tokenize(query))
        candidates: dict[int, float] = {}

        # 1. Local FAISS cosine similarity over keyword-hashed vectors
        vector = local_embed([query])
        top_n = min(max(k * 4, 80), len(self.chunks))
        scores, ids = self.index.search(normalize(vector), top_n)
        for s, i in zip(scores[0], ids[0]):
            if i >= 0 and s >= 0.03:
                candidates[int(i)] = float(s)

        # 2. Direct scheme name / slug / state matching so exact scheme lookups never miss
        if q_clean or q_tokens:
            for sid, name_lower, slug_lower, state_lower, name_tokens in self._scheme_index:
                chunk_idx = self._first_chunk_by_scheme.get(sid)
                if chunk_idx is None:
                    continue
                boost = 0.0
                if q_clean and len(q_clean) >= 3 and (q_clean in name_lower or q_clean == slug_lower):
                    boost += 0.85
                elif q_tokens:
                    overlap = len(q_tokens & name_tokens)
                    if overlap:
                        boost += 0.35 * (overlap / len(name_tokens or q_tokens))
                        if overlap == len(q_tokens):
                            boost += 0.25
                if state_lower != "all india" and state_lower in q_clean and (boost > 0 or chunk_idx in candidates):
                    boost += 0.20
                if boost > 0:
                    candidates[chunk_idx] = candidates.get(chunk_idx, 0.0) + boost

        ranked = sorted(candidates.items(), key=lambda item: item[1], reverse=True)[:k]
        return [{**self.chunks[idx], "score": round(score, 3)} for idx, score in ranked]


@lru_cache
def get_store() -> VectorStore:
    return VectorStore()


def invalidate_store() -> None:
    """Drop cached FAISS index so added/edited/hidden/deleted schemes take effect immediately."""
    get_store.cache_clear()
