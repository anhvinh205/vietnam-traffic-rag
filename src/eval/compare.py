"""So sánh các lần chạy (truy xuất hoặc sinh) có KHOẢNG TIN CẬY, ghép cặp theo từng câu hỏi.

Với mẫu nhỏ (dev 40 câu có gold, test 29 câu) chênh lệch vài điểm phần trăm chỉ là vài câu, nên công cụ không chỉ in "A hơn B"
mà in: giá trị trung bình mỗi hệ thống kèm khoảng tin cậy, hiệu Δ = B − A kèm khoảng tin cậy, số câu thắng/hòa/thua,
p-value (có hiệu chỉnh Holm trong từng cặp so sánh) và mức hiệu nhỏ nhất mà cỡ mẫu này có thể phát hiện (MDE80).

Phương pháp (đều dùng đơn vị là CÂU HỎI, không phải chunk hay trích dẫn):
  - CI của một hệ thống: Wilson với metric nhị phân (hit@k, lỗi thời gian...), bootstrap percentile mở rộng với metric liên tục (MRR, recall, F1...).
  - CI của hiệu Δ: bootstrap percentile mở rộng ghép cặp (lấy mẫu lại cùng một tập câu cho cả hai hệ thống). "Mở rộng" (Hesterberg) vì percentile
    thuần phủ chỉ ~87–94% khi n = 12–40; xem phần kiểm chứng bằng mô phỏng trong README.
  - p-value: McNemar chính xác (kiểm định nhị thức trên các cặp bất đồng) với metric nhị phân; kiểm định hoán vị đổi dấu ghép cặp
    (chính xác khi ≤ 18 cặp khác 0, Monte Carlo cố định seed nếu nhiều hơn) với metric liên tục.
  - Đa so sánh: metric CHÍNH (`--primary`, nên chọn trước khi xem kết quả) dùng p gốc; các metric phụ được hiệu chỉnh Holm–Bonferroni trong từng cặp.
    Nhãn: `tốt hơn`/`kém hơn` chỉ khi p (đã hiệu chỉnh) < α; `xu hướng ...` khi CI của Δ loại 0 nhưng chưa qua kiểm định. Bảng theo loại câu hỏi chỉ mang tính thăm dò.
  - Nhiều lần chạy cho cùng một hệ thống (LLM không tất định): `nhãn=a.json,b.json` lấy trung bình theo từng câu trước khi so sánh.

Metric truy xuất lấy từ `reachability` (hạng gold tốt nhất trên toàn top_k) và `retrieved_top10` (recall@k, k ≤ 10), dùng lại đúng định nghĩa của
`src/eval/metrics.py`; metric sinh dùng lại các hàm của `src/eval/generation.py` trên từng câu. Kết quả được đối chiếu với số tổng hợp trong file run.

Ví dụ:
    python -m src.eval.compare hybrid=runs/A.json "hybrid+temporal=runs/B.json"
    python -m src.eval.compare --latest hybrid "hybrid+temporal" --split dev --by-type
    python -m src.eval.compare a.json b.json c.json --all-pairs --out reports/so_sanh.md --json reports/so_sanh.json
"""
import argparse
import csv
import json
import math
import sys
import zlib
from pathlib import Path
from statistics import NormalDist

import numpy as np

from src.config import load_config
from src.eval.metrics import _units, facts_coverage, ref_matches

LOWER_BETTER = {"temporal_error", "over_refusal", "ungrounded_cit", "ungrounded_amt"}
RETRIEVAL_DEFAULT = ["chunk.hit@1", "chunk.hit@3", "chunk.hit@5", "chunk.hit@10", "chunk.recall@5", "chunk.mrr",
                     "dieu.hit@1", "dieu.hit@5", "dieu.recall@5", "dieu.mrr"]
GENERATION_DEFAULT = ["facts_all", "facts_cov", "cite.f1.chunk", "cite.f1.dieu", "cite.prec.dieu", "cite.rec.dieu",
                      "temporal_error", "refusal_ok", "over_refusal", "ungrounded_cit", "ungrounded_amt", "json_ok"]
