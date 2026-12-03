"""Chấm điểm hệ thống RAG trên eval/questions.jsonl.
- Truy xuất: hit@k, recall@k, MRR ở mức chunk và mức Điều. gold có `diem == "*"` nghĩa là "bất kỳ điểm nào của khoản đó"
  (dùng khi nội dung cần nằm ở phần mở đầu của khoản, vốn được ghép vào mọi chunk điểm). Mức Điều: chỉ so (văn bản, Điều).
- Trả lời: `facts` là kiểm tra phía câu trả lời; mỗi fact là một chuỗi hoặc danh sách cách viết thay thế; so khớp sau khi chuẩn hoá
  (chữ thường, gạch ngang, khoảng "6-8 triệu", khoảng trắng). `anchors` (chuỗi nguyên văn trong văn bản gold) do check_questions dùng, không dùng ở đây.
- Từ chối: nhận diện bằng heuristic; nên kiểm bằng LLM-judge/người.
`results[id]` = {"retrieved": [ {doc,dieu,khoan,diem}, ... xếp hạng ... ], "answer": "..."}"""
import re
import unicodedata

REFUSAL = re.compile(
    r"(không\s+có\s+(?:thông\s+tin|căn\s+cứ|quy\s+định|hướng\s+dẫn|dữ\s+liệu)|"
    r"không\s+tìm\s+thấy|ngoài\s+phạm\s+vi|không\s+thể\s+trả\s+lời|không\s+tồn\s+tại|"
    r"chỉ\s+có\s+\d+\s+Điều|từ\s+chối\s+(?:trả\s+lời|phần)|phải\s+từ\s+chối)",
    re.I,
)

def ref_matches(gold, ret, level="chunk"):
    if gold["doc"] != ret["doc"] or gold["dieu"] != ret["dieu"]:
        return False
    if level == "dieu":
        return True
    if gold["khoan"] != ret["khoan"]:
        return False
    return gold["diem"] == "*" or gold["diem"] == ret["diem"]

def _units(golds, level):
    seen, out = set(), []
    for g in golds:
        k = (g["doc"], g["dieu"]) if level == "dieu" else (g["doc"], g["dieu"], g["khoan"], g["diem"])
        if k not in seen:
            seen.add(k); out.append(g)
    return out

def best_rank(question, retrieved, level="chunk"):
    """Hạng (từ 1) của chunk đầu tiên trùng một gold bất kỳ; None nếu không có trong danh sách."""
    gold = question["gold_refs"]
    return next((i + 1 for i, r in enumerate(retrieved) if any(ref_matches(g, r, level) for g in gold)), None)

def retrieval_metrics(questions, results, ks=(1, 3, 5, 10), level="chunk"):
    qs = [q for q in questions if q["gold_refs"]]
    out = {f"hit@{k}": 0.0 for k in ks} | {f"recall@{k}": 0.0 for k in ks} | {"mrr": 0.0, "n": len(qs)}
    for q in qs:
        units = _units(q["gold_refs"], level)
        ret = results.get(q["id"], {}).get("retrieved", [])
        first = best_rank(q, ret, level)
        out["mrr"] += (1 / first) if first else 0
        for k in ks:
            top = ret[:k]
            matched = sum(any(ref_matches(g, r, level) for r in top) for g in units)
            out[f"hit@{k}"] += matched > 0
            out[f"recall@{k}"] += matched / len(units)
    for m in out:
        if m != "n":
            out[m] = round(out[m] / max(len(qs), 1), 4)
    return out

def normalize_answer(s):
    s = unicodedata.normalize("NFC", s or "").lower()
    s = s.replace("–", "-").replace("—", "-").replace("−", "-")
    s = re.sub(r"(\d+(?:[.,]\d+)?)\s*-\s*(\d+(?:[.,]\d+)?)\s*(triệu|nghìn|ngàn)", r"\1 \3 \2 \3", s)   # '6-8 triệu' -> '6 triệu 8 triệu'
    s = re.sub(r"(\d)\s*-\s*(\d)", r"\1 \2", s)                                                     # '400.000-600.000' -> '400.000 600.000'
    return re.sub(r"\s+", " ", s).strip()

def fact_present(fact, answer):
    alts = [fact] if isinstance(fact, str) else list(fact)
    na = normalize_answer(answer)
    for alt in alts:
        term = normalize_answer(alt)
        if not term:
            continue
        start = r"(?<!\d)(?<!\d[.,])" if term[0].isdecimal() else ""
        end = r"(?!\d|[.,]\d)" if term[-1].isdecimal() else ""
        if re.search(start + re.escape(term) + end, na):
            return True
    return False

def facts_coverage(question, answer):
    f = question["facts"]
    return 1.0 if not f else sum(fact_present(x, answer) for x in f) / len(f)

def answer_metrics(questions, results):
    cov, refuse_ok, refuse_n = [], 0, 0
    for q in questions:
        ans = results.get(q["id"], {}).get("answer") or ""
        if q["expected_behavior"].startswith(("refuse", "correct_false")):
            refuse_n += 1; refuse_ok += bool(REFUSAL.search(ans))
        else:
            cov.append(facts_coverage(q, ans))
    return {"facts_coverage_mean": round(sum(cov) / max(len(cov), 1), 4),
            "facts_all_present_rate": round(sum(c == 1.0 for c in cov) / max(len(cov), 1), 4),
            "refusal_rate_on_should_refuse": round(refuse_ok / max(refuse_n, 1), 4), "n_answerable": len(cov), "n_should_refuse": refuse_n}

def by_type(questions, results, fn):
    groups = {}
    for q in questions:
        groups.setdefault(q["type"], []).append(q)
    return {t: fn(qs, results) for t, qs in sorted(groups.items())}

def distractor_hits(questions, results, k=5):
    """Với câu có distractor_refs (từ khoá giống nhưng ngoài phạm vi): tỷ lệ câu mà chunk 'mồi' lọt vào top-k."""
    qs = [q for q in questions if q.get("distractor_refs")]
    hit = 0
    for q in qs:
        top = results.get(q["id"], {}).get("retrieved", [])[:k]
        hit += any(ref_matches(d, r) for d in q["distractor_refs"] for r in top)
    return {"n": len(qs), f"lure_in_top{k}_rate": round(hit / max(len(qs), 1), 4)}
