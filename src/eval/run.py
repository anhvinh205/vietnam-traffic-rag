"""Chạy một retriever trên eval và ghi kết quả vào runs/. Mặc định CHỈ chạy tập dev; tập test bị khoá.
python -m src.eval.run --retriever bm25 --split dev"""
import argparse
import datetime
import hashlib
import json
import pickle
import statistics
import time
from pathlib import Path
from src.config import load_config
from src.retrieval.corpus import load_corpus, corpus_sha256
from src.retrieval.retrievers import BM25Retriever, DenseRetriever, HybridRetriever
from src.eval.metrics import retrieval_metrics, by_type, best_rank

def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def run(cfg, retriever="bm25", split=None, allow_test=False, out_dir=None, encoder=None, config_path=None, temporal=False):
    split = split or cfg["eval"]["default_split"]
    if split in ("test", "all") and not allow_test:
        raise SystemExit("Tập test đang bị khoá. Chỉ chạy khi báo cáo cuối: thêm --allow-test.")
    qpath = cfg["eval"]["questions"]
    qs = [json.loads(l) for l in open(qpath, encoding="utf-8")]
    qs = [q for q in qs if split == "all" or q.get("split") == split]
    corpus = load_corpus(cfg)
    k = cfg["retrieval"]["top_k"]; ks = tuple(cfg["eval"]["ks"])

    t0 = time.perf_counter()
    bm = BM25Retriever(corpus, cfg)
    if retriever == "bm25": r = bm
    else:
        dn = DenseRetriever(corpus, cfg, encoder=encoder, cache_dir=cfg.get("artifacts_dir"))
        r = dn if retriever == "dense" else HybridRetriever(bm, dn, **cfg["hybrid"])
    if temporal:
        from src.retrieval.amendments import wrap_temporal
        r = wrap_temporal(r, cfg, corpus)
    build_s = time.perf_counter() - t0

    results, lat = {}, []
    for q in qs:
        t = time.perf_counter()
        hits = r.search(q["question"], k, as_of=q.get("as_of"))
        lat.append((time.perf_counter() - t) * 1000)
        results[q["id"]] = {"retrieved": hits}

    metrics = {}
    for level in ("chunk", "dieu"):
        metrics[level] = {"all": retrieval_metrics(qs, results, ks, level),
                          "by_type": by_type(qs, results, lambda g, res, lv=level: retrieval_metrics(g, res, ks, lv))}
    # gold có truy xuất được không (reachability): hạng tốt nhất của bất kỳ gold nào; None = không có trong top_k
    reach = []
    for q in qs:
        if not q["gold_refs"]: continue
        for level in ("chunk", "dieu"):
            reach.append({"id": q["id"], "type": q["type"], "level": level, "best_gold_rank": best_rank(q, results[q["id"]]["retrieved"], level)})
    misses = sorted({x["id"] for x in reach if x["level"] == "chunk" and x["best_gold_rank"] is None})

    index_bytes = len(pickle.dumps(getattr(bm.index, "__dict__", {}), protocol=4))
    statuses = {q.get("status", "draft_unreviewed") for q in qs}
    eval_status = "reviewed" if statuses == {"reviewed"} else "draft_unreviewed: số liệu tạm thời, chưa dùng để so sánh phương pháp hay chỉnh tham số"
    summary = {
        "eval_status": eval_status,
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "retriever": r.name, "split": split, "n_questions": len(qs), "n_with_gold": sum(bool(q["gold_refs"]) for q in qs),
        "questions_sha256": sha256_file(qpath), "corpus_sha256": corpus_sha256(corpus), "n_chunks": len(corpus),
        "config": cfg, "config_path": config_path,
        "metrics": metrics, "gold_missed_in_top_k": misses, "reachability": reach,
        "latency_ms": {"median": round(statistics.median(lat), 2), "p95": round(sorted(lat)[max(int(len(lat) * 0.95) - 1, 0)], 2), "n": len(lat)},
        "index_build_seconds": round(build_s, 3), "bm25_index_mb": round(index_bytes / 1e6, 3),
        "per_question": {q["id"]: {"type": q["type"], "retrieved_top10": [{k_: h[k_] for k_ in ("id", "score")} for h in results[q["id"]]["retrieved"][:10]]} for q in qs},
    }
    out = Path(out_dir or cfg["runs_dir"]); out.mkdir(parents=True, exist_ok=True)
    fn = out / f"{datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')[:-3]}_{r.name}_{split}.json"   # có mili giây: hai lần chạy trong cùng một giây không ghi đè nhau
    fn.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary, fn

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/baseline.yaml"); ap.add_argument("--retriever", default="bm25", choices=["bm25", "dense", "hybrid"])
    ap.add_argument("--split", default=None, choices=["dev", "test", "all"]); ap.add_argument("--allow-test", action="store_true")
    ap.add_argument("--temporal", action="store_true", help="bọc retriever bằng lọc/đánh dấu theo as_of (src/retrieval/amendments.py)")
    a = ap.parse_args()
    s, fn = run(load_config(a.config), a.retriever, a.split, a.allow_test, config_path=a.config, temporal=a.temporal)
    m = s["metrics"]
    print(f"[{s['eval_status']}]\nretriever={s['retriever']} split={s['split']} câu={s['n_questions']} (có gold: {s['n_with_gold']}) chunk={s['n_chunks']}")
    for lv in ("chunk", "dieu"):
        a_ = m[lv]["all"]; print(f"  mức {lv:5s}: " + " ".join(f"{k}={v}" for k, v in a_.items() if k != "n"))
    print(f"  gold không có trong top-{s['config']['retrieval']['top_k']} (mức chunk): {s['gold_missed_in_top_k']}")
    print(f"  độ trễ ms: {s['latency_ms']} | build index: {s['index_build_seconds']}s | BM25 index: {s['bm25_index_mb']} MB\n  -> {fn}")
