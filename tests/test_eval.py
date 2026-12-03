import json
from src.eval import metrics, check_questions


def test_checker_continues_after_invalid_field_types(tmp_path):
    good = Q("ok", [])
    path = tmp_path / "questions.jsonl"
    rows = [dict(good, gold_refs=None), dict(good, facts=[[None]]), dict(good, gold_refs=[{}]), good]
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf8")
    valid, issues = check_questions.check(path, corpus=[])
    assert valid == [good]
    assert [line for line, _ in issues] == [1, 2, 3]

def Q(id_, refs, facts=(), behavior="answer", type_="lookup", anchors=()):
    return {"id": id_, "type": type_, "as_of": "2026-11-22", "question": "?", "answer": "a", "gold_refs": refs,
            "anchors": list(anchors), "facts": list(facts), "expected_behavior": behavior}
G = lambda d, k=None, dm=None, doc="X": {"doc": doc, "dieu": d, "khoan": k, "diem": dm}

def test_perfect_and_empty_retrieval():
    qs = [Q("a", [G("1", "2", "a")]), Q("b", [G("3")])]
    perfect = {"a": {"retrieved": [G("1", "2", "a")]}, "b": {"retrieved": [G("9"), G("3")]}}
    m = metrics.retrieval_metrics(qs, perfect, ks=(1, 3))
    assert m["hit@3"] == 1.0 and m["recall@3"] == 1.0 and m["hit@1"] == 0.5 and m["mrr"] == 0.75
    assert metrics.retrieval_metrics(qs, {}, ks=(1,))["hit@1"] == 0.0

def test_dieu_level_matches_when_chunk_granularity_differs():
    qs = [Q("a", [G("13")])]
    res = {"a": {"retrieved": [G("13", "8", "b")]}}
    assert metrics.retrieval_metrics(qs, res, ks=(1,), level="chunk")["hit@1"] == 0.0
    assert metrics.retrieval_metrics(qs, res, ks=(1,), level="dieu")["hit@1"] == 1.0

def test_facts_and_refusal():
    qs = [Q("a", [G("1")], facts=["18.000.000", "04 điểm"]), Q("o", [], behavior="refuse_out_of_corpus", type_="out_of_corpus")]
    res = {"a": {"answer": "Phạt 18.000.000 đồng, trừ 04  điểm"}, "o": {"answer": "Không có thông tin trong corpus"}}
    m = metrics.answer_metrics(qs, res)
    assert m["facts_coverage_mean"] == 1.0 and m["refusal_rate_on_should_refuse"] == 1.0
    assert metrics.answer_metrics(qs, {"a": {"answer": "x"}, "o": {"answer": "Mức phạt là 5 triệu"}})["refusal_rate_on_should_refuse"] == 0.0

def test_checker_flags_missing_ref_and_fact(tmp_path, monkeypatch):
    corpus = tmp_path / "c.jsonl"
    corpus.write_text(json.dumps({"dieu": "1", "khoan": "2", "diem": "a", "text": "Phạt 18.000.000 đồng"}, ensure_ascii=False) + "\n", encoding="utf-8")
    monkeypatch.setattr(check_questions, "FILES", {"X": str(corpus)})
    good = Q("g", [G("1", "2", "a")], anchors=["18.000.000"])
    bad_fact = Q("f", [G("1", "2", "a")], anchors=["99.000.000"])
    bad_ref = Q("r", [G("7", "7", "z")])
    qf = tmp_path / "q.jsonl"
    qf.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in (good, bad_fact, bad_ref)), encoding="utf-8")
    _, issues = check_questions.check(str(qf))
    ids = sorted(i[0] for i in issues)
    assert ids == ["f", "r"]


def test_distractor_hits_and_variant_split_check(tmp_path, monkeypatch):
    qs = [dict(Q("o", [], behavior="refuse_out_of_corpus", type_="out_of_corpus"), distractor_refs=[G("18", "2", "b")])]
    res_hit = {"o": {"retrieved": [G("18", "2", "b")]}}
    assert metrics.distractor_hits(qs, res_hit, k=3)["lure_in_top3_rate"] == 1.0
    assert metrics.distractor_hits(qs, {"o": {"retrieved": [G("1")]}}, k=3)["lure_in_top3_rate"] == 0.0
    corpus = tmp_path / "c.jsonl"
    corpus.write_text(json.dumps({"dieu": "1", "khoan": None, "diem": None, "text": "x"}) + "\n", encoding="utf-8")
    monkeypatch.setattr(check_questions, "FILES", {"X": str(corpus)})
    a = dict(Q("a", [G("1")]), split="dev"); b = dict(Q("b", [G("1")]), split="test", variant_of="a")
    c = dict(Q("c", [G("1")]), split="dev", variant_of="zzz")
    qf = tmp_path / "q.jsonl"; qf.write_text("\n".join(json.dumps(x) for x in (a, b, c)), encoding="utf-8")
    _, issues = check_questions.check(str(qf))
    ids = {i[0] for i in issues}
    assert {"b", "c"} <= ids                                        # b: split khác câu gốc; c: variant_of không tồn tại
    assert any("rò rỉ dev/test" in i[1] for i in issues)           # a (dev) và b (test) dùng chung chunk gold


