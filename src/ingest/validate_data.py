"""Kiểm tra toàn vẹn dữ liệu cho CI (mã thoát 1 nếu có vấn đề). Gom và bọc các kiểm tra sẵn có thành MỘT cổng:
  1. kho chunk: đủ 4 văn bản, id không trùng, chunk đủ trường;
  2. data/amendments.csv: mọi vị trí bị sửa tồn tại trong văn bản gốc (src.ingest.check_amendments), cột bắt buộc, ngày hợp lệ;
  3. đồ thị sửa đổi dựng được và không còn mục chưa khớp (nguồn sửa đổi, đích, original_effective, ap_dung_tu_vi_tri);
  4. bộ câu hỏi eval nhất quán với kho chunk, không rò rỉ dev/test (src.eval.check_questions).
    python -m src.ingest.validate_data [--config configs/baseline.yaml]
"""
import argparse
import csv
import re
import json
import sys
from collections import Counter
from pathlib import Path

from src.config import load_config
from src.retrieval.amendments import build_graph, valid_date
from src.retrieval.corpus import corpus_sha256, load_corpus

REQUIRED_CHUNK_KEYS = ("id", "doc", "dieu", "khoan", "diem", "text", "index_text")
REQUIRED_CSV_COLS = ("van_ban_sua", "dieu_sua", "van_ban_bi_sua", "dieu", "khoan", "diem", "hanh_dong", "hieu_luc_tu", "ghi_chu", "ap_dung_tu", "ap_dung_tu_vi_tri")


def check_chunks(corpus, expected_docs):
    problems = []
    ids = Counter(c["id"] for c in corpus if "id" in c)
    problems += [f"id chunk trùng: {i} ({n} lần)" for i, n in ids.items() if n > 1]
    for c in corpus:
        miss = [k for k in REQUIRED_CHUNK_KEYS if k not in c]
        if miss:
            problems.append(f"chunk {c.get('id')} thiếu trường {miss}")
            continue
        if not str(c["text"]).strip():
            problems.append(f"chunk {c['id']} rỗng")
    per_doc = Counter(c["doc"] for c in corpus if "doc" in c)
    problems += [f"văn bản {d} không có chunk nào" for d in expected_docs if per_doc[d] == 0]
    return problems, dict(per_doc)


def check_csv(path):
    problems = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        miss = [c for c in REQUIRED_CSV_COLS if c not in (rd.fieldnames or [])]
        if miss:
            return [f"{path}: thiếu cột {miss}"]
        for i, r in enumerate(rd, 2):
            try:
                if not all(valid_date(x.strip()) for x in re.split(r"[;,|/]", r["hieu_luc_tu"] or "")):
                    raise ValueError
            except ValueError:
                problems.append(f"{path}:{i} hieu_luc_tu không phải ngày YYYY-MM-DD: {r['hieu_luc_tu']!r}")
    return problems


def validate(cfg):
    from src.eval.check_questions import check as check_questions
    from src.ingest.check_amendments import check as check_amendments
    problems, info = [], {}
    try:
        corpus = load_corpus(cfg)
    except FileNotFoundError as e:
        return [f"thiếu dữ liệu đã parse: {e.filename} (xem README, mục Dữ liệu)"], info
    docs = [f["doc"] for f in cfg["corpus"]["files"]]
    p, per_doc = check_chunks(corpus, docs)
    problems += p
    info.update(n_chunks=len(corpus), per_doc=per_doc, corpus_sha256=corpus_sha256(corpus))
    am = cfg.get("temporal", {}).get("amendments", "data/amendments.csv")
    problems += check_csv(am)
    idx = {}
    for f in cfg["corpus"]["files"]:                           # chỉ các văn bản GỐC bị sửa; văn bản sửa đổi không đóng vai trò đích
        if f["doc"] in ("168/2024/NĐ-CP", "36/2024/QH15"):
            s = set()
            for line in open(f["path"], encoding="utf-8"):
                r = json.loads(line)
                s.add((r["dieu"], None, None))
                if r["khoan"]:
                    s.add((r["dieu"], r["khoan"], None))
                if r["diem"]:
                    s.add((r["dieu"], r["khoan"], r["diem"]))
            idx[f["doc"]] = s
    n, bad = check_amendments(am, idx)
    info["amendment_targets_checked"] = n
    problems += [f"amendments.csv: {b}" for b in bad]
    graph = build_graph(cfg, corpus)
    info.update(n_edges=len(graph.edges), n_deferred_positions=len(graph.deferred_refs))
    problems += [f"đồ thị sửa đổi chưa khớp: {u}" for u in graph.unresolved]
    qpath = cfg["eval"]["questions"]
    if Path(qpath).exists():
        qs, issues = check_questions(qpath, corpus=corpus)
        info["n_questions"] = len(qs)
        problems += [f"questions: {i}" for i in issues]
    else:
        problems.append(f"thiếu file câu hỏi: {qpath}")
    return problems, info


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", default="configs/baseline.yaml")
    a = ap.parse_args(argv)
    problems, info = validate(load_config(a.config))
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(info, ensure_ascii=False, indent=2))
    for p in problems:
        print("  VẤN ĐỀ:", p)
    print(f"\n{'ĐẠT' if not problems else 'KHÔNG ĐẠT'}: {len(problems)} vấn đề")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
