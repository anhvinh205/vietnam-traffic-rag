"""Test lớp dịch vụ (src/service/core.py) bằng dữ liệu tổng hợp + LLM giả."""
import pytest
from synth import D168, D238, FakeLLM, make_service

from src.service import core
from src.service.core import ServiceError

Q = "Chủ tịch Ủy ban nhân dân cấp xã phạt tiền tối đa bao nhiêu?"


def ids(res):
    return [s["id"] for s in res["sources"]]


def test_as_of_resolution_priority_request_question_today():
    s = make_service()
    assert s._resolve_as_of("hỏi", "2026-03-01") == ("2026-03-01", "request")
    assert s._resolve_as_of("Ngày 01/03/2026 phạt bao nhiêu?", None) == ("2026-03-01", "question")
    assert s._resolve_as_of("phạt bao nhiêu?", None) == ("2026-11-26", "default_today")
    assert s._resolve_as_of("Ngày 2025-07-04 ...", "2026-01-02")[0] == "2026-01-02"          # tham số rõ ràng thắng ngày trong câu hỏi


@pytest.mark.parametrize("bad", ["2026-13-01", "26/03/2026", "abc", "1999-01-01", "2101-01-01"])
def test_invalid_as_of_is_rejected(bad):
    with pytest.raises(ServiceError) as e:
        make_service()._resolve_as_of("q", bad)
    assert e.value.code == "invalid_as_of" and e.value.status == 422


def test_question_validation():
    s = make_service()
    for bad, code in (("", "empty_question"), ("   \n\t ", "empty_question"), ("x" * 1001, "question_too_long")):
        with pytest.raises(ServiceError) as e:
            s.retrieve(bad)
        assert e.value.code == code
    assert s._check_question("a\x00b\x07c  ") == "a b c"                                      # ký tự điều khiển bị thay bằng khoảng trắng


def test_retrieve_is_point_in_time():
    s = make_service()
    before = s.retrieve(Q, as_of="2026-03-01", top_k=5)
    after = s.retrieve(Q, as_of="2026-11-22", top_k=5)
    assert f"{D238}|13|None|None" not in ids(before)                                           # bản sửa đổi chưa hiệu lực không được trả về
    st = {x["id"]: x for x in before["sources"]}
    assert st[f"{D168}|42|1|b"]["status"] == "in_force"
    a = {x["id"]: x for x in after["sources"]}
    assert a[f"{D168}|42|1|b"]["status"] == "superseded" and a[f"{D168}|42|1|b"]["status_vi"] == "Đã bị thay thế"
    assert f"{D238}|13|None|None" in a and a[f"{D238}|13|None|None"]["status"] == "amendment_in_force"
    assert ids(after).index(f"{D238}|13|None|None") < ids(after).index(f"{D168}|42|1|b")       # bản sửa đổi đứng trước bản gốc bị thay
    assert s.retrieve(Q, as_of="2026-03-01", include_text=False)["sources"][0].get("text") is None


def test_not_yet_effective_original_is_flagged_with_explanation():
    r = make_service().retrieve("trẻ em không có thiết bị an toàn", as_of="2025-06-01", top_k=5)
    m = {x["id"]: x for x in r["sources"]}[f"{D168}|6|3|m"]
    assert m["status"] == "not_yet_effective" and m["effective_from"] == "2026-01-01"
    assert f"{D168}|53|2|None" in ids(r)                                                      # chunk giải thích mốc hiệu lực được kéo kèm


def test_date_warnings():
    s = make_service()
    assert any("trước khi" in w for w in s.retrieve(Q, as_of="2024-06-01")["warnings"])
    assert any("tương lai" in w for w in s.retrieve(Q, as_of="2027-06-01")["warnings"])
    assert s.retrieve(Q, as_of="2026-03-01")["warnings"] == []


