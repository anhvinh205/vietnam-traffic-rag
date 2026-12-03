import json
from src.cache_io import atomic_output
from pathlib import Path
import numpy as np

class SentenceTransformerEncoder:
    """Bọc sentence-transformers (import muộn để máy không cài vẫn chạy được BM25). Chuẩn hoá vector -> cosine = tích vô hướng."""
    def __init__(self, model_name, batch_size=32):
        from sentence_transformers import SentenceTransformer
        self.batch_size = batch_size
        self._m = SentenceTransformer(model_name)

    @property
    def dimension(self):
        return self._m.get_sentence_embedding_dimension()

    def encode(self, texts):
        return np.asarray(self._m.encode(texts, batch_size=self.batch_size, normalize_embeddings=True, show_progress_bar=False), dtype=np.float32)

class DenseIndex:
    """Chỉ mục vector. Metadata (model, prefix, corpus_sha256) được lưu cạnh vector và KIỂM TRA khi nạp lại:
    vector của passage và truy vấn phải cùng model + prefix, lệch một trong hai thì kết quả sai mà không báo lỗi."""
    def __init__(self, encoder, model_name, query_prefix="", passage_prefix=""):
        self.encoder, self.model_name = encoder, model_name
        self.query_prefix, self.passage_prefix = query_prefix, passage_prefix
        self.emb = None

    def meta(self, corpus_sha):
        return {"model": self.model_name, "query_prefix": self.query_prefix, "passage_prefix": self.passage_prefix,
                "corpus_sha256": corpus_sha}

    def build(self, texts):
        self.emb = self.encoder.encode([self.passage_prefix + t for t in texts])
        return self

    def search(self, query, top_k=10):
        q = self.encoder.encode([self.query_prefix + query])[0]
        sims = self.emb @ q
        order = np.lexsort((np.arange(len(sims)), -sims))[:top_k]      # hoà điểm: theo thứ tự chunk
        return [(int(i), float(sims[i])) for i in order]

    def save(self, directory, corpus_sha):
        with atomic_output(Path(directory) / "index.npz") as f:
            np.savez(f, embeddings=self.emb, metadata=json.dumps(self.meta(corpus_sha)))

    def load(self, directory, corpus_sha, expected_rows=None):
        d = Path(directory)
        if (d / "index.npz").exists():
            with np.load(d / "index.npz", allow_pickle=False) as cache:
                saved = json.loads(str(cache["metadata"]))
                embeddings = cache["embeddings"]
        else:
            saved = json.loads((d / "meta.json").read_text(encoding="utf-8"))
            embeddings = np.load(d / "emb.npy", allow_pickle=False)
        if saved != self.meta(corpus_sha):
            raise ValueError("Metadata của chỉ mục vector không khớp.")
        width = getattr(self.encoder, "dimension", None)
        if (embeddings.ndim != 2 or not embeddings.shape[1] or
                (expected_rows is not None and len(embeddings) != expected_rows) or
                (width is not None and embeddings.shape[1] != width) or
                embeddings.dtype.kind != "f" or not np.isfinite(embeddings).all()):
            raise ValueError("Ma trận embedding không hợp lệ.")
        self.emb = embeddings
        return self
