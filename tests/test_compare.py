"""Test công cụ so sánh có khoảng tin cậy (src/eval/compare.py)."""
import csv
import json
import os

import numpy as np
import pytest

from src.eval import compare as cmp
from src.eval.metrics import retrieval_metrics
from src.retrieval.amendments import AmendmentGraph

D168, D238 = "168/2024/NĐ-CP", "238/2026/NĐ-CP"


# ---------------------------------------------------------------- thống kê, đối chiếu giá trị tham chiếu (scipy)
def test_wilson_matches_reference_values():
    lo, hi = cmp.wilson(0, 10); assert lo == 0 and hi == pytest.approx(0.2775, abs=1e-4)
    lo, hi = cmp.wilson(5, 10); assert (lo, hi) == (pytest.approx(0.2366, abs=1e-4), pytest.approx(0.7634, abs=1e-4))
    lo, hi = cmp.wilson(36, 40); assert (lo, hi) == (pytest.approx(0.7695, abs=1e-4), pytest.approx(0.9604, abs=1e-4))
    assert cmp.wilson(0, 0) is None


def test_mcnemar_exact_matches_binomial_test():
    assert cmp.mcnemar_exact(8, 2) == pytest.approx(0.109375)
    assert cmp.mcnemar_exact(7, 0) == pytest.approx(0.015625)
    assert cmp.mcnemar_exact(20, 9) == pytest.approx(0.061428, abs=1e-6)
    assert cmp.mcnemar_exact(5, 5) == 1.0 and cmp.mcnemar_exact(0, 0) == 1.0 and cmp.mcnemar_exact(1, 0) == 1.0


def test_signflip_exact_and_holm_and_t_quantile():
    rng = np.random.default_rng(0)
    assert cmp.signflip_p(np.array([1.0, 1, 1, 1]), rng) == pytest.approx(0.125)       # chỉ 2/16 tổ hợp dấu cực đoan bằng
    assert cmp.signflip_p(np.zeros(5), rng) == 1.0
    assert cmp.signflip_p(np.array([1.0, -1.0, 1.0, -1.0]), rng) == 1.0
    big = cmp.signflip_p(np.r_[np.full(25, 0.1), -0.02], rng)                          # nhánh Monte Carlo (>18 cặp khác 0)
    assert big < 0.01 and big == cmp.signflip_p(np.r_[np.full(25, 0.1), -0.02], np.random.default_rng(0))
    assert cmp.holm([0.01, 0.04, 0.03, 0.2]) == pytest.approx([0.04, 0.09, 0.09, 0.2])
    assert cmp.t_ppf(0.975, 11) == pytest.approx(2.2010, abs=1e-3) and cmp.t_ppf(0.975, 39) == pytest.approx(2.0227, abs=1e-3)
    assert cmp.mde80(np.array([0.1, 0.0, 0.2, 0.1, 0.0])) > 0 and cmp.mde80(np.array([1.0])) is None


def test_boot_ci_is_deterministic_degenerate_and_wider_than_plain_percentile():
    x = np.array([0, 0, 1, 0, 1, 1, 0, 0, 0, 1, 0, 0], dtype=float)
    a = cmp.boot_ci(x, np.random.default_rng(1), 4000); b = cmp.boot_ci(x, np.random.default_rng(1), 4000)
    assert a == b and a[0] <= x.mean() <= a[1]
    plain = np.quantile(x[np.random.default_rng(1).integers(0, len(x), (4000, len(x)))].mean(1), [0.025, 0.975])
    assert (a[1] - a[0]) > (plain[1] - plain[0])                       # percentile mở rộng hơi rộng hơn percentile thuần (mẫu nhỏ)
    assert cmp.boot_ci(np.full(6, 0.4), np.random.default_rng(0)) == [0.4, 0.4] and cmp.boot_ci([], np.random.default_rng(0)) is None


def test_expanded_bootstrap_coverage_is_near_nominal():
    """Hiệu chuẩn: 95% CI phải phủ hiệu thật ~95% (percentile thuần chỉ ~89–94% ở n nhỏ)."""
    rng = np.random.default_rng(11); n, sims, hit = 29, 400, 0
    for s in range(sims):
        d = rng.choice([-1.0, 0.0, 1.0], size=n, p=[0.05, 0.70, 0.25])
        lo, hi = cmp.boot_ci(d, np.random.default_rng(s), 1000); hit += lo <= 0.20 <= hi
    assert 0.92 <= hit / sims <= 0.985


