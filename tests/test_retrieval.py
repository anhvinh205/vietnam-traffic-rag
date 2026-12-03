import json
import math
import unicodedata
import zlib
import numpy as np
import pytest
from src.retrieval.tokenize import tokenize
from src.retrieval.bm25 import BM25
from src.retrieval.fusion import rrf
from src.retrieval.corpus import load_corpus, corpus_sha256, chunk_id
from src.retrieval.retrievers import BM25Retriever, DenseRetriever, HybridRetriever
from src.eval import run as runner


class FakeEncoder:
    """Encoder giả, xác định (crc32), chỉ để kiểm thử đường ống: tính cosine, lưu/nạp, kiểm tra metadata."""
    def __init__(self, dim=64):
        self.dim, self.calls = dim, []
    def encode(self, texts):
        self.calls.append(len(texts))
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            for tok in tokenize(t.replace("query: ", "").replace("passage: ", "")):
                out[i, zlib.crc32(tok.encode()) % self.dim] += 1
        n = np.linalg.norm(out, axis=1, keepdims=True); n[n == 0] = 1
        return out / n


def test_tokenize_nfc_nfd_are_equal():
    a = unicodedata.normalize("NFC", "Đèn tín hiệu"); b = unicodedata.normalize("NFD", "Đèn tín hiệu")
    assert a != b and tokenize(a) == tokenize(b)

def test_numbers_normalised_and_amounts_kept():
    assert tokenize("05 mét") == tokenize("5 mét")
    assert "18.000.000" in tokenize("Phạt 18.000.000 đồng")

def test_strip_accents():
    assert tokenize("Đèn đỏ", strip_accents=True) == ["den", "do"]

def test_pyvi_mode_smoke():
    pytest.importorskip("pyvi")
    toks = tokenize("Người lái xe có nồng độ cồn", mode="pyvi")
    assert toks and all(t == t.lower() for t in toks)

def test_bm25_matches_formula():
    bm = BM25(1.5, 0.75).fit([["a", "b"], ["c"]])
    (idx, score), = bm.search(["a"], 5)
    expected = math.log(1 + (2 - 1 + 0.5) / (1 + 0.5)) * 1 * 2.5 / (1 + 1.5 * (1 - 0.75 + 0.75 * 2 / 1.5))
    assert idx == 0 and score == pytest.approx(expected)

def test_bm25_rare_term_beats_common_and_ties_are_stable():
    bm = BM25().fit([["x", "y"], ["x", "z"], ["x", "w"], ["x", "y"]])
    top = bm.search(["x", "z"], 4)
    assert top[0][0] == 1
    tie = bm.search(["x"], 4)
    assert [i for i, _ in tie] == [0, 1, 2, 3]

def test_rrf_orders_by_combined_rank():
    fused = rrf([["a", "b", "c"], ["b", "a", "d"]], k=60)
    assert [i for i, _ in fused][:2] == ["a", "b"] or [i for i, _ in fused][:2] == ["b", "a"]
    assert {i for i, _ in fused} == {"a", "b", "c", "d"}
    assert rrf([["a", "b"], ["b"]], k=60)[0][0] == "b"


@pytest.fixture
def tiny(tmp_path):
    def write(name, rows):
        p = tmp_path / name
        p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8"); return str(p)
    def row(d, k, dm, text, title="Tiêu đề"):
        return {"doc_id": "D", "dieu": d, "khoan": k, "diem": dm, "breadcrumb": f"D > Điều {d}. {title}", "text": text}
    f1 = write("a.jsonl", [row("1", "1", "a", "Phạt tiền từ 18.000.000 đồng vượt đèn tín hiệu", "Xử phạt ô tô"),
                           row("2", "1", None, "Nồng độ cồn vượt quá 80 miligam", "Xử phạt xe máy")])
    f2 = write("b.jsonl", [row("7", "1", None, "Nội dung giao thông bên trong luật sửa đổi"), row("3", "1", None, "Nội dung ngoài phạm vi cư trú")])
    qs = [{"id": "q1", "type": "lookup", "split": "dev", "as_of": "2026-11-22", "question": "vượt đèn tín hiệu phạt bao nhiêu",
           "answer": "", "gold_refs": [{"doc": "A", "dieu": "1", "khoan": "1", "diem": "a"}], "facts": [], "expected_behavior": "answer"},
          {"id": "q2", "type": "lookup", "split": "test", "as_of": "2026-11-22", "question": "nồng độ cồn",
           "answer": "", "gold_refs": [{"doc": "A", "dieu": "2", "khoan": "1", "diem": None}], "facts": [], "expected_behavior": "answer"},
          {"id": "q3", "type": "out_of_corpus", "split": "dev", "as_of": "2026-11-22", "question": "thuế",
           "answer": "", "gold_refs": [], "facts": [], "expected_behavior": "refuse_out_of_corpus"}]
    qf = tmp_path / "q.jsonl"; qf.write_text("\n".join(json.dumps(q, ensure_ascii=False) for q in qs), encoding="utf-8")
    cfg = {"corpus": {"include_breadcrumb": True, "files": [{"doc": "A", "path": f1}, {"doc": "B", "path": f2, "include_dieu": ["7"]}]},
           "tokenizer": {"mode": "syllable", "strip_accents": False}, "bm25": {"k1": 1.5, "b": 0.75},
           "dense": {"model": "fake/model", "query_prefix": "query: ", "passage_prefix": "passage: ", "batch_size": 8},
           "hybrid": {"rrf_k": 60, "depth": 10}, "retrieval": {"top_k": 5},
           "eval": {"questions": str(qf), "default_split": "dev", "ks": [1, 3]}, "runs_dir": str(tmp_path / "runs"), "artifacts_dir": str(tmp_path / "art")}
    return cfg

