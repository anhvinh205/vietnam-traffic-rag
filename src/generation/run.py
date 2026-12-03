"""Chạy pipeline RAG đầy đủ (truy xuất + sinh câu trả lời + chấm điểm lớp sinh), hỗ trợ resume qua .jsonl và ablation.

Ví dụ chạy trên dev với Gemini free tier:
    $env:GEMINI_API_KEY = "..."
    python -m src.generation.run --retriever hybrid --temporal --split dev
"""
import argparse
import datetime
import json
import hashlib
import logging
from pathlib import Path

from src.config import load_config
from src.eval.generation import evaluate_generation, result_validity
from src.generation.llm import FreeTierLLM, llm_error_message, prompt_hash
from src.generation.prompt import build_messages, compact_replacements, extract_as_of
from src.retrieval.amendments import build_graph, wrap_temporal
from src.retrieval.corpus import corpus_sha256, load_corpus
from src.retrieval.retrievers import BM25Retriever, DenseRetriever, HybridRetriever


def _build_retriever(cfg, corpus, name, temporal=False):
    bm = BM25Retriever(corpus, cfg)
    if name == "bm25":
        r = bm
    else:
        dn = DenseRetriever(corpus, cfg, cache_dir=cfg.get("artifacts_dir"))
        r = dn if name == "dense" else HybridRetriever(bm, dn, **cfg["hybrid"])
    return wrap_temporal(r, cfg, corpus) if temporal else r


def _load_resumed(jsonl_path):
    done = {}
    if jsonl_path and Path(jsonl_path).exists():
        with open(jsonl_path, "rb") as f:
            for line_no, line in enumerate(f, 1):
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except (ValueError, UnicodeError):
                    logging.getLogger(__name__).warning("Bỏ qua dòng JSONL hỏng %s:%d", jsonl_path, line_no)
                    continue
                if isinstance(rec, dict) and rec.get("id") and not result_validity(rec):
                    done[rec["id"]] = rec
    return done


def _sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _invalid_counts(results):
    """Đếm kết quả không hợp lệ theo lý do (error / truncated / blocked / empty) để thấy ngay khi chạy xong."""
    out = {}
    for r in results.values():
        why = result_validity(r)
        if why:
            out[why] = out.get(why, 0) + 1
    return out