# ---------------------------------------------------------------- analyze: ghép cặp, hướng metric, nhãn nhiều tầng
def _pq(vals_by_metric):
    return {m: {f"q{i}": float(v) for i, v in enumerate(vs)} for m, vs in vals_by_metric.items()}


def test_analyze_pairs_by_question_orients_lower_better_and_uses_intersection():
    a = _pq({"temporal_error": [1, 1, 1, 1, 1, 1, 1, 1, 0, 0], "dieu.mrr": [0.5] * 10})
    b = _pq({"temporal_error": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0], "dieu.mrr": [0.5] * 9})
    b["dieu.mrr"]["q9"] = 0.9; del b["dieu.mrr"]["q9"]                     # B thiếu q9 -> chỉ ghép 9 câu
    rep = cmp.analyze({"A": {}, "B": {}}, {"A": a, "B": b}, "generation", ["temporal_error", "dieu.mrr"], primary=["dieu.mrr"], n_boot=2000)
    rows = {r["metric"]: r for r in rep["pairs"][0]["rows"]}
    te = rows["temporal_error"]
    assert te["delta"] == -0.8 and te["wins_b"] == 8 and te["wins_a"] == 0 and te["lower_better"]      # giảm lỗi là THẮNG
    assert te["verdict"] == "tốt hơn" and te["p"] == pytest.approx(0.0078125)
    assert rows["dieu.mrr"]["n_pairs"] == 9 and rows["dieu.mrr"]["verdict"] == "chưa phân biệt được" and rows["dieu.mrr"]["delta"] == 0


def test_verdict_tiers_primary_is_unadjusted_and_secondary_uses_holm():
    # 12 metric nhị phân giống hệt nhau: B thắng 6 câu, hòa 14 -> p gốc 0.03125, Holm ×12 -> 0.375
    pat_a, pat_b = [0] * 6 + [1] * 14, [1] * 6 + [1] * 14
    ms = {f"m{i}": pat_a for i in range(12)}; ms2 = {f"m{i}": pat_b for i in range(12)}
    rep = cmp.analyze({"A": {}, "B": {}}, {"A": _pq(ms), "B": _pq(ms2)}, "retrieval", list(ms), primary=["m0"], n_boot=2000)
    rows = {r["metric"]: r for r in rep["pairs"][0]["rows"]}
    assert rows["m0"]["primary"] and rows["m0"]["p_holm"] == rows["m0"]["p"] and rows["m0"]["verdict"] == "tốt hơn"
    assert rows["m1"]["p"] == pytest.approx(0.03125) and rows["m1"]["p_holm"] > 0.3 and rows["m1"]["verdict"] == "xu hướng tốt hơn"
    s = rep["pairs"][0]["summary"]
    assert s["tốt hơn"] == 1 and s["xu hướng tốt hơn"] == 11


def test_analyze_is_reproducible_and_all_pairs_covers_every_pair():
    r = np.random.default_rng(3)
    pq = {l: _pq({"chunk.mrr": r.random(20)}) for l in "ABC"}
    r1 = cmp.analyze({l: {} for l in "ABC"}, pq, "retrieval", ["chunk.mrr"], all_pairs=True, n_boot=1000, seed=5)
    r2 = cmp.analyze({l: {} for l in "ABC"}, pq, "retrieval", ["chunk.mrr"], all_pairs=True, n_boot=1000, seed=5)
    assert r1 == r2 and [(p["a"], p["b"]) for p in r1["pairs"]] == [("A", "B"), ("A", "C"), ("B", "C")]
    assert "Bonferroni α/3 = 0.0167" in cmp.render_markdown(r1, {"info": {}, "warnings": []})
    assert len(cmp.analyze({l: {} for l in "ABC"}, pq, "retrieval", ["chunk.mrr"], n_boot=500)["pairs"]) == 2     # mặc định: so với nền


# ---------------------------------------------------------------- dựng file run giả để kiểm tra nạp + so sánh đầu-cuối
def _gold(dieu, khoan=None, diem=None, doc=D168):
    return {"doc": doc, "dieu": dieu, "khoan": khoan, "diem": diem}


def _ref(c):
    return {"id": c, "doc": c.split("|")[0], "dieu": c.split("|")[1], "khoan": None if c.split("|")[2] == "None" else c.split("|")[2],
            "diem": None if c.split("|")[3] == "None" else c.split("|")[3]}