def test_corpus_filters_dieu_and_builds_ids(tiny):
    c = load_corpus(tiny)
    assert [x["id"] for x in c] == [chunk_id("A", "1", "1", "a"), chunk_id("A", "2", "1", None), chunk_id("B", "7", "1", None)]
    assert "Xử phạt ô tô" in c[0]["index_text"]

def test_breadcrumb_toggle_changes_index_text_and_hash(tiny):
    a = load_corpus(tiny); tiny["corpus"]["include_breadcrumb"] = False; b = load_corpus(tiny)
    assert a[0]["index_text"] != b[0]["index_text"] and corpus_sha256(a) != corpus_sha256(b)

def test_bm25_retriever_finds_expected_chunk(tiny):
    r = BM25Retriever(load_corpus(tiny), tiny)
    assert r.search("vượt đèn tín hiệu", 3, as_of="2026-01-01")[0]["id"] == chunk_id("A", "1", "1", "a")

def test_dense_cache_reuse_and_metadata_mismatch(tiny):
    corpus = load_corpus(tiny); enc = FakeEncoder()
    DenseRetriever(corpus, tiny, encoder=enc, cache_dir=tiny["artifacts_dir"])      # lần đầu: ghi cache embedding
    n_calls = len(enc.calls)
    d2 = DenseRetriever(corpus, tiny, encoder=enc, cache_dir=tiny["artifacts_dir"])
    assert len(enc.calls) == n_calls                       # nạp lại từ cache, không encode lại passage
    assert d2.search("nồng độ cồn", 1)[0]["id"] == chunk_id("A", "2", "1", None)
    tiny["dense"]["query_prefix"] = "q: "
    rebuilt = DenseRetriever(corpus, tiny, encoder=enc, cache_dir=tiny["artifacts_dir"])
    assert rebuilt.index.query_prefix == "q: " and len(enc.calls) > n_calls + 1

def test_hybrid_returns_union_ranked(tiny):
    corpus = load_corpus(tiny)
    h = HybridRetriever(BM25Retriever(corpus, tiny), DenseRetriever(corpus, tiny, encoder=FakeEncoder()), 60, 10)
    out = h.search("vượt đèn tín hiệu", 3)
    assert out[0]["id"] == chunk_id("A", "1", "1", "a") and len(out) <= 3

def test_run_dev_writes_summary_and_test_is_locked(tiny, tmp_path):
    s, fn = runner.run(tiny, "bm25", "dev", out_dir=tmp_path / "out")
    assert fn.exists() and s["split"] == "dev" and s["n_questions"] == 2 and s["n_with_gold"] == 1
    assert s["eval_status"].startswith("draft_unreviewed") and len(s["questions_sha256"]) == 64
    assert s["metrics"]["chunk"]["all"]["hit@1"] == 1.0
    with pytest.raises(SystemExit):
        runner.run(tiny, "bm25", "test", out_dir=tmp_path / "out")
    s2, _ = runner.run(tiny, "bm25", "test", allow_test=True, out_dir=tmp_path / "out")
    assert s2["split"] == "test" and s2["gold_missed_in_top_k"] == []

def test_run_dense_path_with_fake_encoder(tiny, tmp_path):
    s, _ = runner.run(tiny, "hybrid", "dev", out_dir=tmp_path / "out", encoder=FakeEncoder())
    assert s["retriever"] == "hybrid" and s["n_chunks"] == 3


def test_dense_cache_rebuilds_incomplete_matrix(tiny):
    from pathlib import Path
    corpus, encoder = load_corpus(tiny), FakeEncoder()
    args = dict(encoder=encoder, cache_dir=tiny["artifacts_dir"])
    index = DenseRetriever(corpus, tiny, **args)
    archive = Path(index.cache, "index.npz")
    with np.load(archive) as cache:
        metadata = str(cache["metadata"])
    np.savez(archive, metadata=metadata, embeddings=index.index.emb[:1])
    rebuilt = DenseRetriever(corpus, tiny, **args)
    assert len(rebuilt.search("xe máy", len(corpus))) == len(corpus)
    assert encoder.calls.count(len(corpus)) == 2
