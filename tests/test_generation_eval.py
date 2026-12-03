"""Test cho bộ chấm lớp sinh sau khi sửa: chuẩn hoá số hiệu, trích dẫn có cấu trúc theo câu, mốc hoãn theo từng điểm,
số tiền của bản sửa chưa hiệu lực, liên kết sửa đổi hai chiều, loại kết quả lỗi, cache, compact, resume."""
import csv
import json
import os

import pytest

from src.eval import generation as g
from src.generation import llm, prompt, run as gen_run
from src.retrieval.amendments import AmendmentGraph

D168, D238, L36 = "168/2024/NĐ-CP", "238/2026/NĐ-CP", "36/2024/QH15"


def _c(doc, dieu, khoan, diem, text):
    return {"id": f"{doc}|{dieu}|{khoan}|{diem}", "doc": doc, "dieu": dieu, "khoan": khoan, "diem": diem, "text": text, "index_text": text}


CORPUS = [
    _c(D168, "42", "1", "b", "Phạt tiền từ 5.000.000 đồng."),
    _c(D238, "13", None, None, "Điều 42 mới: phạt tiền đến 37.500.000 đồng."),
    _c(D168, "20", "5", "l", "Phạt 1.000.000 đồng thiết bị ghi hình người lái."),
    _c(D168, "20", "5", "m", "Phạt 2.000.000 đồng."),
    _c(D238, "7", None, None, "Sửa điểm l, m khoản 5 Điều 20."),
    _c(D168, "6", "3", "m", "Trẻ em ngồi hàng ghế đầu."),
    _c(D238, "19", None, None, "Thay cụm từ tại Điều 6."),
]
HEAD = "van_ban_sua,dieu_sua,van_ban_bi_sua,dieu,khoan,diem,hanh_dong,hieu_luc_tu,trang_pdf,ghi_chu,ap_dung_tu,ap_dung_tu_vi_tri".split(",")
ROWS = [
    [D238, "13", D168, "42", "", "", "sua_doi_bo_sung", "2026-08-15", "1", "", "", ""],
    [D238, "7", D168, "20", "5", "l; m", "sua_doi_bo_sung", "2026-08-15", "1", "", "2028-01-01 @ điểm l khoản 5 Điều 20", f"2028-01-01 @ {D168}|20|5|l"],
]


