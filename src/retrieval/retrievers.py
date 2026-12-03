import re
import zipfile
from src.retrieval.bm25 import BM25
from src.retrieval.dense import DenseIndex, SentenceTransformerEncoder
from src.retrieval.fusion import rrf
from src.retrieval.tokenize import tokenize
from src.retrieval.corpus import corpus_sha256
from src.retrieval.query import expand_query

def _hit(c, score):
    return {"id": c["id"], "doc": c["doc"], "dieu": c["dieu"], "khoan": c["khoan"], "diem": c["diem"], "score": round(float(score), 6)}

class BM25Retriever:
    name = "bm25"
    def __init__(self, corpus, cfg):
        t = cfg["tokenizer"]; self.mode, self.sa = t["mode"], t.get("strip_accents", False)
        self.corpus = corpus
        self.expand = cfg.get("query", {}).get("expand", False)
        self.index = BM25(**cfg["bm25"]).fit([tokenize(c["index_text"], self.mode, self.sa) for c in corpus])

    def search(self, query, k=10, as_of=None):
        """as_of được nhận nhưng baseline CHƯA dùng (chưa lọc theo hiệu lực): đây là giới hạn đã biết, đo ở câu loại `temporal`."""
        q = expand_query(query) if self.expand else query
        return [_hit(self.corpus[i], s) for i, s in self.index.search(tokenize(q, self.mode, self.sa), k)]

class DenseRetriever:
    name = "dense"
    def __init__(self, corpus, cfg, encoder=None, cache_dir=None):
        d = cfg["dense"]; self.corpus = corpus
        self.expand = cfg.get("query", {}).get("expand", False)
        enc = encoder or SentenceTransformerEncoder(d["model"], d.get("batch_size", 32))
        self.index = DenseIndex(enc, d["model"], d.get("query_prefix", ""), d.get("passage_prefix", ""))
        sha = corpus_sha256(corpus)
        slug = re.sub(r"[^\w.-]+", "_", d["model"])
        self.cache = None if cache_dir is None else f"{cache_dir}/dense/{slug}"
        if self.cache:
            try:
                self.index.load(self.cache, sha, len(corpus))
                return
            except (FileNotFoundError, ValueError, EOFError, KeyError, zipfile.BadZipFile):
                pass
        self.index.build([c["index_text"] for c in corpus])
        if self.cache:
            self.index.save(self.cache, sha)

    def search(self, query, k=10, as_of=None):
        q = expand_query(query) if self.expand else query
        return [_hit(self.corpus[i], s) for i, s in self.index.search(q, k)]

class HybridRetriever:
    name = "hybrid"
    def __init__(self, bm25, dense, rrf_k=60, depth=50):
        self.bm25, self.dense, self.rrf_k, self.depth = bm25, dense, rrf_k, depth

    def search(self, query, k=10, as_of=None):
        a, b = self.bm25.search(query, self.depth), self.dense.search(query, self.depth)
        by_id = {h["id"]: h for h in a + b}
        fused = rrf([[h["id"] for h in a], [h["id"] for h in b]], self.rrf_k, k)
        return [dict(by_id[i], score=round(s, 6)) for i, s in fused]