QS = [{"id": f"Q{i}", "type": "temporal" if i < 4 else "lookup", "split": "dev", "gold_refs": [_gold(str(10 + i), "1", "a")], "facts": [], "expected_behavior": "answer"} for i in range(8)]


def make_retrieval_run(tmp_path, name, ranks, split="dev", retriever="sysA", created="2026-11-26T01:00:00+00:00", qhash=None, qpath=None, break_summary=False):
    """ranks[i] = hạng (1-based) của gold câu i trong danh sách xếp hạng, None nếu không có trong top-12."""
    results, reach, per_q = {}, [], {}
    for q, rk in zip(QS, ranks):
        g = q["gold_refs"][0]; gid = f"{g['doc']}|{g['dieu']}|{g['khoan']}|{g['diem']}"
        lst = [f"{D168}|99|1|{chr(97 + j)}" for j in range(12)]
        if rk:
            lst[rk - 1] = gid
        results[q["id"]] = {"retrieved": [_ref(c) for c in lst]}
        per_q[q["id"]] = {"type": q["type"], "retrieved_top10": [{"id": c, "score": 1.0} for c in lst[:10]]}
        for lv in ("chunk", "dieu"):
            reach.append({"id": q["id"], "type": q["type"], "level": lv, "best_gold_rank": rk})
    ks = (1, 3, 5, 10)
    metrics = {lv: {"all": retrieval_metrics(QS, results, ks, lv)} for lv in ("chunk", "dieu")}
    if break_summary:
        metrics["chunk"]["all"]["mrr"] += 0.2
    d = {"retriever": retriever, "split": split, "created_utc": created, "eval_status": "reviewed", "n_questions": len(QS), "config": {"eval": {"ks": list(ks)}},
         "metrics": metrics, "reachability": reach, "per_question": per_q}
    if qhash:
        d["questions_sha256"] = qhash
    p = tmp_path / name
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return str(p)


@pytest.fixture
def qfile(tmp_path):
    p = tmp_path / "q.jsonl"
    p.write_text("\n".join(json.dumps(q, ensure_ascii=False) for q in QS), encoding="utf-8")
    return str(p)


CFG = {"runs_dir": "runs", "eval": {"questions": "x", "default_split": "dev"}}


def test_retrieval_per_question_matches_the_summary_and_definitions(tmp_path, qfile):
    run = cmp.load_run(make_retrieval_run(tmp_path, "a.json", [1, 2, 6, None, 1, 3, 11, 1]))
    pq = cmp.retrieval_per_question(run, {q["id"]: q for q in QS})
    assert pq["chunk.mrr"]["Q2"] == pytest.approx(1 / 6) and pq["chunk.mrr"]["Q3"] == 0.0
    assert pq["chunk.hit@5"]["Q2"] == 0.0 and pq["chunk.hit@5"]["Q1"] == 1.0
    assert pq["chunk.recall@10"]["Q6"] == 0.0 and pq["chunk.recall@10"]["Q5"] == 1.0         # Q6 hạng 11: ngoài top10 nên recall@10 = 0 nhưng MRR > 0
    assert pq["chunk.mrr"]["Q6"] == pytest.approx(1 / 11)
    assert cmp.verify_against_summary(run, pq) == []


def test_verify_against_summary_flags_inconsistent_run(tmp_path):
    run = cmp.load_run(make_retrieval_run(tmp_path, "bad.json", [1, 2, 3, 4, 5, 6, 7, 8], break_summary=True))
    pq = cmp.retrieval_per_question(run, {q["id"]: q for q in QS})
    assert any("chunk.mrr" in b for b in cmp.verify_against_summary(run, pq))


def test_end_to_end_retrieval_comparison_with_multiple_runs_and_warnings(tmp_path, qfile):
    a1 = make_retrieval_run(tmp_path, "a1.json", [3, 3, 5, None, 2, 4, 6, 3], retriever="A")
    a2 = make_retrieval_run(tmp_path, "a2.json", [3, 3, 5, None, 2, 4, 6, 3], retriever="A")
    b = make_retrieval_run(tmp_path, "b.json", [1, 1, 1, 2, 2, 4, 6, 3], retriever="B", qhash="deadbeef")
    rep, meta = cmp.run_comparison([f"A={a1},{a2}", f"B={b}"], CFG, questions_path=qfile, n_boot=1500)
    row = {r["metric"]: r for r in rep["pairs"][0]["rows"]}["dieu.mrr"]
    assert row["n_pairs"] == 8 and row["delta"] > 0 and row["wins_b"] >= 4 and rep["primary"] == ["dieu.mrr"]
    assert any("questions_sha256 lệch" in w for w in meta["warnings"]) and any("không ghi questions_sha256" in w for w in meta["warnings"])
    assert "2 lần chạy" in meta["info"]["hệ thống"]
    md = cmp.render_markdown(rep, meta)
    assert "★ Điều MRR" in md and "CI của Δ" in md and "Cách đọc" in md