PRIMARY = {"retrieval": ["dieu.mrr", "chunk.mrr"], "generation": ["cite.f1.dieu", "facts_all"]}
_VI = {"mrr": "MRR", "facts_all": "đủ mọi fact", "facts_cov": "độ phủ fact", "temporal_error": "lỗi thời gian",
       "refusal_ok": "từ chối đúng", "over_refusal": "từ chối thừa", "ungrounded_cit": "trích dẫn ngoài ngữ cảnh",
       "ungrounded_amt": "số tiền ngoài ngữ cảnh", "json_ok": "JSON hợp lệ"}


def pretty(metric):
    if metric in _VI:
        return _VI[metric]
    parts = metric.split(".")
    if parts[0] in ("chunk", "dieu"):
        return f"{'chunk' if parts[0] == 'chunk' else 'Điều'} {_VI.get(parts[1], parts[1])}"
    if parts[0] == "cite":
        return f"trích dẫn {'F1' if parts[1] == 'f1' else 'precision' if parts[1] == 'prec' else 'recall'} ({parts[2] if parts[2] == 'chunk' else 'Điều'})"
    return metric


def higher_is_better(metric):
    return metric not in LOWER_BETTER


# ======================================================================= thống kê
def wilson(k, n, alpha=0.05):
    if n == 0:
        return None
    z = NormalDist().inv_cdf(1 - alpha / 2)
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    lo = 0.0 if k == 0 else max(0.0, centre - half)          # cận chính xác ở hai đầu (tránh nhiễu dấu phẩy động ~1e-17)
    hi = 1.0 if k == n else min(1.0, centre + half)
    return [lo, hi]


def _rng(seed, key):
    return np.random.default_rng((int(seed) + zlib.crc32(key.encode("utf-8"))) % (2 ** 32))


def t_ppf(p, df):
    """Phân vị Student-t (khai triển Cornish–Fisher quanh phân vị chuẩn; sai số < 1e-3 khi df ≥ 10, đủ cho việc hiệu chỉnh khoảng tin cậy)."""
    z = NormalDist().inv_cdf(p)
    return (z + (z ** 3 + z) / (4 * df) + (5 * z ** 5 + 16 * z ** 3 + 3 * z) / (96 * df ** 2)
            + (3 * z ** 7 + 19 * z ** 5 + 17 * z ** 3 - 15 * z) / (384 * df ** 3))


def boot_ci(x, rng, n_boot=10000, alpha=0.05):
    """Bootstrap percentile MỞ RỘNG (Hesterberg) của trung bình, lấy mẫu lại theo câu hỏi.
    Percentile thuần hơi hẹp khi mẫu nhỏ (mô phỏng: phủ ~87–94% ở n = 12–40 thay vì 95%); mở rộng phân vị theo
    α' = Φ(√(n/(n−1)) · t_{n−1, α/2}) đưa độ phủ về ~94–97%. Mẫu rất nhỏ (n < 10) vẫn kém tin cậy."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    if n == 0:
        return None
    if np.ptp(x) == 0:
        return [float(x[0]), float(x[0])]
    a2 = alpha / 2
    if n >= 3:
        a2 = max(NormalDist().cdf(math.sqrt(n / (n - 1)) * t_ppf(alpha / 2, n - 1)), 0.5 / n_boot)
    idx = rng.integers(0, n, size=(n_boot, n))
    means = x[idx].mean(axis=1)
    lo, hi = np.quantile(means, [a2, 1 - a2])
    return [float(lo), float(hi)]


def mcnemar_exact(b, c):
    """p hai phía của kiểm định nhị thức trên b + c cặp bất đồng (b: B đúng A sai; c: A đúng B sai)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return float(min(1.0, 2 * p))


def signflip_p(d, rng, n_mc=100000, exact_max=18):
    """Kiểm định hoán vị đổi dấu ghép cặp cho trung bình của hiệu d (hai phía)."""
    d = np.asarray(d, dtype=float)
    d = d[np.abs(d) > 1e-12]
    m = len(d)
    if m == 0:
        return 1.0
    obs = abs(d.sum())
    if m <= exact_max:
        signs = ((np.arange(2 ** m)[:, None] >> np.arange(m)) & 1) * 2.0 - 1.0
        return float((np.abs(signs @ d) >= obs - 1e-12).mean())
    s = rng.choice([-1.0, 1.0], size=(n_mc, m))
    return float((np.sum(np.abs(s @ d) >= obs - 1e-12) + 1) / (n_mc + 1))