def test_ask_without_llm_degrades_gracefully_and_use_llm_false_is_not_degraded():
    s = make_service(llm=None)
    r = s.ask(Q, as_of="2026-11-22")
    assert r["degraded"] and "chưa được cấu hình" in r["llm_error"] and r["answer"] is None and r["sources"]
    r2 = s.ask(Q, as_of="2026-11-22", use_llm=False)
    assert not r2["degraded"] and r2["llm_error"] is None and r2["sources"]


def test_ask_passes_status_to_prompt_and_checks_citations():
    llm = FakeLLM({"answer": "Theo Điều 13 NĐ 238/2026, tối đa 37.500.000 đồng.", "refused": False, "caveats": ["Cần kiểm tra thẩm quyền."],
                   "citations": [{"doc": "238/2026/ND-CP", "dieu": "Điều 13"}, {"doc": D168, "dieu": "99"}]})
    r = make_service(llm).ask(Q, as_of="2026-11-22")
    assert r["answer"].startswith("Theo Điều 13") and r["caveats"] == ["Cần kiểm tra thẩm quyền."] and r["model"] == "fake-model" and not r["degraded"]
    c = {x["dieu"]: x for x in r["citations"]}
    assert c["13"]["in_sources"] and c["13"]["doc"] == D238 and c["13"]["status"] == "amendment_in_force"          # số hiệu không dấu được chuẩn hoá
    assert not c["99"]["in_sources"] and any("không nằm trong các nguồn" in w for w in r["warnings"])
    system, user = llm.calls[0]
    assert "Ngày tham chiếu (as_of): 2026-11-22" in user                                                              # prompt mang theo ngày tham chiếu
    assert "trạng_thái=superseded" in user and "trạng_thái=amendment_in_force" in user and "Bản gốc đã bị thay/bãi bỏ bởi" in user   # và trạng thái pháp lý
    assert r["latency_ms"]["total"] >= r["latency_ms"]["retrieval"]


def test_guardrail_flags_superseded_citation_as_current_but_not_hedged_answer():
    bad = FakeLLM({"answer": "Mức phạt tối đa là 5.000.000 đồng theo điểm b khoản 1 Điều 42 NĐ 168/2024.", "refused": False, "caveats": [],
                   "citations": [{"doc": D168, "dieu": "42", "khoan": "1", "diem": "b"}]})
    g = make_service(bad).ask(Q, as_of="2026-11-22")["guardrail"]
    assert [x["error"] for x in g] == ["superseded_cited_as_current"] and "đã bị thay thế" in g[0]["message"] and g[0]["label"].startswith("điểm b khoản 1 Điều 42")
    ok = FakeLLM({"answer": "Điểm b khoản 1 Điều 42 NĐ 168/2024 đã bị thay bởi Điều 13 NĐ 238/2026: tối đa 37.500.000 đồng.", "refused": False, "caveats": [],
                  "citations": [{"doc": D168, "dieu": "42", "khoan": "1", "diem": "b"}, {"doc": D238, "dieu": "13"}]})
    assert make_service(ok).ask(Q, as_of="2026-11-22")["guardrail"] == []
    assert make_service(bad).ask(Q, as_of="2026-03-01")["guardrail"] == []              # cùng câu, nhưng tại 2026-03-01 điều khoản gốc vẫn hiệu lực


def test_llm_failure_degrades_and_never_leaks_the_api_key():
    llm = FakeLLM(fail=RuntimeError("HTTP 429 quota exceeded for key SECRETKEY12345"))
    llm.api_key = "SECRETKEY12345"
    r = make_service(llm).ask(Q, as_of="2026-11-22")
    assert r["degraded"] and "SECRETKEY12345" not in r["llm_error"] and "***" in r["llm_error"] and r["sources"] and r["answer"] is None


