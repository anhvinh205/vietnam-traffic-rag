import csv
import json
import pytest
from conftest import requires_data
from src.retrieval.corpus import chunk_id
from src.retrieval.amendments import AmendmentGraph, TemporalRetriever, to_date

def _c(doc, dieu, khoan=None, diem=None, text=""):
    return {"id": chunk_id(doc, dieu, khoan, diem), "doc": doc, "dieu": dieu, "khoan": khoan, "diem": diem, "text": text, "index_text": text}

ND, LUAT, SUA_ND, SUA_L = "A/ND", "B/LUAT", "C/ND-SUA", "D/L-SUA"
CORPUS = [
    _c(ND, "6", "3", "a", "phat 100"), _c(ND, "6", "3", "b", "phat 200"), _c(ND, "6", "4", None, "khoan 4"), _c(ND, "7", "1", "a", "dieu 7"), _c(ND, "7", "2", "a", "dieu 7 khoan 2"),
    _c(ND, "9", "1", "a", "phat tien xe"), _c(ND, "9", "2", None, "khoan 2"),
    _c(LUAT, "10", "3", None, "tre em"), _c(LUAT, "88", "2", None, "hieu luc"),
    _c(SUA_ND, "2", None, None, "sua 6.3.a"), _c(SUA_ND, "3", None, None, "thay cum tu"), _c(SUA_ND, "5", None, None, "bai bo 9.2"), _c(SUA_ND, "9", None, None, "hieu luc ND sua"),
    _c(SUA_L, "7", "3", None, "sua L10.3"), _c(SUA_L, "7", "20", "a", "sua L88.2"), _c(SUA_L, "11", "1", None, "hieu luc luat sua"),
]
ROWS = [
    # van_ban_sua, dieu_sua, van_ban_bi_sua, dieu, khoan, diem, hanh_dong, hieu_luc_tu, trang_pdf, ghi_chu
    [SUA_ND, "2", ND, "6", "3", "a; c(mới)", "sua_doi_bo_sung", "2026-08-15", "1", ""],
    [SUA_ND, "3", ND, "7", "", "", "thay_the_cum_tu", "2026-08-15", "1", ""],                # cấp Điều -> maybe_modified
    [SUA_ND, "5", ND, "9", "2", "", "bai_bo", "2026-08-15", "1", ""],
    [SUA_L, "7.3", LUAT, "10", "3", "", "sua_doi_bo_sung", "2026-07-01", "1", ""],
    [SUA_L, "7.20.a", LUAT, "88", "2", "", "sua_doi_bo_sung", "2026-01-01", "1", ""],         # hiệu lực sớm hơn cả văn bản sửa đổi
]

@pytest.fixture
def graph(tmp_path):
    p = tmp_path / "am.csv"
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow("van_ban_sua,dieu_sua,van_ban_bi_sua,dieu,khoan,diem,hanh_dong,hieu_luc_tu,trang_pdf,ghi_chu".split(",")); w.writerows(ROWS)
    return AmendmentGraph.from_csv(p, CORPUS)

class Fake:
    name = "fake"
    def __init__(self, ids): self.ids = ids
    def search(self, q, k=10, as_of=None):
        return [{"id": i, "doc": i.split("|")[0], "dieu": i.split("|")[1], "khoan": None, "diem": None, "score": 1.0 - n / 100} for n, i in enumerate(self.ids[:k])]

def test_status_before_and_after_effective_date(graph):
    a = chunk_id(ND, "6", "3", "a")
    assert graph.status(a, "2026-08-14")["status"] == "in_force"
    s = graph.status(a, "2026-08-15")                     # có hiệu lực ngay trong ngày
    assert s["status"] == "superseded" and s["amended_by"] == [chunk_id(SUA_ND, "2", None, None)]
    assert graph.status(chunk_id(ND, "6", "3", "b"), "2026-12-01")["status"] == "in_force"   # điểm b không bị sửa

def test_new_point_has_no_original_and_is_not_unresolved(graph):
    assert graph.unresolved == []
    assert any(e.status == "added" and "điểm c" in e.new_targets[0] for e in graph.edges)

def test_article_level_phrase_edit_is_only_maybe_modified(graph):
    s = graph.status(chunk_id(ND, "7", "1", "a"), "2026-09-01")
    assert s["status"] == "maybe_modified" and s["pull_by"] == []

def test_repealed(graph):
    assert graph.status(chunk_id(ND, "9", "2", None), "2026-09-01")["status"] == "repealed"

def test_per_row_dates_not_document_date(graph):
    assert graph.status(chunk_id(LUAT, "88", "2", None), "2026-03-01")["status"] == "superseded"
    assert graph.status(chunk_id(LUAT, "10", "3", None), "2026-03-01")["status"] == "in_force"
    assert graph.status(chunk_id(LUAT, "10", "3", None), "2026-07-01")["status"] == "superseded"