def run(
    cfg,
    retriever="hybrid",
    temporal=True,
    split="dev",
    allow_test=False,
    llm=None,
    dry_run=False,
    limit=None,
    out_dir=None,
    include_status=True,
    superseded_context=None,
    top_k=None,
    resume_jsonl=None,
    use_cache=True,
):
    if split in ("test", "all") and not allow_test:
        raise SystemExit("Tập test đã dùng để kiểm chứng retrieval; chỉ chạy kiểm tra phụ sau khi chỉnh xong trên dev (--allow-test).")
    qs = [json.loads(l) for l in open(cfg["eval"]["questions"], encoding="utf-8")]
    qs = [q for q in qs if split == "all" or q.get("split") == split]
    if limit:
        qs = qs[:limit]

    corpus = load_corpus(cfg)
    chunk_map = {c["id"]: c for c in corpus}
    graph = build_graph(cfg, corpus)
    ret = _build_retriever(cfg, corpus, retriever, temporal=temporal)

    gcfg = cfg.get("generation", {})
    k = top_k or gcfg.get("top_k", 12)
    sup_ctx = superseded_context or gcfg.get("superseded_context", "compact")
    structured = bool(gcfg.get("structured_output", True))
    if llm is None and not dry_run:
        llm = FreeTierLLM(
            provider=gcfg.get("provider", "gemini"),
            model=gcfg.get("model", "gemini-2.5-flash"),
            base_url=gcfg.get("base_url", ""),
            temperature=gcfg.get("temperature", 0.0),
            max_tokens=gcfg.get("max_tokens", 1024),
            thinking_budget=gcfg.get("thinking_budget", 0),
            structured_output=structured,
            delay_s=gcfg.get("delay_s", 4.0),
            cache_dir=(gcfg.get("cache_dir", "artifacts/llm_cache") if use_cache else None),
        )

    out = Path(out_dir or cfg["runs_dir"])
    out.mkdir(parents=True, exist_ok=True)
    tag = "dryrun" if dry_run else gcfg.get("model", "llm").replace("/", "_")
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
    stem = f"{ts}_gen_{ret.name}_{tag}_{split}"
    jsonl_path = Path(resume_jsonl) if resume_jsonl else (out / f"{stem}.jsonl")
    previous = _load_resumed(jsonl_path) if resume_jsonl and not dry_run else {}
    results = {}
    corpus_hash = corpus_sha256(corpus)
    provider = getattr(llm, "provider", gcfg.get("provider", "gemini"))
    model = getattr(llm, "model", gcfg.get("model", "llm"))
    run_key = hashlib.sha256(json.dumps([corpus_hash, cfg, ret.name, split, k, include_status, sup_ctx],
                                        sort_keys=True, default=str).encode()).hexdigest()
    if resume_jsonl and jsonl_path.exists() and jsonl_path.stat().st_size:
        with jsonl_path.open("rb+") as tail:
            tail.seek(-1, 2)
            if tail.read(1) != b"\n":
                tail.write(b"\n")

    with open(jsonl_path, "a", encoding="utf-8") as jf:
        for q in qs:
            qid = q["id"]
            as_of = q.get("as_of") or extract_as_of(q["question"])
            hits = ret.search(q["question"], k, as_of=as_of)
            sys_p, usr_p = build_messages(
                q["question"], hits, chunk_map, as_of=as_of,
                include_status=include_status, superseded_context=sup_ctx, structured_output=structured,
            )
            signature = prompt_hash(provider, model, getattr(llm, "temperature", gcfg.get("temperature")),
                                    getattr(llm, "thinking_budget", gcfg.get("thinking_budget")), structured,
                                    sys_p, usr_p, getattr(llm, "max_tokens", gcfg.get("max_tokens")),
                                    getattr(llm, "base_url", gcfg.get("base_url", "")))
            saved = previous.get(qid, {})
            present_ids = {h["id"] for h in hits}
            body_ids = [h["id"] for h in hits if not compact_replacements(h, present_ids, sup_ctx)]
            if saved.get("run_key") == run_key and saved.get("request_signature") == signature:
                saved["context_body_ids"] = body_ids
                results[qid] = saved
                continue
            hit_meta = [
                {k_: h[k_] for k_ in ("id", "score", "status", "effective_from", "applies_from", "amended_by", "replaced_by", "explained_by") if k_ in h}
                for h in hits
            ]
            if dry_run:
                rec = {
                    "id": qid, "question": q["question"], "as_of": as_of,
                    "answer": f"[DRY-RUN prompt_chars={len(usr_p)}]",
                    "citations": None, "refused": None, "caveats": [],
                    "retrieved_ids": [h["id"] for h in hits], "hits": hit_meta,
                    "finish_reason": "DRY_RUN", "usage": {}, "latency_ms": 0.0,
                    "prompt_sha256": None, "cached": False, "error": None,
                }
            else:
                try:
                    resp = llm.call(sys_p, usr_p)
                    p = resp["parsed"]
                    rec = {
                        "id": qid, "question": q["question"], "as_of": as_of,
                        "answer": p["answer"], "citations": p["citations"],
                        "refused": p["refused"], "caveats": p["caveats"], "json_ok": p["json_ok"],
                        "retrieved_ids": [h["id"] for h in hits], "hits": hit_meta,
                        "finish_reason": resp["finish_reason"], "usage": resp["usage"],
                        "latency_ms": resp["latency_ms"], "prompt_sha256": resp["prompt_sha256"],
                        "cached": resp["cached"], "error": None, "structured": structured,
                    }
                except Exception as exc:
                    rec = {
                        "id": qid, "question": q["question"], "as_of": as_of,
                        "answer": "", "citations": None, "refused": None, "caveats": [],
                        "retrieved_ids": [h["id"] for h in hits], "hits": hit_meta,
                        "finish_reason": "ERROR", "usage": {}, "latency_ms": 0.0,
                        "prompt_sha256": None, "cached": False, "error": llm_error_message(exc, llm),
                    }
            rec.update(run_key=run_key, request_signature=signature, context_body_ids=body_ids)
            results[qid] = rec
            jf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            jf.flush()

    eval_report = None if dry_run else evaluate_generation(qs, results, graph)
    fn = out / f"{stem}.json"
    summary = {
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "retriever": ret.name,
        "provider": provider,
        "model": model,
        "split": split,
        "split_note": "Kiểm tra phụ (tập test đã dùng cho retrieval; chú ý khoảng tin cậy vì mẫu nhỏ)." if split in ("test", "all") else "Tập phát triển chính.",
        "n_questions": len(qs),
        "questions_sha256": _sha256_file(cfg["eval"]["questions"]),
        "corpus_sha256": corpus_sha256(corpus),
        "n_chunks": len(corpus),
        "n_errors": sum(bool(r.get("error")) for r in results.values()),
        "invalid_counts": _invalid_counts(results),
        "top_k": k,
        "include_status": include_status,
        "superseded_context": sup_ctx,
        "dry_run": dry_run,
        "jsonl_log": str(jsonl_path),
        "generation_eval": eval_report,
        "per_question": results,
    }
    fn.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary, fn


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/baseline.yaml")
    ap.add_argument("--retriever", default="hybrid", choices=["bm25", "dense", "hybrid"])
    ap.add_argument("--temporal", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--status-flags", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--superseded-context", default=None, choices=["compact", "full"])
    ap.add_argument("--top-k", type=int, default=None)
    ap.add_argument("--split", default="dev", choices=["dev", "test", "all"])
    ap.add_argument("--allow-test", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--resume", default=None, help="Đường dẫn file .jsonl để chạy tiếp các câu còn thiếu/lỗi")
    ap.add_argument("--no-cache", action="store_true")
    a = ap.parse_args()
    summary, fn = run(
        load_config(a.config), a.retriever, a.temporal, a.split, a.allow_test,
        dry_run=a.dry_run, limit=a.limit, include_status=a.status_flags,
        superseded_context=a.superseded_context, top_k=a.top_k,
        resume_jsonl=a.resume, use_cache=(not a.no_cache),
    )
    print(f"-> {fn} (errors={summary['n_errors']})")
    if not summary["dry_run"] and summary["invalid_counts"]:
        print(f"CẢNH BÁO: {sum(summary['invalid_counts'].values())} câu không hợp lệ {summary['invalid_counts']}: đã loại khỏi mẫu số; "
              f"chạy lại với --resume {summary['jsonl_log']} để thử gọi lại các câu này.")
    if summary["generation_eval"]:
        print(json.dumps(summary["generation_eval"], ensure_ascii=False, indent=2))