def holm(pvals):
    """Hiệu chỉnh Holm–Bonferroni; trả p đã hiệu chỉnh theo đúng thứ tự đầu vào."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0] * m
    run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * pvals[i]))
        adj[i] = run
    return adj


def mde80(d, alpha=0.05):
    """Hiệu nhỏ nhất phát hiện được với power 80% (xấp xỉ chuẩn) theo độ lệch chuẩn của các hiệu ghép cặp."""
    d = np.asarray(d, dtype=float)
    if len(d) < 2:
        return None
    z = NormalDist().inv_cdf(1 - alpha / 2) + NormalDist().inv_cdf(0.8)
    return float(z * d.std(ddof=1) / math.sqrt(len(d)))


def is_binary(values):
    return all(v in (0.0, 1.0) for v in values)


# ======================================================================= nạp run + metric theo câu
def load_run(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    d["_path"] = str(path)
    if "reachability" in d and "metrics" in d:
        d["_kind"] = "retrieval"
    elif "generation_eval" in d or any(isinstance(v, dict) and "answer" in v for v in (d.get("per_question") or {}).values()):
        d["_kind"] = "generation"
        if d.get("dry_run"):
            raise ValueError(f"{path}: là lần chạy --dry-run (chưa gọi LLM), không so sánh được.")
    else:
        raise ValueError(f"{path}: không nhận ra là file run truy xuất hoặc sinh.")
    return d


def _split_id(i):
    doc, dieu, khoan, diem = i.split("|")
    n = lambda x: None if x == "None" else x
    return {"doc": doc, "dieu": dieu, "khoan": n(khoan), "diem": n(diem)}


def retrieval_per_question(run, qs_by_id):
    out = {}
    ks = sorted(set(run.get("config", {}).get("eval", {}).get("ks", [1, 3, 5, 10])) | {1, 3, 5, 10})
    # hit@k, MRR: từ hạng gold tốt nhất trên toàn top_k (đúng như số tổng hợp của run)
    for r in run["reachability"]:
        q = qs_by_id.get(r["id"])
        if not q or not q["gold_refs"]:
            continue
        lv, rank = r["level"], r["best_gold_rank"]
        out.setdefault(f"{lv}.mrr", {})[r["id"]] = (1.0 / rank) if rank else 0.0
        for k in ks:
            out.setdefault(f"{lv}.hit@{k}", {})[r["id"]] = 1.0 if rank and rank <= k else 0.0
    # recall@k: cần danh sách xếp hạng, chỉ có top10
    for qid, rec in run["per_question"].items():
        q = qs_by_id.get(qid)
        if not q or not q["gold_refs"]:
            continue
        ret = [_split_id(h["id"]) for h in rec["retrieved_top10"]]
        for lv in ("chunk", "dieu"):
            units = _units(q["gold_refs"], lv)
            for k in (1, 3, 5, 10):
                matched = sum(any(ref_matches(g, x, lv) for x in ret[:k]) for g in units)
                out.setdefault(f"{lv}.recall@{k}", {})[qid] = matched / len(units)
    return out


def generation_per_question(run, qs_by_id, graph):
    """Chấm từng câu bằng đúng các hàm của src/eval/generation.py. Câu không hợp lệ do hạ tầng (lỗi API, cắt cụt...) bị bỏ."""
    from src.eval import generation as g
    out = {}

    def put(metric, qid, value):
        if value is not None:
            out.setdefault(metric, {})[qid] = float(value)

    for qid, rec in run["per_question"].items():
        q = qs_by_id.get(qid)
        if not q or g.result_validity(rec):
            continue
        res1 = {qid: rec}
        if q.get("expected_behavior", "answer") == "answer":
            cov = facts_coverage(q, rec.get("answer", ""))
            put("facts_cov", qid, cov)
            put("facts_all", qid, 1.0 if cov == 1.0 else 0.0)
        rm = g.refusal_metrics([q], res1)
        if rm["n_should_refuse"]:
            put("refusal_ok", qid, 1.0 if rm["passed_should_refuse"] else 0.0)
        elif rm["n_answerable"]:
            put("over_refusal", qid, 1.0 if rm["over_refusal_count"] else 0.0)
        if rec.get("structured"):
            put("json_ok", qid, 1.0 if rec.get("json_ok") is True else 0.0)
        if graph is None:
            continue
        for lv in ("chunk", "dieu"):
            cm = g.citation_metrics([q], res1, level=lv, graph=graph)
            if cm["n"]:
                put(f"cite.f1.{lv}", qid, cm["f1"]); put(f"cite.prec.{lv}", qid, cm["precision"]); put(f"cite.rec.{lv}", qid, cm["recall"])
        if q.get("as_of"):
            put("temporal_error", qid, 1.0 if g.temporal_errors([q], res1, graph)["n_questions_with_error"] else 0.0)
        gm = g.grounding_metrics([q], res1, graph)
        if gm["n_checked"]:
            put("ungrounded_cit", qid, 1.0 if gm["ungrounded_citation_questions"] else 0.0)
            put("ungrounded_amt", qid, 1.0 if gm["ungrounded_amount_questions"] else 0.0)
    return out


def merge_runs(per_run):
    """Trung bình theo từng câu qua nhiều lần chạy của cùng một hệ thống."""
    if len(per_run) == 1:
        return per_run[0]
    merged = {}
    for m in {m for pr in per_run for m in pr}:
        ids = {i for pr in per_run for i in pr.get(m, {})}
        merged[m] = {i: float(np.mean([pr[m][i] for pr in per_run if i in pr.get(m, {})])) for i in sorted(ids)}
    return merged


def verify_against_summary(run, pq, tol=2e-3):
    """Đối chiếu trung bình tính lại với số tổng hợp lưu trong file run (chỉ có với run truy xuất)."""
    if run["_kind"] != "retrieval":
        return []
    bad = []
    for lv in ("chunk", "dieu"):
        stored = run["metrics"][lv]["all"]
        for key, val in stored.items():
            m = f"{lv}.{key}"
            if m in pq and pq[m]:
                mean = float(np.mean(list(pq[m].values())))
                if abs(mean - val) > tol:
                    bad.append(f"{m}: tính lại {mean:.4f} ≠ trong file run {val:.4f}")
    return bad


# ======================================================================= phân tích
def analyze(systems, per_q, kind, metrics=None, baseline=None, all_pairs=False, n_boot=10000, alpha=0.05, seed=0,
            by_type_metrics=None, qtype=None, min_type_n=10, primary=None):
    """systems: {nhãn: meta}; per_q: {nhãn: {metric: {qid: giá trị}}}. Trả về báo cáo có cấu trúc."""
    labels = list(systems)
    metrics = metrics or (RETRIEVAL_DEFAULT if kind == "retrieval" else GENERATION_DEFAULT)
    metrics = [m for m in metrics if any(m in per_q[l] and per_q[l][m] for l in labels)]
    baseline = baseline if baseline in labels else labels[0]
    primary = [m for m in (primary if primary is not None else PRIMARY[kind][:1]) if m in metrics]
    report = {"kind": kind, "alpha": alpha, "n_boot": n_boot, "seed": seed, "baseline": baseline, "labels": labels,
              "metrics": metrics, "primary": primary, "single": {}, "pairs": [], "by_type": []}

    for m in metrics:
        report["single"][m] = {}
        for l in labels:
            vals = list(per_q[l].get(m, {}).values())
            if not vals:
                continue
            binary = is_binary(vals)
            ci = wilson(int(sum(vals)), len(vals), alpha) if binary else boot_ci(vals, _rng(seed, f"single|{l}|{m}"), n_boot, alpha)
            report["single"][m][l] = {"n": len(vals), "mean": float(np.mean(vals)), "ci": ci, "ci_method": "Wilson" if binary else "bootstrap mở rộng"}

    pair_list = [(a, b) for i, a in enumerate(labels) for b in labels[i + 1:]] if all_pairs else [(baseline, b) for b in labels if b != baseline]
    for a, b in pair_list:
        rows = []
        for m in metrics:
            ids = sorted(set(per_q[a].get(m, {})) & set(per_q[b].get(m, {})))
            if not ids:
                continue
            xa = np.array([per_q[a][m][i] for i in ids]); xb = np.array([per_q[b][m][i] for i in ids])
            d = xb - xa
            binary = is_binary(xa) and is_binary(xb)
            rng = _rng(seed, f"pair|{a}|{b}|{m}")
            if binary:
                wb, wa = int(np.sum((xb == 1) & (xa == 0))), int(np.sum((xa == 1) & (xb == 0)))
                p, pm = mcnemar_exact(wb, wa), "McNemar chính xác"
            else:
                p, pm = signflip_p(d, rng), "hoán vị đổi dấu"
            ci = boot_ci(d, rng, n_boot, alpha)
            sign = 1.0 if higher_is_better(m) else -1.0
            good_lo, good_hi = sorted([sign * ci[0], sign * ci[1]])
            rows.append({"metric": m, "n_pairs": len(ids), "mean_a": float(xa.mean()), "mean_b": float(xb.mean()), "delta": float(d.mean()),
                         "ci": ci, "wins_b": int(np.sum(sign * d > 1e-12)), "wins_a": int(np.sum(sign * d < -1e-12)),
                         "ties": int(np.sum(np.abs(d) <= 1e-12)), "p": p, "p_method": pm,
                         "mde80": mde80(d, alpha), "lower_better": not higher_is_better(m), "binary": binary,
                         "primary": m in primary, "_good": (good_lo, good_hi, sign * float(d.mean()))})
        secondary = [r for r in rows if not r["primary"]]
        adj = dict(zip(map(id, secondary), holm([r["p"] for r in secondary])))
        for r in rows:
            r["p_holm"] = r["p"] if r["primary"] else adj[id(r)]          # metric chính: không hiệu chỉnh
            lo, hi, eff = r.pop("_good")
            if r["p_holm"] < alpha and eff != 0:
                r["verdict"] = "tốt hơn" if eff > 0 else "kém hơn"
            elif lo > 0:
                r["verdict"] = "xu hướng tốt hơn"
            elif hi < 0:
                r["verdict"] = "xu hướng kém hơn"
            else:
                r["verdict"] = "chưa phân biệt được"
        order = ("tốt hơn", "xu hướng tốt hơn", "chưa phân biệt được", "xu hướng kém hơn", "kém hơn")
        report["pairs"].append({"a": a, "b": b, "rows": rows, "summary": {v: sum(r["verdict"] == v for r in rows) for v in order}})

    if by_type_metrics and qtype:
        for a, b in pair_list:
            for m in by_type_metrics:
                groups = {}
                for i in sorted(set(per_q[a].get(m, {})) & set(per_q[b].get(m, {}))):
                    groups.setdefault(qtype.get(i, "?"), []).append(i)
                for t, ids in sorted(groups.items()):
                    xa = np.array([per_q[a][m][i] for i in ids]); xb = np.array([per_q[b][m][i] for i in ids]); d = xb - xa
                    report["by_type"].append({"a": a, "b": b, "metric": m, "type": t, "n": len(ids), "mean_a": float(xa.mean()), "mean_b": float(xb.mean()),
                                              "delta": float(d.mean()), "ci": boot_ci(d, _rng(seed, f"type|{a}|{b}|{m}|{t}"), n_boot, alpha),
                                              "small_n": len(ids) < min_type_n})
    return report


# ======================================================================= hiển thị
def _f(x, d=3):
    return "—" if x is None else f"{x:.{d}f}"


def _ci(ci, d=3):
    return "—" if ci is None else f"[{ci[0]:.{d}f}; {ci[1]:.{d}f}]"


def _p(p):
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def render_markdown(report, meta):
    a_ = report["alpha"]; cl = int(round((1 - a_) * 100))
    L = [f"# So sánh hệ thống ({'truy xuất' if report['kind'] == 'retrieval' else 'sinh câu trả lời'})", ""]
    for k, v in meta["info"].items():
        L.append(f"- {k}: {v}")
    for w in meta["warnings"]:
        L.append(f"- ⚠ {w}")
    L += ["", f"## 1. Từng hệ thống (trung bình theo câu, khoảng tin cậy {cl}%)", ""]
    labels = report["labels"]
    L.append("| Metric | " + " | ".join(f"{l} (n)" for l in labels) + " |")
    L.append("|---|" + "---|" * len(labels))
    for m in report["metrics"]:
        cells = []
        for l in labels:
            s = report["single"][m].get(l)
            cells.append("—" if not s else f"{s['mean']:.3f} {_ci(s['ci'])} ({s['n']})")
        L.append(f"| {pretty(m)}{' ↓' if not higher_is_better(m) else ''} | " + " | ".join(cells) + " |")
    L.append("")
    L.append("`↓` = càng thấp càng tốt. CI: Wilson (metric nhị phân) hoặc bootstrap percentile mở rộng (liên tục); CI của Δ luôn là bootstrap percentile mở rộng ghép cặp.")
    for i, pr in enumerate(report["pairs"], 2):
        L += ["", f"## {i}. {pr['b']} so với {pr['a']}  (Δ = {pr['b']} − {pr['a']}, khoảng tin cậy {cl}%)", ""]
        L.append(f"| Metric | {pr['a']} | {pr['b']} | Δ | CI của Δ | thắng/hòa/thua | n cặp | p | p (Holm) | MDE80 | Kết luận |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for r in pr["rows"]:
            star = "*" if r["p_holm"] < a_ else ""
            L.append(f"| {'★ ' if r['primary'] else ''}{pretty(r['metric'])}{' ↓' if r['lower_better'] else ''} | {r['mean_a']:.3f} | {r['mean_b']:.3f} | {r['delta']:+.3f} | {_ci(r['ci'])} | "
                     f"{r['wins_b']}/{r['ties']}/{r['wins_a']} | {r['n_pairs']} | {_p(r['p'])} | {_p(r['p_holm'])}{star} | {_f(r['mde80'], 2)} | {r['verdict']} |")
        s = pr["summary"]
        L += ["", f"Tóm tắt ({len(pr['rows'])} metric): tốt hơn {s['tốt hơn']} · xu hướng tốt hơn {s['xu hướng tốt hơn']} · chưa phân biệt được {s['chưa phân biệt được']} · "
              f"xu hướng kém hơn {s['xu hướng kém hơn']} · kém hơn {s['kém hơn']}."]
        L.append("`thắng/hòa/thua` tính theo hướng có lợi cho " + pr["b"] + " (với metric `↓`, giảm là thắng). `★` = metric chính (p gốc, không hiệu chỉnh); "
                 "với metric phụ, cột p (Holm) đã hiệu chỉnh đa so sánh; `*` = p cuối cùng < " + str(a_) + ". `xu hướng` = CI của Δ loại 0 nhưng chưa qua kiểm định.")
    if report["by_type"]:
        L += ["", f"## {len(report['pairs']) + 2}. Theo loại câu hỏi (thăm dò, không hiệu chỉnh đa so sánh)", ""]
        L.append("| Cặp | Metric | Loại | n | A | B | Δ | CI của Δ | |")
        L.append("|---|---|---|---|---|---|---|---|---|")
        for r in report["by_type"]:
            L.append(f"| {r['b']} − {r['a']} | {pretty(r['metric'])} | {r['type']} | {r['n']} | {r['mean_a']:.3f} | {r['mean_b']:.3f} | {r['delta']:+.3f} | {_ci(r['ci'])} | {'⚠ n nhỏ' if r['small_n'] else ''} |")
    L += ["", "## Cách đọc", "",
          "- Nếu CI của Δ chứa 0, dữ liệu hiện tại **chưa đủ** để nói hai hệ thống khác nhau; đó không phải bằng chứng chúng giống nhau.",
          "- `MDE80`: hiệu nhỏ nhất mà cỡ mẫu và độ biến thiên hiện tại phát hiện được với power 80% (xấp xỉ chuẩn). Δ nhỏ hơn MDE80 rất khó khẳng định.",
          "- Nhiều metric được xét cùng lúc nên một vài kết quả có p < 0.05 chỉ do ngẫu nhiên; dùng cột p (Holm) và chọn trước metric chính.",
          f"- Bootstrap {report['n_boot']} lần lấy mẫu lại theo câu hỏi, seed {report['seed']} (kết quả lặp lại được)."]
    if len(report["pairs"]) > 1:
        n = len(report["pairs"])
        L.append(f"- Có {n} cặp so sánh: p của metric chính KHÔNG được hiệu chỉnh giữa các cặp. Coi các cặp là thăm dò, hoặc dùng ngưỡng Bonferroni α/{n} = {report['alpha'] / n:.4f}.")
    return "\n".join(L) + "\n"


def to_csv_rows(report):
    rows = []
    for pr in report["pairs"]:
        for r in pr["rows"]:
            rows.append({"a": pr["a"], "b": pr["b"], "metric": r["metric"], "n_pairs": r["n_pairs"], "mean_a": r["mean_a"], "mean_b": r["mean_b"], "delta": r["delta"],
                         "ci_lo": r["ci"][0], "ci_hi": r["ci"][1], "wins_b": r["wins_b"], "ties": r["ties"], "wins_a": r["wins_a"], "p": r["p"],
                         "p_holm": r["p_holm"], "p_method": r["p_method"], "mde80": r["mde80"], "primary": r["primary"], "verdict": r["verdict"]})
    return rows


# ======================================================================= điều phối
def _parse_spec(spec):
    label, sep, rest = spec.partition("=")
    if sep and not Path(spec).exists():
        return label, [x for x in rest.split(",") if x]
    return None, [x for x in spec.split(",") if x]


def find_latest(runs_dir, name, split, kind=None, model=None):
    best = None
    for p in Path(runs_dir).glob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        k = "retrieval" if "reachability" in d else ("generation" if "generation_eval" in d else None)
        if k is None or (kind and k != kind) or d.get("retriever") != name or d.get("split") != split or d.get("dry_run"):
            continue
        if model and d.get("model") != model:
            continue
        if best is None or d.get("created_utc", "") > best[0]:
            best = (d.get("created_utc", ""), str(p))
    if best is None:
        raise SystemExit(f"Không thấy run '{name}' (split={split}) trong {runs_dir}.")
    return best[1]


def run_comparison(specs, cfg, kind=None, questions_path=None, metrics=None, baseline=None, all_pairs=False, by_type=False,
                   n_boot=10000, alpha=0.05, seed=0, force=False, graph=None, runs_dir=None, split=None, latest=False, model=None, primary=None):
    from src.eval.run import sha256_file
    resolved = []
    for spec in specs:
        label, paths = _parse_spec(spec)
        if latest and not (paths and all(Path(p).exists() for p in paths)):
            paths = [find_latest(runs_dir or cfg["runs_dir"], spec, split or cfg["eval"]["default_split"], kind, model)]
            label = label or spec
        resolved.append((label, paths))
    runs = {}
    warnings = []
    for label, paths in resolved:
        loaded = [load_run(p) for p in paths]
        label = label or f"{loaded[0].get('retriever', 'run')}" + (f"/{loaded[0]['model']}" if loaded[0].get("model") else "")
        base, n = label, 2
        while label in runs:
            label, n = f"{base}#{n}", n + 1
        runs[label] = loaded
    kinds = {r["_kind"] for rs in runs.values() for r in rs}
    if len(kinds) != 1:
        raise SystemExit(f"Không trộn lẫn run truy xuất với run sinh: {sorted(kinds)}")
    kind = kinds.pop()
    splits = {r.get("split") for rs in runs.values() for r in rs}
    if len(splits) != 1 and not force:
        raise SystemExit(f"Các run thuộc các split khác nhau {sorted(map(str, splits))}; thêm --force nếu thật sự muốn so sánh.")
    split = next(iter(splits))

    qpath = questions_path or cfg["eval"]["questions"]
    qs = [json.loads(l) for l in open(qpath, encoding="utf-8")]
    qs_by_id = {q["id"]: q for q in qs}
    qhash = sha256_file(qpath)
    chash = {r.get("corpus_sha256") for rs in runs.values() for r in rs if r.get("corpus_sha256")}
    if len(chash) > 1:
        warnings.append("corpus_sha256 khác nhau giữa các run: kho chunk đã thay đổi, chênh lệch có thể do dữ liệu chứ không phải do phương pháp.")
    for label, rs in runs.items():
        for r in rs:
            if r.get("questions_sha256") and r["questions_sha256"] != qhash:
                warnings.append(f"{label}: bộ câu hỏi hiện tại khác lúc chạy (questions_sha256 lệch); số liệu có thể không còn khớp.")
            elif not r.get("questions_sha256"):
                warnings.append(f"{label}: file run không ghi questions_sha256, không kiểm tra được bộ câu hỏi.")
            if r.get("eval_status", "reviewed").startswith("draft"):
                warnings.append(f"{label}: eval ở trạng thái draft, số liệu chỉ mang tính tạm thời.")
    if split == "test":
        warnings.append("Tập test đã được dùng cho truy xuất: coi là kiểm tra phụ, không chỉnh tham số theo kết quả này.")

    if kind == "generation" and graph is None:
        try:
            from src.retrieval.amendments import build_graph
            from src.retrieval.corpus import load_corpus
            graph = build_graph(cfg, load_corpus(cfg))
        except Exception as e:
            warnings.append(f"Không dựng được đồ thị sửa đổi ({e}); bỏ các metric trích dẫn / thời gian / grounding.")
    per_q = {}
    for label, rs in runs.items():
        per_run = []
        for r in rs:
            pq = retrieval_per_question(r, qs_by_id) if kind == "retrieval" else generation_per_question(r, qs_by_id, graph)
            warnings += [f"{label}: đối chiếu số tổng hợp: {b}" for b in verify_against_summary(r, pq)]
            per_run.append(pq)
        per_q[label] = merge_runs(per_run)
    sizes = {l: len({i for m in per_q[l].values() for i in m}) for l in per_q}
    if len(set(sizes.values())) > 1:
        warnings.append(f"Số câu có kết quả khác nhau giữa các hệ thống {sizes}: chỉ so sánh trên các câu có mặt ở cả hai (kể cả loại bỏ câu lỗi hạ tầng).")
    qtype = {q["id"]: q.get("type", "?") for q in qs}
    report = analyze({l: {} for l in runs}, per_q, kind, metrics, baseline, all_pairs, n_boot, alpha, seed,
                     PRIMARY[kind] if by_type else None, qtype, primary=primary)
    meta = {"info": {"split": split, "bộ câu hỏi": f"{qpath} (sha256 {qhash[:12]}…)",
                     "hệ thống": "; ".join(f"{l} [{len(rs)} lần chạy: {', '.join(Path(r['_path']).name for r in rs)}]" for l, rs in runs.items()),
                     "số câu có kết quả": ", ".join(f"{l}={n}" for l, n in sizes.items())},
            "warnings": list(dict.fromkeys(warnings))}
    return report, meta


def main(argv=None):
    ap = argparse.ArgumentParser(description="So sánh các lần chạy có khoảng tin cậy ghép cặp.")
    ap.add_argument("systems", nargs="+", help="`file.json` hoặc `nhãn=a.json,b.json` (nhiều lần chạy cùng hệ thống); với --latest: tên retriever")
    ap.add_argument("--config", default="configs/baseline.yaml")
    ap.add_argument("--questions", default=None)
    ap.add_argument("--kind", choices=["retrieval", "generation"], default=None)
    ap.add_argument("--latest", action="store_true", help="coi mỗi đối số là tên retriever và lấy run mới nhất trong runs_dir")
    ap.add_argument("--split", default=None); ap.add_argument("--model", default=None); ap.add_argument("--runs-dir", default=None)
    ap.add_argument("--metrics", default=None, help="danh sách phân tách bằng dấu phẩy, vd chunk.mrr,dieu.hit@5")
    ap.add_argument("--baseline", default=None, help="nhãn của hệ thống nền (mặc định: hệ thống đầu tiên)")
    ap.add_argument("--primary", default=None, help="metric chính chọn TRƯỚC khi xem kết quả (p gốc, không hiệu chỉnh); mặc định dieu.mrr (truy xuất) / cite.f1.dieu (sinh)")
    ap.add_argument("--all-pairs", action="store_true"); ap.add_argument("--by-type", action="store_true")
    ap.add_argument("--n-boot", type=int, default=10000); ap.add_argument("--alpha", type=float, default=0.05); ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--force", action="store_true", help="cho phép so sánh các run khác split")
    ap.add_argument("--out", default=None, help="ghi báo cáo Markdown"); ap.add_argument("--json", default=None); ap.add_argument("--csv", default=None)
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    report, meta = run_comparison(a.systems, cfg, a.kind, a.questions, a.metrics.split(",") if a.metrics else None, a.baseline, a.all_pairs,
                                  a.by_type, a.n_boot, a.alpha, a.seed, a.force, runs_dir=a.runs_dir, split=a.split, latest=a.latest, model=a.model,
                                  primary=a.primary.split(",") if a.primary else None)
    md = render_markdown(report, meta)
    sys.stdout.reconfigure(encoding="utf-8")
    print(md)
    for path, text in ((a.out, md), (a.json, json.dumps({"meta": meta, "report": report}, ensure_ascii=False, indent=2))):
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(text, encoding="utf-8")
    if a.csv:
        rows = to_csv_rows(report)
        Path(a.csv).parent.mkdir(parents=True, exist_ok=True)
        with open(a.csv, "w", encoding="utf-8-sig", newline="") as f:
            if rows:
                w = csv.DictWriter(f, rows[0].keys()); w.writeheader(); w.writerows(rows)


if __name__ == "__main__":
    main()