def test_blank_reply_and_guardrail_failure_are_visible(monkeypatch):
    result = make_service(FakeLLM({"answer": "  "})).ask(Q)
    assert result["degraded"] and result["llm_error"] and result["answer"] is None and result["sources"]

    def fail(*args):
        raise ValueError("fixture")

    monkeypatch.setattr(core, "temporal_errors", fail)
    result = make_service(FakeLLM()).ask(Q)
    assert result["answer"] and any("Không thể kiểm tra" in w for w in result["warnings"])


def test_truncated_and_non_json_responses_add_warnings():
    s = make_service(FakeLLM({"answer": "cụt", "citations": [], "refused": False, "caveats": []}, finish_reason="MAX_TOKENS"))
    assert any("cắt cụt" in w for w in s.ask(Q, as_of="2026-11-22")["warnings"])
    s2 = make_service(FakeLLM(lambda a, b: "không phải JSON"))
    assert any("không trả JSON" in w for w in s2.ask(Q, as_of="2026-11-22")["warnings"])


def test_provision_history_and_deferred_application():
    s = make_service()
    p = s.provision(f"{D168}|42|1|b", as_of="2026-11-22")
    assert p["status"] == "superseded" and p["amended_by_edges"][0]["effective_from"] == "2026-08-15" and p["amended_by_edges"][0]["in_force_at_as_of"]
    assert s.provision(f"{D168}|42|1|b", as_of="2026-03-01")["status"] == "in_force"
    assert not s.provision(f"{D168}|42|1|b", as_of="2026-03-01")["amended_by_edges"][0]["in_force_at_as_of"]
    assert s.provision(f"{D168}|20|5|l", as_of="2026-11-22")["deferred_application"][0]["from"] == "2028-01-01"
    am = s.provision(f"{D238}|13|None|None", as_of="2026-03-01")
    assert am["status"] == "amendment_not_yet_effective" and am["amends_edges"][0]["chunks"][0]["id"] == f"{D168}|42|1|b"
    assert s.provision(f"{D168}|6|3|m", as_of="2025-06-01")["own_effective_from"] == "2026-01-01"
    with pytest.raises(ServiceError) as e:
        s.provision("không|có|chunk|này")
    assert e.value.status == 404


def test_info_reports_data_and_llm_state():
    i = make_service(FakeLLM()).info()
    assert i["corpus"]["n_chunks"] == 7 and len(i["corpus"]["sha256"]) == 64 and i["llm"] == {"configured": True, "provider": "fake", "model": "fake-model"}
    assert i["amendment_graph"]["n_edges"] >= 2 and i["amendment_graph"]["n_deferred_positions"] == 1 and "không phải tư vấn pháp lý" in i["disclaimer"]
    assert {d["doc"]: d.get("ngay_hieu_luc") for d in i["corpus"]["documents"]}[D238] == "2026-08-15"


def test_build_llm_respects_environment(monkeypatch):
    cfg = {"generation": {"provider": "gemini", "model": "m", "delay_s": 1.0}}
    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    w = []
    assert core.LegalQAService._build_llm(cfg, {}, w) is None and "GEMINI_API_KEY" in w[0]
    assert core.LegalQAService._build_llm(cfg, {"LLM_ENABLED": "false"}, []) is None
    monkeypatch.setenv("GEMINI_API_KEY", "k" * 12)
    llm = core.LegalQAService._build_llm(cfg, {"LLM_DELAY_S": "0", "GENERATION_MODEL": "gemini-x"}, [])
    assert llm.model == "gemini-x" and llm.delay_s == 0.0
    w2 = []
    assert core.LegalQAService._build_llm({"generation": {"provider": "openai_compat"}}, {}, w2) is None and "GENERATION_BASE_URL" in w2[0]


def test_dates_and_unicode_queries():
    svc = make_service(None)
    for day in ("2026-99-99", "1900-01-01"):
        with pytest.raises(core.ServiceError, match="Ngày|as_of"):
            svc.retrieve("Ngày " + day)
    with pytest.raises(core.ServiceError):
        svc.retrieve("Xe máy", as_of="2026-01-01x")