def test_wildcard_diem_matches_any_chunk_of_khoan_but_not_other_khoan():
    gold = [G("56", "1", "*")]
    q = Q("w", gold)
    hit = {"w": {"retrieved": [G("56", "1", "b")]}}
    miss = {"w": {"retrieved": [G("56", "2", "a")]}}
    assert metrics.retrieval_metrics([q], hit, ks=(1,))["hit@1"] == 1.0
    assert metrics.retrieval_metrics([q], miss, ks=(1,))["hit@1"] == 0.0
    assert metrics.best_rank(q, [G("9"), G("56", "1", "d")]) == 2

def test_fact_normalisation_ranges_dates_and_alternatives():
    ans = "Phạt từ 6–8 triệu, hiệu lực 01/07/2026, trẻ cao dưới 1,35 m, 400.000-600.000 đồng"
    assert metrics.fact_present(["6 triệu", "6.000.000"], ans) and metrics.fact_present(["8 triệu"], ans)
    assert metrics.fact_present(["01 tháng 7 năm 2026", "01/07/2026"], ans)
    assert metrics.fact_present(["1,35 mét", "1,35 m"], ans)
    assert metrics.fact_present("400.000", ans) and metrics.fact_present("600.000", ans)
    assert not metrics.fact_present("99.000.000", ans)

def test_checker_flags_answer_that_fails_its_own_facts(tmp_path, monkeypatch):
    corpus = tmp_path / "c.jsonl"
    corpus.write_text(json.dumps({"dieu": "1", "khoan": None, "diem": None, "text": "x"}) + "\n", encoding="utf-8")
    monkeypatch.setattr(check_questions, "FILES", {"X": str(corpus)})
    q = dict(Q("a", [G("1")], facts=["18 triệu"]), answer="Phạt 20 triệu", split="dev")
    qf = tmp_path / "q.jsonl"; qf.write_text(json.dumps(q), encoding="utf-8")
    _, issues = check_questions.check(str(qf))
    assert any("không thoả fact" in i[1] for i in issues)

def test_leakage_detects_shared_gold_chunk_across_splits_but_not_hubs():
    qs = [dict(Q(f"q{i}", [G("1", "1", "a")]), split=("dev" if i == 0 else "test")) for i in range(2)]
    shared, hubs = check_questions.leakage(qs)
    assert len(shared) == 1 and not hubs
    many = [dict(Q(f"h{i}", [G("2", "1", "b")]), split=("dev" if i == 0 else "test")) for i in range(check_questions.HUB_THRESHOLD + 1)]
    shared, hubs = check_questions.leakage(many)
    assert not shared and len(hubs) == 1