def test_meta_chunks_are_never_gated(graph):
    assert chunk_id(SUA_L, "11", "1", None) in graph.meta_ids and graph.amendment_in_force(chunk_id(SUA_L, "11", "1", None), "2020-01-01")
    assert not graph.amendment_in_force(chunk_id(SUA_ND, "2", None, None), "2026-08-14")

def test_retriever_drops_future_amendment_and_flags_original(graph):
    a, sua = chunk_id(ND, "6", "3", "a"), chunk_id(SUA_ND, "2", None, None)
    r = TemporalRetriever(Fake([sua, a]), graph)
    before = [h["id"] for h in r.search("q", 5, as_of="2026-08-01")]
    assert before == [a]
    assert r.last_trace["dropped_not_yet_effective"] == [sua]
    out = r.search("q", 5, as_of="2026-09-01")
    assert [h["id"] for h in out] == [sua, a] and out[1]["status"] == "superseded" and out[0]["status"] == "amendment_in_force"

def test_pull_inserts_missing_amendment_before_original(graph):
    a, sua = chunk_id(ND, "6", "3", "a"), chunk_id(SUA_ND, "2", None, None)
    out = TemporalRetriever(Fake([a]), graph).search("q", 5, as_of="2026-09-01")
    assert [h["id"] for h in out] == [sua, a] and out[0].get("pulled") is True
    assert [h["id"] for h in TemporalRetriever(Fake([a]), graph, pull=False).search("q", 5, as_of="2026-09-01")] == [a]

def test_drop_mode_removes_superseded_but_keeps_replacement(graph):
    a, b, sua = chunk_id(ND, "6", "3", "a"), chunk_id(ND, "6", "3", "b"), chunk_id(SUA_ND, "2", None, None)
    out = TemporalRetriever(Fake([a, b]), graph, superseded="drop").search("q", 5, as_of="2026-09-01")
    assert [h["id"] for h in out] == [sua, b]

def test_no_as_of_is_baseline_behaviour(graph):
    ids = [chunk_id(SUA_ND, "2", None, None), chunk_id(ND, "6", "3", "a")]
    assert [h["id"] for h in TemporalRetriever(Fake(ids), graph).search("q", 5)] == ids

def test_overfetch_keeps_k_results_after_dropping_future(graph):
    future = [chunk_id(SUA_ND, "2", None, None), chunk_id(SUA_ND, "3", None, None), chunk_id(SUA_ND, "5", None, None)]
    keep = [chunk_id(ND, "6", "3", "b"), chunk_id(ND, "6", "4", None)]
    out = TemporalRetriever(Fake(future + keep), graph, overfetch=5).search("q", 2, as_of="2026-08-01")
    assert [h["id"] for h in out] == keep

def test_multi_date_cell_uses_document_effective_date_as_amendment_date(tmp_path):
    p = tmp_path / "am.csv"; m = tmp_path / "m.json"
    p.write_text("van_ban_sua,dieu_sua,van_ban_bi_sua,dieu,khoan,diem,hanh_dong,hieu_luc_tu,trang_pdf,ghi_chu\n"
                 f"{SUA_ND},9,{ND},9,3; 4,,bo_sung,2028-01-01 / 2029-01-01,1,\n", encoding="utf-8")
    m.write_text(json.dumps({"x": {"so_hieu": SUA_ND, "ngay_hieu_luc": "2026-08-15"}}), encoding="utf-8")
    g = AmendmentGraph.from_csv(p, CORPUS, m)
    e = g.edges[0]
    assert e.effective_from == to_date("2026-08-15") and tuple(a[0] for a in e.applies_from) == ("2028-01-01", "2029-01-01")
    assert g.amendment_in_force(chunk_id(SUA_ND, "9", None, None), "2026-09-01")


# ---------- hiệu lực của chính chunk gốc ----------
@pytest.fixture
def graph_oe(tmp_path):
    p = tmp_path / "am.csv"
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow("van_ban_sua,dieu_sua,van_ban_bi_sua,dieu,khoan,diem,hanh_dong,hieu_luc_tu,trang_pdf,ghi_chu".split(",")); w.writerows(ROWS)
    oe = tmp_path / "oe.csv"
    with open(oe, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f); w.writerow("doc,dieu,khoan,diem,hieu_luc_tu,nguon_chunk,ghi_chu".split(","))
        w.writerow([ND, "6", "3", "b", "2027-01-01", chunk_id(ND, "9", "2", None), "điểm b áp dụng muộn, giải thích ở Điều 9 khoản 2"])
        w.writerow([ND, "6", "4", "", "", "", "không có ngày: bỏ qua"])
    m = tmp_path / "m.json"
    m.write_text(json.dumps({"x": {"so_hieu": ND, "ngay_hieu_luc": "2025-01-01"}}), encoding="utf-8")
    return AmendmentGraph.from_csv(p, CORPUS, m, oe)