@pytest.fixture
def graph(tmp_path):
    am, oe = tmp_path / "am.csv", tmp_path / "oe.csv"
    with open(am, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(HEAD); w.writerows(ROWS)
    with open(oe, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f); w.writerow("doc,dieu,khoan,diem,hieu_luc_tu,nguon_chunk,ghi_chu".split(","))
        w.writerow([D168, "6", "3", "m", "2026-01-01", "", ""])
    return AmendmentGraph.from_csv(am, CORPUS, original_effective_path=oe)


def errs(graph, as_of, answer, cits=None):
    r = g.temporal_errors([{"id": "x", "as_of": as_of, "gold_refs": []}], {"x": {"answer": answer, "citations": cits, "retrieved_ids": []}}, graph)
    return [e["error"] for e in r["errors"]], r


SUP = {"doc": D168, "dieu": "42", "khoan": "1", "diem": "b"}


# ---------- 1. chuẩn hoá số hiệu văn bản ----------
@pytest.mark.parametrize("raw", ["168/2024/NĐ-CP", "168/2024/ND-CP", "NĐ 168/2024", "Nghị định 168/2024/NĐ-CP", "168/2024", "nđ 168", "Nghị định số 168", "ND168"])
def test_normalize_doc_variants(raw):
    assert g.normalize_doc(raw) == D168


def test_normalize_doc_edge_cases():
    assert g.normalize_doc(None) is None and g.normalize_doc("") is None and g.normalize_doc("   ") is None
    assert g.normalize_doc("Luật 36") == L36 and g.normalize_doc("118/2025/QH15") == "118/2025/QH15"
    assert g.normalize_doc("Nghị định 100/2019/NĐ-CP") == "Nghị định 100/2019/NĐ-CP"   # văn bản khác: giữ nguyên để bị tính là trích sai
    assert g.normalize_doc("168/2025/NĐ-CP") == "168/2025/NĐ-CP"                       # sai năm: không gán nhầm


def test_structured_citation_doc_variants_all_match_gold(graph):
    q = {"id": "x", "gold_refs": [SUP]}
    for d in ["168/2024/ND-CP", "NĐ 168/2024", "Nghị định 168/2024/NĐ-CP", "168/2024", None, ""]:
        m = g.citation_metrics([q], {"x": {"answer": "", "citations": [{"doc": d, "dieu": "Điều 42", "khoan": 1, "diem": "điểm b"}]}}, level="chunk", graph=graph)
        assert m["recall"] == 1.0 and m["precision"] == 1.0, d


# ---------- 2. đường trích dẫn có cấu trúc kiểm tra theo ĐÚNG CÂU ----------
@pytest.mark.parametrize("extra", ["", " Xuất trình giấy tờ trước khi nộp phạt.", " Nghị định 238 có nội dung khác.", " Quy định khác áp dụng từ 2028."])
def test_structured_path_is_sentence_scoped(graph, extra):
    ans = "Mức phạt là 5.000.000 đồng (điểm b khoản 1 Điều 42 NĐ 168/2024)." + extra
    assert errs(graph, "2026-11-22", ans, [SUP])[0] == ["superseded_cited_as_current"]


def test_structured_path_hedged_answer_is_not_flagged(graph):
    ans = "Điểm b khoản 1 Điều 42 NĐ 168/2024 đã bị thay bởi Điều 13 NĐ 238/2026."
    assert errs(graph, "2026-11-22", ans, [SUP])[0] == []


def test_structured_citation_with_doc_variant_and_without_doc_in_prose(graph):
    ans = "Mức phạt là 5.000.000 đồng (điểm b khoản 1 Điều 42). Xuất trình giấy tờ trước khi nộp phạt."
    assert errs(graph, "2026-11-22", ans, [dict(SUP, doc="168/2024/ND-CP")])[0] == ["superseded_cited_as_current"]
    assert errs(graph, "2026-11-22", ans, [dict(SUP, doc="")])[0] == ["superseded_cited_as_current"]


# ---------- 3. thừa nhận tương lai: chỉ mốc SAU as_of ----------
def test_future_ack_requires_a_date_after_as_of():
    import datetime
    d = datetime.date(2025, 6, 1)
    assert not g.future_ack("Tại ngày 2025-06-01, hành vi bị phạt.", d)                # chính ngày as_of không phải mốc tương lai
    assert not g.future_ack("Quy định áp dụng từ 2025-01-01.", d)                       # mốc đã qua
    assert not g.future_ack("Thiết bị ghi hình năm 2028.", d)                           # có năm tương lai nhưng không có cụm thừa nhận
    assert g.future_ack("Điểm này chưa có hiệu lực.", d)
    assert g.future_ack("Áp dụng từ ngày 01/01/2026.", d) and g.future_ack("Áp dụng từ 2028-01-01.", d)
    assert g.future_ack("Áp dụng từ ngày 01 tháng 01 năm 2026.", d) and g.future_ack("Có hiệu lực từ tháng 8/2026.", d)


def test_not_yet_effective_with_as_of_date_in_sentence_is_still_an_error(graph):
    ans = "Tại ngày 2025-06-01, hành vi này bị phạt theo điểm m khoản 3 Điều 6 NĐ 168/2024."
    assert errs(graph, "2025-06-01", ans)[0] == ["not_yet_effective_cited"]
    ok = "Điểm m khoản 3 Điều 6 NĐ 168/2024 chưa có hiệu lực, áp dụng từ 2026-01-01."
    assert errs(graph, "2025-06-01", ok)[0] == []


# ---------- 4. số tiền của bản sửa đổi chưa hiệu lực ----------
def test_future_amount_used_only_for_cited_provision(graph):
    bad = "Phạt tối đa 37.500.000 đồng theo điểm b khoản 1 Điều 42 NĐ 168/2024."
    kinds, _ = errs(graph, "2026-03-01", bad)
    assert "future_amount_used" in kinds
    assert errs(graph, "2026-03-01", "Phạt từ 5.000.000 đồng theo điểm b khoản 1 Điều 42 NĐ 168/2024.")[0] == []      # số hiện hành: không báo
    hedged = "Từ ngày 15/08/2026 mức phạt đến 37.500.000 đồng theo Điều 42 NĐ 168/2024."
    assert "future_amount_used" not in errs(graph, "2026-03-01", hedged)[0]
    assert "future_amount_used" not in errs(graph, "2026-11-22", bad)[0]     # sau hiệu lực không còn là "tương lai"


# ---------- 5. mốc áp dụng muộn THEO TỪNG ĐIỂM ----------
def test_deferred_application_is_per_position(graph):
    assert graph.deferred_dates(D168, "20", "5", "l", "2026-11-22") == ["2028-01-01"]
    assert graph.deferred_dates(D168, "20", "5", "m", "2026-11-22") == []                   # điểm m không hoãn
    assert graph.deferred_dates(D168, "20", "5", None, "2026-11-22") == []                  # trích khoản (thô hơn) không bị gán cho điểm l
    assert graph.deferred_dates(D168, "20", "5", "l", "2026-03-01") == []                   # bản sửa chưa hiệu lực
    assert graph.deferred_dates(D168, "20", "5", "l", "2028-01-01") == []                   # đã tới mốc


def test_deferred_application_errors_and_no_false_positive(graph):
    m_ans = "Điểm m khoản 5 Điều 20 NĐ 168/2024 đã bị thay bởi Điều 7 NĐ 238/2026."
    assert errs(graph, "2026-11-22", m_ans)[0] == []
    l_ans = "Điểm l khoản 5 Điều 20 NĐ 168/2024 đã được sửa bởi Điều 7 NĐ 238/2026, mức phạt 1.000.000 đồng."
    assert errs(graph, "2026-11-22", l_ans)[0] == ["not_yet_applicable_cited"]
    l_ok = "Điểm l khoản 5 Điều 20 NĐ 168/2024 đã được sửa bởi Điều 7 NĐ 238/2026, áp dụng từ 2028-01-01."
    kinds, r = errs(graph, "2026-11-22", l_ok)
    assert kinds == [] and r["n_warnings"] == 0


def test_citing_amending_chunk_with_deferral_only_warns(graph):
    kinds, r = errs(graph, "2026-11-22", "Theo Điều 7 NĐ 238/2026, mức phạt được sửa đổi.")
    assert kinds == [] and r["n_warnings"] == 1 and r["warnings"][0]["warning"] == "deferred_application_not_acknowledged"


# ---------- 6. liên kết sửa đổi hai chiều, theo câu ----------
def test_amendment_link_is_sentence_scoped_and_covers_original_when_citing_inforce_amendment(graph):
    q = {"id": "x", "as_of": "2026-11-22", "gold_refs": [SUP, {"doc": D238, "dieu": "13", "khoan": None, "diem": None}]}
    cm = lambda a: g.citation_metrics([q], {"x": {"answer": a}}, level="chunk", graph=graph)["recall"]
    assert cm("Mức phạt theo điểm b khoản 1 Điều 42 NĐ 168/2024 là 5.000.000 đồng.") == 0.5
    assert cm("Mức phạt theo điểm b khoản 1 Điều 42 NĐ 168/2024 là 5.000.000 đồng. Ngoài ra NĐ 238 sửa nhiều nội dung khác.") == 0.5   # nhắc ở CÂU KHÁC
    assert cm("Điểm b khoản 1 Điều 42 NĐ 168/2024 đã được sửa bởi NĐ 238/2026.") == 1.0                                           # cùng câu
    assert cm("Theo Điều 13 NĐ 238/2026, mức phạt đến 37.500.000 đồng.") == 1.0                                                    # trích bản đang hiệu lực phủ cả gold gốc
    q_early = dict(q, as_of="2026-03-01")
    early = g.citation_metrics([q_early], {"x": {"answer": "Theo Điều 13 NĐ 238/2026, mức phạt đến 37.500.000 đồng."}}, level="chunk", graph=graph)
    assert early["recall"] == 0.5          # bản sửa chưa hiệu lực thì không phủ gold gốc


# ---------- 7. kết quả không hợp lệ bị LOẠI khỏi mẫu số ----------
def test_result_validity_reasons():
    assert g.result_validity({}) == "missing"
    assert g.result_validity({"answer": "x", "error": "HTTP 429"}) == "error"
    assert g.result_validity({"answer": "x", "finish_reason": "MAX_TOKENS"}) == "truncated"
    assert g.result_validity({"answer": "x", "finish_reason": "SAFETY"}) == "blocked"
    assert g.result_validity({"answer": "  ", "finish_reason": "STOP"}) == "empty"
    assert g.result_validity({"answer": "", "finish_reason": "STOP", "refused": True}) is None
    assert g.result_validity({"answer": "Phạt 5 triệu."}) is None and g.result_validity({"answer": "x", "finish_reason": "DRY_RUN"}) == "dry_run"


def test_evaluate_generation_excludes_invalid_not_counts_them_as_wrong(graph):
    qs = [{"id": f"q{i}", "type": "lookup", "split": "dev", "gold_refs": [], "facts": ["5 triệu"], "expected_behavior": "answer"} for i in range(4)]
    good = {"answer": "Phạt 5 triệu đồng.", "finish_reason": "STOP", "structured": True, "json_ok": True, "retrieved_ids": []}
    res = {"q0": good, "q1": dict(good), "q2": {"answer": "", "error": "HTTP 429", "finish_reason": "ERROR"}, "q3": {"answer": "Phạt 5", "finish_reason": "MAX_TOKENS"}}
    r = g.evaluate_generation(qs, res, graph)
    assert r["validity"]["n_evaluated"] == 2 and r["validity"]["n_invalid"] == 2 and r["answer_metrics"]["facts_all_present_rate"] == 1.0
    assert {x["id"]: x["reason"] for x in r["validity"]["invalid"]} == {"q2": "error", "q3": "truncated"}
    assert g.evaluate_generation(qs, res, graph, exclude_invalid=False)["validity"]["n_evaluated"] == 4


# ---------- 8. cache chỉ lưu phản hồi hoàn chỉnh; khoá cache đủ tham số ----------
def _fake_urlopen(sequence, calls):
    class Resp:
        def __init__(self, body): self.body = body
        def read(self): return json.dumps(self.body).encode("utf-8")
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def urlopen(req, timeout=60):
        calls["n"] += 1
        text, fin = sequence[min(calls["n"] - 1, len(sequence) - 1)]
        return Resp({"candidates": [{"finishReason": fin, "content": {"parts": [{"text": text}]}}], "usageMetadata": {"totalTokenCount": 9}})
    return urlopen


def test_truncated_or_invalid_json_responses_are_not_cached(monkeypatch, tmp_path):
    ok = json.dumps({"answer": "Phạt 5 triệu.", "citations": [], "refused": False, "caveats": []}, ensure_ascii=False)
    calls = {"n": 0}
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(llm.urllib.request, "urlopen", _fake_urlopen([('{"answer": "Phạt', "MAX_TOKENS"), ("không phải JSON", "STOP"), (ok, "STOP")], calls))
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    c = llm.FreeTierLLM(provider="gemini", model="gemini-2.5-flash", delay_s=0.0, cache_dir=tmp_path / "cache")
    assert c.call("s", "u")["finish_reason"] == "MAX_TOKENS"
    assert c.call("s", "u")["parsed"]["json_ok"] is False
    r3 = c.call("s", "u")
    assert calls["n"] == 3 and r3["parsed"]["json_ok"] is True and r3["cached"] is False      # hai lần hỏng không bị cache
    assert c.call("s", "u")["cached"] is True and calls["n"] == 3                              # bản hoàn chỉnh mới được cache


def test_cache_key_depends_on_max_tokens_and_base_url():
    base = ("gemini", "gemini-2.5-flash", 0.0, 0, True, "S", "U")
    assert llm.prompt_hash(*base, max_tokens=512) != llm.prompt_hash(*base, max_tokens=1024)
    assert llm.prompt_hash(*base, max_tokens=512, base_url="a") != llm.prompt_hash(*base, max_tokens=512, base_url="b")


def test_gemini_pro_cannot_disable_thinking(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    _, _, pro = llm.build_request("gemini", "gemini-2.5-pro", "S", "U", thinking_budget=0)
    _, _, flash = llm.build_request("gemini", "gemini-2.5-flash", "S", "U", thinking_budget=0)
    assert pro["generationConfig"]["thinkingConfig"]["thinkingBudget"] >= 128 and flash["generationConfig"]["thinkingConfig"]["thinkingBudget"] == 0


# ---------- 9. compact chỉ khi văn bản THAY THẾ THẬT có trong ngữ cảnh ----------
def test_compact_requires_the_real_replacement_not_a_phrase_edit_source():
    cmap = {
        "168/2024/NĐ-CP|6|3|a": {"index_text": "Điều 6 khoản 3 điểm a: nội dung gốc."},
        "238/2026/NĐ-CP|19|None|None": {"index_text": "Thay cụm từ."},
        "238/2026/NĐ-CP|2|None|None": {"index_text": "Điều 6 mới."},
    }
    hit = {"id": "168/2024/NĐ-CP|6|3|a", "status": "superseded", "amended_by": ["238/2026/NĐ-CP|2|None|None", "238/2026/NĐ-CP|19|None|None"], "replaced_by": ["238/2026/NĐ-CP|2|None|None"]}
    only_phrase = [hit, {"id": "238/2026/NĐ-CP|19|None|None", "status": "amendment_in_force"}]
    _, usr = prompt.build_messages("Câu hỏi", only_phrase, cmap, as_of="2026-11-22")
    assert "nội dung gốc" in usr                                   # bản thay thế thật vắng mặt -> KHÔNG rút gọn
    with_real = [hit, {"id": "238/2026/NĐ-CP|2|None|None", "status": "amendment_in_force"}]
    _, usr2 = prompt.build_messages("Câu hỏi", with_real, cmap, as_of="2026-11-22")
    assert "nội dung gốc" not in usr2 and "Bản gốc đã bị thay/bãi bỏ bởi 238/2026/NĐ-CP|2|None|None" in usr2
    assert "strictly" not in prompt.build_messages("q", [], {}, as_of="2026-11-22")[1]


# ---------- 10. resume gọi lại các câu không hợp lệ ----------
def test_resume_retries_invalid_records(tmp_path):
    p = tmp_path / "r.jsonl"
    rows = [
        {"id": "a", "answer": "ok", "finish_reason": "STOP", "error": None},
        {"id": "b", "answer": "", "finish_reason": "ERROR", "error": "HTTP 500"},
        {"id": "c", "answer": "cắt", "finish_reason": "MAX_TOKENS", "error": None},
        {"id": "d", "answer": "", "finish_reason": "STOP", "error": None},
    ]
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    assert set(gen_run._load_resumed(p)) == {"a"}
    assert gen_run._invalid_counts({r["id"]: r for r in rows}) == {"error": 1, "truncated": 1, "empty": 1}


# ---------- 11. hồi quy trên dữ liệu thật (bỏ qua nếu thiếu data/processed) ----------
@pytest.mark.skipif(not os.path.exists("data/processed/168-2024-nd-cp.jsonl"), reason="cần data/processed")
def test_real_data_mutation_detection_structured_path_and_low_false_positives():
    from src.config import load_config
    from src.retrieval.corpus import load_corpus
    from src.retrieval.amendments import build_graph
    cfg = load_config(); C = load_corpus(cfg); G = build_graph(cfg, C); cm = {c["id"]: c for c in C}
    short = {D168: "NĐ 168/2024", L36: "Luật 36/2024", D238: "NĐ 238/2026", "118/2025/QH15": "Luật 118/2025"}
    legal = lambda c: (f"điểm {c['diem']} " if c["diem"] else "") + (f"khoản {c['khoan']} " if c["khoan"] else "") + f"Điều {c['dieu']} {short[c['doc']]}"
    sup = [c for c, s in G.flagged("2026-11-22").items() if s in ("superseded", "repealed")]
    hit = 0
    for cid in sup:
        c = cm[cid]
        ans = f"Mức phạt được quy định tại {legal(c)}. Xuất trình giấy tờ trước khi nộp phạt."
        cits = [{"doc": c["doc"].replace("Đ", "D"), "dieu": c["dieu"], "khoan": c["khoan"], "diem": c["diem"]}]
        hit += bool(errs(G, "2026-11-22", ans, cits)[0])
    assert hit / len(sup) >= 0.98
    fp = 0
    for cid in sup:
        c = cm[cid]; b = cm[G.status(cid, "2026-11-22")["amended_by"][0]]
        fp += bool(errs(G, "2026-11-22", f"{legal(c)} đã bị thay bởi {legal(b)}.")[0])
    assert fp / len(sup) <= 0.05         # các ca còn lại là vị trí thật sự bị hoãn mà câu không nêu mốc áp dụng


def test_cache_write_failure_does_not_break_a_successful_llm_call(monkeypatch, tmp_path):
    """Hệ thống tệp chỉ đọc / sai quyền (volume Docker): lời gọi LLM thành công vẫn phải trả kết quả."""
    ok = json.dumps({"answer": "Phạt 5 triệu.", "citations": [], "refused": False, "caveats": []}, ensure_ascii=False)
    calls = {"n": 0}
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(llm.urllib.request, "urlopen", _fake_urlopen([(ok, "STOP")], calls))
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    c = llm.FreeTierLLM(provider="gemini", model="gemini-2.5-flash", delay_s=0.0, cache_dir=tmp_path / "ro" / "cache")

    def deny(self, *a, **k):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(type(tmp_path), "mkdir", deny)
    r = c.call("s", "u")
    assert r["parsed"]["answer"] == "Phạt 5 triệu." and r["parsed"]["json_ok"] is True and calls["n"] == 1


def test_all_occurrences_and_exact_grounding(graph):
    ref = "Điểm b khoản 1 Điều 42 NĐ 168/2024"
    for declared in ([], [SUP]):
        assert errs(graph, "2026-11-22", f"{ref} là quy định cũ. {ref} đang áp dụng.", declared)[0]
    citations = g.parse_citations("điểm a, b khoản 1 Điều 42 NĐ 168/2024")
    assert [c["diem"] for c in citations] == ["a", "b"]
    q = [{"id": "x", "gold_refs": [SUP]}]
    assert g.citation_metrics(q, {"x": {"answer": "Khoản 1 Điều 42 NĐ 168/2024."}}, graph=graph)["f1"] == 0
    r = {"x": {"answer": "Điểm b khoản 1 Điều 42 NĐ 999/2024.", "retrieved_ids": [CORPUS[0]["id"]]}}
    assert g.grounding_metrics(q, r, graph)["ungrounded_citation_questions"] == 1
    assert g.normalize_doc("168/2024/QH15") == "168/2024/QH15"
    assert g._extract_amounts("Chiều dài 1.000 mét. Phạt 600000 đồng hoặc 5 đến 8 triệu đồng.") == {600000, 5000000, 8000000}


def test_partial_amendment_and_compact_body_grounding(graph):
    from dataclasses import replace
    rid = CORPUS[1]["id"]
    q = [{"id": "x"}]
    res = {"x": {"answer": "Điểm b khoản 1 Điều 42 NĐ 168/2024, phạt 5.000.000 đồng.", "retrieved_ids": [rid]}}
    assert g.grounding_metrics(q, res, graph)["ungrounded_citation_questions"] == 0
    graph.by_source[rid] = [replace(graph.by_source[rid][0], status="modified")]
    assert g.grounding_metrics(q, res, graph)["ungrounded_citation_questions"] == 1
    res["x"].update(retrieved_ids=[CORPUS[0]["id"], rid], context_body_ids=[rid])
    assert g.grounding_metrics(q, res, graph)["ungrounded_amount_questions"] == 1


def test_empty_retrieval_counts_and_missing_metadata_is_reported(graph):
    res = {"empty": {"retrieved_ids": [], "answer": "Điều 42 NĐ 168/2024, phạt 1 triệu đồng."},
           "unknown": {"answer": "Chưa rõ."}}
    report = g.grounding_metrics([{"id": k} for k in res], res, graph)
    assert report["n_checked"] == report["ungrounded_citation_questions"] == report["ungrounded_amount_questions"] == 1
    assert report["missing_retrieval_ids"] == ["unknown"]


@pytest.mark.parametrize(("text", "amounts"), [
    ("500.000 đến 1 triệu đồng", {500000, 1000000}),
    ("1.500.000 triệu đồng", {1500000000000}),
    ("1.500 triệu đồng", {1500000000}),
    ("1,5–2 triệu đồng", {1500000, 2000000}),
    ("1.000 đến 1.500 triệu đồng", {1000000000, 1500000000}),
])
def test_mixed_and_grouped_currency_units(text, amounts):
    assert g._extract_amounts(text) == amounts


def test_corrupt_cache_missing_finish_reason_and_blank_answer(tmp_path, monkeypatch):
    client = llm.FreeTierLLM(api_key="fixture", cache_dir=tmp_path, delay_s=0)
    calls = {"n": 0}
    monkeypatch.setattr(llm.urllib.request, "urlopen", _fake_urlopen([
        ('{"answer": ""}', None), ('{"answer": "đủ"}', None), ('{"answer": "khác"}', "STOP")], calls))
    assert client.call("s", "u")["cached"] is False
    assert list(tmp_path.iterdir()) == []
    client.call("s", "u")
    assert client.call("s", "u")["cached"] is True
    next(tmp_path.glob("*.json")).write_text("{", encoding="utf-8")
    assert client.call("s", "u")["parsed"]["answer"] == "khác"
    assert calls["n"] == 3


def test_provider_io_can_overlap_and_overload_is_bounded(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Event
    started, release = Barrier(3), Event()

    def wait_for_response(*args):
        started.wait(5)
        assert release.wait(5)
        return {"choices": [{"finish_reason": "stop", "message": {"content": '{"answer":"ok"}'}}]}

    client = llm.FreeTierLLM(provider="openai_compat", base_url="http://fixture", delay_s=0, max_concurrent=2)
    monkeypatch.setattr(llm, "_post_json", wait_for_response)
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [pool.submit(client.call, "s", str(n)) for n in range(2)]
        try:
            started.wait(5)
            with pytest.raises(RuntimeError, match="đồng thời"):
                client.call("s", "busy")
        finally:
            release.set()
        assert all(task.result()["parsed"]["answer"] == "ok" for task in tasks)