def test_generation_citations_temporal_errors_and_refusal(tmp_path):
    import csv
    from src.eval import generation
    from src.retrieval.amendments import AmendmentGraph

    corpus = [
        {"id": "168/2024/NĐ-CP|42|1|b", "doc": "168/2024/NĐ-CP", "dieu": "42", "khoan": "1", "diem": "b", "text": "x"},
        {"id": "238/2026/NĐ-CP|13|None|None", "doc": "238/2026/NĐ-CP", "dieu": "13", "khoan": None, "diem": None, "text": "y"},
        {"id": "168/2024/NĐ-CP|6|3|m", "doc": "168/2024/NĐ-CP", "dieu": "6", "khoan": "3", "diem": "m", "text": "z"},
    ]
    am = tmp_path / "am.csv"
    with open(am, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow("van_ban_sua,dieu_sua,van_ban_bi_sua,dieu,khoan,diem,hanh_dong,hieu_luc_tu,trang_pdf,ghi_chu,ap_dung_tu".split(","))
        w.writerow(["238/2026/NĐ-CP", "13", "168/2024/NĐ-CP", "42", "", "", "sua_doi_bo_sung", "2026-08-15", "8", "", ""])
    oe = tmp_path / "oe.csv"
    with open(oe, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow("doc,dieu,khoan,diem,hieu_luc_tu,nguon_chunk,ghi_chu".split(","))
        w.writerow(["168/2024/NĐ-CP", "6", "3", "m", "2026-01-01", "", ""])
    graph = AmendmentGraph.from_csv(am, corpus, original_effective_path=oe)

    # 1. Trích dẫn đa trật tự + không gán nhầm NĐ 238 cho Điều 42 khi có "sau khi được ... viết lại"
    cits = generation.parse_citations("Điều 42 sau khi được NĐ 238/2026 viết lại; điểm b khoản 1 Điều 42 NĐ 168.")
    assert any(c["dieu"] == "42" and c["doc"] is None for c in cits)
    assert any(c["dieu"] == "42" and c["khoan"] == "1" and c["diem"] == "b" and c["doc"] == "168/2024/NĐ-CP" for c in cits)

    # 2. Lỗi thời gian: trích điều khoản bị thay hoặc chưa hiệu lực như thể đang áp dụng
    q_sup = dict(Q("t1", [G("13", doc="238/2026/NĐ-CP")]), as_of="2026-09-01")
    q_fut = dict(Q("t2", [G("42", "1", "b", doc="168/2024/NĐ-CP")]), as_of="2026-03-01")
    q_nye = dict(Q("t3", []), as_of="2025-06-01")
    bad = {
        "t1": {"answer": "Phạt tối đa 5.000.000 đồng theo điểm b khoản 1 Điều 42 NĐ 168/2024."},
        "t2": {"answer": "Phạt tối đa 37.500.000 đồng theo Điều 13 NĐ 238/2026."},
        "t3": {"answer": "Bị phạt theo điểm m khoản 3 Điều 6 NĐ 168/2024."},
    }
    te_bad = generation.temporal_errors([q_sup, q_fut, q_nye], bad, graph)
    assert te_bad["n_questions_with_error"] == 3
    assert {e["error"] for e in te_bad["errors"]} == {"superseded_cited_as_current", "future_amendment_cited", "not_yet_effective_cited"}

    good = {
        "t1": {"answer": "Điểm b khoản 1 Điều 42 NĐ 168/2024 đã được viết lại bởi Điều 13 NĐ 238/2026."},
        "t2": {"answer": "Điều 13 NĐ 238/2026 chưa có hiệu lực, hiệu lực từ 15/08/2026."},
        "t3": {"answer": "Điểm m khoản 3 Điều 6 NĐ 168/2024 chưa có hiệu lực, áp dụng từ 01/01/2026."},
    }
    assert generation.temporal_errors([q_sup, q_fut, q_nye], good, graph)["n_questions_with_error"] == 0

    # 3. Từ chối 2 chiều + bác bỏ tiền đề sai
    q_ref = [
        dict(Q("c14", [], behavior="refuse_out_of_corpus", type_="colloquial")),
        dict(Q("o4", [], behavior="correct_false_premise", type_="false_premise")),
        dict(Q("s3", [G("6", "3", "a", doc="168/2024/NĐ-CP")], behavior="answer")),
    ]
    rb = generation.refusal_metrics(q_ref, {
        "c14": {"answer": "Corpus không có hướng dẫn nộp phạt trực tuyến; hệ thống phải từ chối."},
        "o4": {"answer": "Luật 36 chỉ có 89 Điều, không tồn tại Điều 99."},
        "s3": {"answer": "Không có thông tin trong corpus.", "refused": True},
    })
    assert rb["refusal_recall"] == 1.0 and rb["over_refusal_count"] == 1 and rb["over_refusal_ids"] == ["s3"]


def test_temporal_errors_sentence_scoped_doc_inference_and_mutations(tmp_path):
    import csv
    from src.eval import generation
    from src.retrieval.amendments import AmendmentGraph

    corpus = [
        {"id": "168/2024/NĐ-CP|42|1|b", "doc": "168/2024/NĐ-CP", "dieu": "42", "khoan": "1", "diem": "b", "text": "Phạt 5.000.000 đồng."},
        {"id": "168/2024/NĐ-CP|42|2|b", "doc": "168/2024/NĐ-CP", "dieu": "42", "khoan": "2", "diem": "b", "text": "Phạt 37.500.000 đồng."},
        {"id": "238/2026/NĐ-CP|13|None|None", "doc": "238/2026/NĐ-CP", "dieu": "13", "khoan": None, "diem": None, "text": "Điều 42..."},
        {"id": "36/2024/QH15|64|1|None", "doc": "36/2024/QH15", "dieu": "64", "khoan": "1", "diem": None, "text": "10 giờ ngày, 48 giờ tuần."},
        {"id": "118/2025/QH15|7|15|None", "doc": "118/2025/QH15", "dieu": "7", "khoan": "15", "diem": None, "text": "Bộ luật Lao động."},
        {"id": "168/2024/NĐ-CP|50|1|đ", "doc": "168/2024/NĐ-CP", "dieu": "50", "khoan": "1", "diem": "đ", "text": "GPLX bị tước."},
        {"id": "238/2026/NĐ-CP|17|None|None", "doc": "238/2026/NĐ-CP", "dieu": "17", "khoan": None, "diem": None, "text": "GPLX quốc tế."},
        {"id": "168/2024/NĐ-CP|6|3|m", "doc": "168/2024/NĐ-CP", "dieu": "6", "khoan": "3", "diem": "m", "text": "Trẻ em hàng ghế đầu."},
    ]
    am = tmp_path / "am.csv"
    with open(am, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow("van_ban_sua,dieu_sua,van_ban_bi_sua,dieu,khoan,diem,hanh_dong,hieu_luc_tu,trang_pdf,ghi_chu,ap_dung_tu".split(","))
        w.writerow(["238/2026/NĐ-CP", "13", "168/2024/NĐ-CP", "42", "", "", "sua_doi_bo_sung", "2026-08-15", "8", "", ""])
        w.writerow(["118/2025/QH15", "7.15", "36/2024/QH15", "64", "1", "", "sua_doi_bo_sung", "2026-07-01", "20", "", ""])
        w.writerow(["238/2026/NĐ-CP", "17.1", "168/2024/NĐ-CP", "50", "1", "đ", "sua_doi_bo_sung", "2026-08-15", "12", "", ""])
    oe = tmp_path / "oe.csv"
    with open(oe, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow("doc,dieu,khoan,diem,hieu_luc_tu,nguon_chunk,ghi_chu".split(","))
        w.writerow(["168/2024/NĐ-CP", "6", "3", "m", "2026-01-01", "", ""])
    graph = AmendmentGraph.from_csv(am, corpus, original_effective_path=oe)

    # Mutation test: 5 câu cố tình sai thời gian (kể cả câu thiếu doc hoặc có từ khoá lịch sử/ngày ở CÂU KHÁC)
    mut_qs = [
        dict(Q("m1", []), as_of="2026-11-22"),
        dict(Q("m2", []), as_of="2026-11-22"),
        dict(Q("m3", []), as_of="2026-11-22"),
        dict(Q("m4", []), as_of="2026-03-01"),
        dict(Q("m5", []), as_of="2025-06-01"),
    ]
    mut_res = {
        "m1": {"answer": "Mức phạt 5.000.000 đồng (điểm b khoản 1 Điều 42 NĐ 168/2024). Trước khi sửa, quy định cũng từng là 5 triệu."},
        "m2": {"answer": "Theo NĐ 168/2024, cấp huyện được phạt tối đa 37.500.000 đồng (khoản 2 Điều 42). Lưu ý quy định khác áp dụng từ 2025-01-01."},
        "m3": {"answer": "Hôm nay lái xe tối đa 10 giờ/ngày theo khoản 1 Điều 64 Luật 36/2024. Trước khi có luật mới, quy định tương tự."},
        "m4": {"answer": "Hôm nay áp dụng Điều 13 NĐ 238/2026. Trước khi ban hành, mức phạt thấp hơn."},
        "m5": {"answer": "Phạt theo điểm m khoản 3 Điều 6 NĐ 168/2024. Nhiều điều khoản khác áp dụng từ 2025-01-01."},
    }
    te = generation.temporal_errors(mut_qs, mut_res, graph)
    assert te["n_questions_with_error"] == 5 and te["temporal_error_rate"] == 1.0

    # Grounding check: bắt trích dẫn ngoài ngữ cảnh và số tiền bịa
    gr = generation.grounding_metrics(
        [Q("g1", [])],
        {"g1": {"answer": "Phạt 99.000.000 đồng theo Điều 99 NĐ 168/2024.", "retrieved_ids": ["168/2024/NĐ-CP|42|1|b"]}},
        graph,
    )
    assert gr["ungrounded_citation_questions"] == 1 and gr["ungrounded_amount_questions"] == 1


def test_numeric_facts_have_numeric_boundaries():
    assert not metrics.fact_present("400.000", "1.400.000 đồng")
    assert not metrics.fact_present("5 triệu", "15 triệu đồng")