def test_original_not_yet_effective_and_explained(graph_oe):
    b = chunk_id(ND, "6", "3", "b")
    s = graph_oe.status(b, "2026-06-01")
    assert s["status"] == "not_yet_effective" and s["effective_from"] == "2027-01-01" and s["explained_by"] == [chunk_id(ND, "9", "2", None)]
    assert graph_oe.status(b, "2027-01-01")["status"] == "in_force"

def test_whole_document_not_in_force_before_its_effective_date(graph_oe):
    assert graph_oe.status(chunk_id(ND, "7", "1", "a"), "2024-12-31")["status"] == "not_yet_effective"
    assert graph_oe.status(chunk_id(ND, "6", "4", None), "2025-01-01")["status"] == "in_force"      # dòng không có ngày bị bỏ qua

def test_retriever_flags_not_yet_effective_and_pulls_explanation(graph_oe):
    b, expl = chunk_id(ND, "6", "3", "b"), chunk_id(ND, "9", "2", None)
    out = TemporalRetriever(Fake([b]), graph_oe).search("q", 5, as_of="2026-06-01")
    assert [h["id"] for h in out] == [b, expl] and out[0]["status"] == "not_yet_effective" and out[1].get("pulled")
    assert [h["id"] for h in TemporalRetriever(Fake([b]), graph_oe, not_yet_effective="drop", pull=False).search("q", 5, as_of="2026-06-01")] == []


def test_ap_dung_tu_column_is_structured_and_exposed_in_hits(tmp_path):
    p = tmp_path / "am.csv"
    p.write_text("van_ban_sua,dieu_sua,van_ban_bi_sua,dieu,khoan,diem,hanh_dong,hieu_luc_tu,trang_pdf,ghi_chu,ap_dung_tu\n"
                 f"{SUA_ND},9,{ND},6,3,a,sua_doi_bo_sung,2026-08-15,1,mốc 2028-01-01 trong ghi chú,2028-01-01 @ điểm l khoản 5 Điều 20 | 2029-01-01 @ điểm n\n", encoding="utf-8")
    g = AmendmentGraph.from_csv(p, CORPUS)
    e = g.edges[0]
    assert e.applies_from == (("2028-01-01", "điểm l khoản 5 Điều 20"), ("2029-01-01", "điểm n")) and e.deferred_in_note == ()
    src = chunk_id(SUA_ND, "9", None, None)
    out = TemporalRetriever(Fake([src]), g).search("q", 3, as_of="2026-09-01")
    assert out[0]["applies_from"][0] == {"from": "2028-01-01", "ap_dung": "điểm l khoản 5 Điều 20"}

def test_phrase_edit_on_single_chunk_article_is_precise(tmp_path):
    c = CORPUS + [_c(ND, "55", None, None, "trực thuộc trung ương")]
    p = tmp_path / "am.csv"
    p.write_text("van_ban_sua,dieu_sua,van_ban_bi_sua,dieu,khoan,diem,hanh_dong,hieu_luc_tu,trang_pdf,ghi_chu\n"
                 f"{SUA_ND},9,{ND},55,,,bo_cum_tu,2026-08-15,1,\n", encoding="utf-8")
    g = AmendmentGraph.from_csv(p, c)
    assert g.status(chunk_id(ND, "55", None, None), "2026-09-01")["status"] == "modified"


@requires_data
def test_real_amendment_source_mapping_and_explanations():
    from src.service.core import LegalQAService
    service = LegalQAService.from_config(env={"LLM_ENABLED": "false"})
    graph = service.graph
    assert len({e.id for e in graph.edges}) == len(graph.edges)
    assert service.provision("36/2024/QH15|60|7|None", "2026-11-30")["replaced_by"] == ["118/2025/QH15|7|12|b"]
    from src.ui.helpers import diff_sources
    question = "Thiết bị ghi nhận hình ảnh người lái xe điểm l khoản 5 Điều 20"
    before = service.retrieve(question, "2027-12-31", 20)["sources"]
    after = service.retrieve(question, "2028-01-01", 20)["sources"]
    assert any(change.get("pending_before") == ["2028-01-01"] for change in diff_sources(before, after)["changed"])
    assert service.provision("238/2026/NĐ-CP|20|None|None", "2020-01-01")["status"] == "not_yet_effective"
    q = "Trẻ em dưới 10 tuổi và chiều cao dưới 1,35 mét trên xe ô tô"
    for day in ("2025-12-01", "2026-03-01"):
        sources = service.retrieve(q, day, top_k=30)["sources"]
        for source in sources:
            assert source["status"] == service.provision(source["id"], day)["status"]
        if day < "2026":
            assert all(source["id"] != "118/2025/QH15|7|20|a" for source in sources)