def test_comparison_guards_against_mixing_kinds_and_splits(tmp_path, qfile):
    a = make_retrieval_run(tmp_path, "a.json", [1] * 8, retriever="A")
    t = make_retrieval_run(tmp_path, "t.json", [1] * 8, retriever="T", split="test")
    with pytest.raises(SystemExit, match="split khác nhau"):
        cmp.run_comparison([a, t], CFG, questions_path=qfile)
    rep, meta = cmp.run_comparison([a, t], CFG, questions_path=qfile, force=True, n_boot=300)
    assert rep["pairs"]
    gen = tmp_path / "g.json"
    gen.write_text(json.dumps({"retriever": "G", "split": "dev", "generation_eval": {}, "per_question": {"Q0": {"answer": "x"}}}), encoding="utf-8")
    with pytest.raises(SystemExit, match="Không trộn lẫn"):
        cmp.run_comparison([a, str(gen)], CFG, questions_path=qfile)
    dry = tmp_path / "d.json"
    dry.write_text(json.dumps({"retriever": "G", "split": "dev", "dry_run": True, "generation_eval": None, "per_question": {"Q0": {"answer": "[DRY]"}}}), encoding="utf-8")
    with pytest.raises(ValueError, match="dry-run"):
        cmp.load_run(str(dry))


def test_latest_picks_the_newest_run_by_created_utc(tmp_path, qfile):
    make_retrieval_run(tmp_path, "old.json", [5] * 8, retriever="A", created="2026-11-25T00:00:00+00:00")
    new = make_retrieval_run(tmp_path, "new.json", [1] * 8, retriever="A", created="2026-11-26T00:00:00+00:00")
    make_retrieval_run(tmp_path, "other_split.json", [2] * 8, retriever="A", split="test", created="2026-11-27T00:00:00+00:00")
    assert cmp.find_latest(tmp_path, "A", "dev", "retrieval") == new
    with pytest.raises(SystemExit):
        cmp.find_latest(tmp_path, "Z", "dev")


def test_by_type_flags_small_groups(tmp_path, qfile):
    a = make_retrieval_run(tmp_path, "a.json", [3, 3, 3, 3, 3, 3, 3, 3], retriever="A")
    b = make_retrieval_run(tmp_path, "b.json", [1, 1, 1, 1, 3, 3, 3, 3], retriever="B")
    rep, _ = cmp.run_comparison([a, b], CFG, questions_path=qfile, by_type=True, n_boot=500)
    rows = {(r["metric"], r["type"]): r for r in rep["by_type"]}
    assert rows[("dieu.mrr", "temporal")]["delta"] > 0 and rows[("dieu.mrr", "temporal")]["small_n"] is True    # n=4 < 10
    assert rows[("dieu.mrr", "lookup")]["delta"] == 0


# ---------------------------------------------------------------- so sánh KẾT QUẢ SINH (đồ thị tổng hợp)
GCORPUS = [
    {"id": f"{D168}|42|1|b", "doc": D168, "dieu": "42", "khoan": "1", "diem": "b", "text": "Phạt 5.000.000 đồng.", "index_text": "Phạt 5.000.000 đồng."},
    {"id": f"{D238}|13|None|None", "doc": D238, "dieu": "13", "khoan": None, "diem": None, "text": "Điều 42 mới: 37.500.000 đồng.", "index_text": "Điều 42 mới: 37.500.000 đồng."},
]


