"""Kiểm tra eval/questions.jsonl với corpus:
 - gold_refs/distractor_refs tồn tại (diem '*' = có ít nhất một chunk thuộc khoản đó);
 - `anchors` (chuỗi nguyên văn) xuất hiện trong văn bản gold;
 - `facts` (kiểm tra phía câu trả lời) được CHÍNH câu trả lời mẫu thoả: nếu không, fact đó bất công với hệ thống trả lời đúng;
 - biến thể cùng split với câu gốc; không có chunk gold (không phải 'hub') nằm ở cả dev và test.
Chạy: python -m src.eval.check_questions"""
import json
import re
import collections
from src.eval.metrics import fact_present
from src.retrieval.amendments import valid_date

HUB_THRESHOLD = 5      # chunk gold dùng bởi > 5 câu cũng được coi là 'bảng tham chiếu' dùng chung
# Bảng danh mục trừ điểm GPLX: bước tra cứu thứ hai của mọi câu multi_provision, được dùng chung theo thiết kế; báo cáo, không coi là rò rỉ.
HUB_KEYS = {("168/2024/NĐ-CP", "6", "16", d) for d in "abcd"} | {("168/2024/NĐ-CP", "7", "13", d) for d in "abcd"}

def is_hub(key, n_users):
    return key in HUB_KEYS or n_users > HUB_THRESHOLD
FILES = {"168/2024/NĐ-CP":"data/processed/168-2024-nd-cp.jsonl","36/2024/QH15":"data/processed/36-2024-qh15.jsonl",
         "118/2025/QH15":"data/processed/118-2025-qh15.jsonl","238/2026/NĐ-CP":"data/processed/238-2026-nd-cp.jsonl"}
REQ = ["id","type","as_of","question","answer","gold_refs","anchors","facts","expected_behavior"]
norm = lambda s: re.sub(r"\s+"," ",s)

def load():
    idx, khoan = {}, collections.defaultdict(list)
    for doc, path in FILES.items():
        for line in open(path, encoding="utf-8"):
            r = json.loads(line); t = norm(r["text"])
            idx[(doc, r["dieu"], r["khoan"], r["diem"])] = t
            khoan[(doc, r["dieu"], r["khoan"])].append(t)
    return idx, khoan

def ref_texts(r, idx, khoan):
    if r["diem"] == "*":
        return khoan.get((r["doc"], r["dieu"], r["khoan"]), [])
    t = idx.get((r["doc"], r["dieu"], r["khoan"], r["diem"]))
    return [t] if t is not None else []

def chunk_key(g):
    return (g["doc"], g["dieu"], g["khoan"], None if g["diem"] == "*" else g["diem"])

def leakage(qs):
    users = collections.defaultdict(set)
    for q in qs:
        for g in q["gold_refs"]:
            users[chunk_key(g)].add(q["id"])
    by_split = {q["id"]: q.get("split") for q in qs}
    shared, hubs = [], []
    for k, ids in users.items():
        splits = {by_split[i] for i in ids}
        if len(splits) > 1:
            (hubs if is_hub(k, len(ids)) else shared).append((k, sorted(ids)))
    return shared, hubs


def invalid_fields(q):
    def string(value):
        return isinstance(value, str) and bool(value.strip())

    def strings(value):
        return isinstance(value, list) and all(string(v) for v in value)

    def ref(value):
        return (isinstance(value, dict) and string(value.get("doc")) and string(value.get("dieu"))
                and all(k in value and (value[k] is None or string(value[k])) for k in ("khoan", "diem")))

    for key in ("id", "type", "question", "answer", "expected_behavior"):
        if not string(q[key]):
            yield key
    if not isinstance(q["as_of"], str) or not valid_date(q["as_of"]):
        yield "as_of"
    for key in ("variant_of", "split"):
        if q.get(key) is not None and not string(q[key]):
            yield key
    for key in ("gold_refs", "distractor_refs", "cite_refs"):
        value = q.get(key, [])
        if not isinstance(value, list) or not all(ref(r) for r in value):
            yield key
    if not strings(q["anchors"]):
        yield "anchors"
    if not isinstance(q["facts"], list) or not all(string(v) or (strings(v) and v) for v in q["facts"]):
        yield "facts"

def check(path="eval/questions.jsonl", corpus=None):
    if corpus is None:
        idx, khoan = load()
    else:
        idx, khoan = {}, collections.defaultdict(list)
        for c in corpus:
            key = (c["doc"], c["dieu"], c["khoan"], c["diem"])
            idx[key] = norm(c["text"])
            khoan[key[:3]].append(idx[key])
    qs, issues, seen = [], [], set()
    with open(path, encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            try:
                q = json.loads(line)
            except ValueError:
                issues.append((line_no, "JSON không hợp lệ"))
                continue
            missing = [k for k in REQ if not isinstance(q, dict) or k not in q]
            if missing:
                issues.append((line_no, "thiếu trường " + ", ".join(missing)))
                continue
            invalid = list(invalid_fields(q))
            if invalid:
                issues.append((line_no, "trường không hợp lệ: " + ", ".join(invalid)))
                continue
            qs.append(q)
    if not qs:
        issues.append((path, "không có câu hỏi hợp lệ"))
    by_id = {q["id"]: q for q in qs}
    for q in qs:
        if q["id"] in seen: issues.append((q["id"], "trùng id"))
        seen.add(q["id"])
        texts = []
        for r in q["gold_refs"]:
            t = ref_texts(r, idx, khoan)
            if not t: issues.append((q["id"], f"gold_ref không có trong corpus: {(r['doc'], r['dieu'], r['khoan'], r['diem'])}"))
            texts += t
        joined = " ".join(texts)
        for a in q["anchors"]:
            if norm(a) not in joined: issues.append((q["id"], f"anchor không có trong gold: {a!r}"))
        for f in q["facts"]:
            if not fact_present(f, q["answer"]): issues.append((q["id"], f"câu trả lời mẫu không thoả fact: {f!r}"))
        v = q.get("variant_of")
        if v:
            if v not in by_id: issues.append((q["id"], f"variant_of không tồn tại: {v}"))
            elif by_id[v].get("split") != q.get("split"): issues.append((q["id"], f"split khác câu gốc {v}"))
        for r in q.get("distractor_refs", []):
            if not ref_texts(r, idx, khoan): issues.append((q["id"], f"distractor_ref không có trong corpus: {r}"))
        if q["expected_behavior"].startswith("refuse") and q["gold_refs"]: issues.append((q["id"], "câu từ chối không nên có gold_refs"))
    shared, _ = leakage(qs)
    for k, ids in shared:
        issues.append((ids[0], f"rò rỉ dev/test: chunk gold {k} dùng bởi {ids}"))
    return qs, issues

if __name__ == "__main__":
    qs, issues = check()
    print(f"{len(qs)} câu | theo loại:", dict(collections.Counter(q["type"] for q in qs)))
    print("theo split:", dict(collections.Counter(q.get("split") for q in qs)), "| biến thể:", sum(bool(q.get("variant_of")) for q in qs))
    _, hubs = leakage(qs)
    print(f"chunk dùng chung dev/test (hub, > {HUB_THRESHOLD} câu, không tính là rò rỉ):", [(f"{k[0].split('/')[0]}:Đ{k[1]}k{k[2]}{k[3] or ''}", len(ids)) for k, ids in hubs])
    print("vấn đề:", len(issues))
    for i in issues: print("  ", i)
    raise SystemExit(bool(issues))