@pytest.fixture
def ggraph(tmp_path):
    am = tmp_path / "am.csv"
    with open(am, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow("van_ban_sua,dieu_sua,van_ban_bi_sua,dieu,khoan,diem,hanh_dong,hieu_luc_tu,trang_pdf,ghi_chu".split(","))
        w.writerow([D238, "13", D168, "42", "", "", "sua_doi_bo_sung", "2026-08-15", "1", ""])
    return AmendmentGraph.from_csv(am, GCORPUS)


GQS = [{"id": f"G{i}", "type": "temporal", "split": "dev", "as_of": "2026-11-22", "expected_behavior": "answer", "facts": ["37.500.000"],
        "gold_refs": [{"doc": D238, "dieu": "13", "khoan": None, "diem": None}]} for i in range(6)]
GOOD = "Theo Điều 13 NĐ 238/2026, mức phạt đến 37.500.000 đồng."
BAD = "Mức phạt 5.000.000 đồng theo điểm b khoản 1 Điều 42 NĐ 168/2024."


def make_gen_run(tmp_path, name, answers, retriever="gen", **extra):
    per_q = {}
    for q, ans in zip(GQS, answers):
        rec = {"answer": ans, "citations": None, "retrieved_ids": [f"{D238}|13|None|None"], "finish_reason": "STOP", "error": None, "structured": False}
        rec.update(ans if isinstance(ans, dict) else {})
        if isinstance(ans, dict):
            rec["answer"] = ans.get("answer", "")
        per_q[q["id"]] = rec
    d = {"retriever": retriever, "model": "m", "split": "dev", "created_utc": "2026-11-26T02:00:00+00:00", "generation_eval": {}, "per_question": per_q}
    d.update(extra)
    p = tmp_path / name
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return str(p)


def test_generation_per_question_drops_invalid_and_scores_temporal_errors(tmp_path, ggraph):
    run = cmp.load_run(make_gen_run(tmp_path, "g.json", [GOOD, BAD, {"answer": "", "error": "HTTP 429", "finish_reason": "ERROR"}, {"answer": "Phạt 37", "finish_reason": "MAX_TOKENS"}, GOOD, GOOD]))
    pq = cmp.generation_per_question(run, {q["id"]: q for q in GQS}, ggraph)
    assert set(pq["temporal_error"]) == {"G0", "G1", "G4", "G5"}                     # G2 (lỗi API) và G3 (cắt cụt) bị loại, không bị tính là sai
    assert pq["temporal_error"]["G1"] == 1.0 and pq["temporal_error"]["G0"] == 0.0
    assert pq["facts_all"]["G0"] == 1.0 and pq["facts_all"]["G1"] == 0.0


def test_end_to_end_generation_comparison_pairs_only_valid_questions(tmp_path, ggraph):
    a = make_gen_run(tmp_path, "a.json", [BAD, BAD, BAD, BAD, GOOD, GOOD], retriever="sinh_A")
    b = make_gen_run(tmp_path, "b.json", [GOOD, GOOD, GOOD, {"answer": "", "error": "HTTP 500", "finish_reason": "ERROR"}, GOOD, GOOD], retriever="sinh_B")
    qf = tmp_path / "gq.jsonl"
    qf.write_text("\n".join(json.dumps(q, ensure_ascii=False) for q in GQS), encoding="utf-8")
    rep, meta = cmp.run_comparison([a, b], CFG, questions_path=str(qf), graph=ggraph, n_boot=1500, primary=["temporal_error"])
    rows = {r["metric"]: r for r in rep["pairs"][0]["rows"]}
    te = rows["temporal_error"]
    assert te["n_pairs"] == 5 and te["delta"] == pytest.approx(-0.6) and te["wins_b"] == 3 and te["wins_a"] == 0     # G3 (lỗi hạ tầng của B) bị loại khỏi cặp
    assert te["p"] == pytest.approx(0.25) and te["verdict"] == "chưa phân biệt được"        # 3 thắng/0 thua trên 5 cặp: công cụ KHÔNG khẳng định
    assert any("Số câu có kết quả khác nhau" in w for w in meta["warnings"])
    assert rows["facts_all"]["delta"] > 0


# ---------------------------------------------------------------- hồi quy trên các run thật (bỏ qua nếu không có)
@pytest.mark.skipif(not (os.path.isdir("runs") and any("hybrid+temporal_dev" in f for f in os.listdir("runs"))), reason="cần runs/ thật")
def test_real_runs_hybrid_vs_hybrid_temporal_dev_is_consistent():
    from src.config import load_config
    rep, meta = cmp.run_comparison(["hybrid", "hybrid+temporal"], load_config("configs/baseline.yaml"), kind="retrieval", latest=True, split="dev", n_boot=3000)
    assert not [w for w in meta["warnings"] if "đối chiếu số tổng hợp" in w]           # số tính lại khớp số tổng hợp trong file run
    row = {r["metric"]: r for r in rep["pairs"][0]["rows"]}["dieu.mrr"]
    assert row["n_pairs"] == 40 and row["delta"] == pytest.approx(0.080, abs=0.005) and row["ci"][0] > 0
