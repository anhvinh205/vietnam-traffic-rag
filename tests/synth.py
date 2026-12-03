"""Dữ liệu tổng hợp + LLM giả dùng chung cho test dịch vụ / API / UI (không cần data/processed, không gọi mạng)."""
import csv
import datetime
import json
import tempfile
from pathlib import Path

from src.retrieval.amendments import AmendmentGraph, TemporalRetriever
from src.retrieval.retrievers import BM25Retriever
from src.service.core import LegalQAService

D168, D238, L36 = "168/2024/NĐ-CP", "238/2026/NĐ-CP", "36/2024/QH15"


def _c(doc, dieu, khoan, diem, text, title):
    return {"id": f"{doc}|{dieu}|{khoan}|{diem}", "doc": doc, "dieu": dieu, "khoan": khoan, "diem": diem, "text": text,
            "breadcrumb": f"{doc} > Điều {dieu}. {title}", "index_text": f"{doc} > Điều {dieu}. {title} {text}"}


CORPUS = [
    _c(D168, "6", "1", "a", "Phạt tiền từ 400.000 đồng đến 600.000 đồng đối với người điều khiển xe mô tô không đội mũ bảo hiểm.", "Xử phạt người điều khiển xe mô tô"),
    _c(D168, "6", "3", "m", "Phạt tiền từ 800.000 đồng đối với người điều khiển xe chở trẻ em không có thiết bị an toàn.", "Xử phạt người điều khiển xe mô tô"),
    _c(D168, "42", "1", "b", "Chủ tịch Ủy ban nhân dân cấp xã có quyền phạt tiền đến 5.000.000 đồng.", "Thẩm quyền xử phạt của Ủy ban nhân dân các cấp"),
    _c(D168, "20", "5", "l", "Phạt tiền 1.000.000 đồng đối với xe kinh doanh vận tải không có thiết bị ghi hình người lái.", "Xử phạt người điều khiển xe ô tô vận tải"),
    _c(D168, "53", "2", None, "Điểm m khoản 3 Điều 6 có hiệu lực thi hành từ ngày 01 tháng 01 năm 2026.", "Hiệu lực thi hành"),
    _c(D238, "13", None, None, "Điều 42 mới: Chủ tịch Ủy ban nhân dân cấp xã có quyền phạt tiền đến 37.500.000 đồng.", "Sửa đổi Điều 42 Nghị định 168/2024/NĐ-CP"),
    _c(D238, "7", None, None, "Sửa đổi điểm l khoản 5 Điều 20: phạt tiền 2.000.000 đồng, áp dụng thiết bị ghi hình.", "Sửa đổi Điều 20 Nghị định 168/2024/NĐ-CP"),
]
HEAD = "van_ban_sua,dieu_sua,van_ban_bi_sua,dieu,khoan,diem,hanh_dong,hieu_luc_tu,trang_pdf,ghi_chu,ap_dung_tu,ap_dung_tu_vi_tri".split(",")
ROWS = [
    [D238, "13", D168, "42", "", "", "sua_doi_bo_sung", "2026-08-15", "1", "", "", ""],
    [D238, "7", D168, "20", "5", "l", "sua_doi_bo_sung", "2026-08-15", "1", "", "2028-01-01 @ điểm l khoản 5 Điều 20", f"2028-01-01 @ {D168}|20|5|l"],
]
CFG = {"tokenizer": {"mode": "syllable"}, "bm25": {"k1": 1.5, "b": 0.75}, "query": {"expand": False}, "retrieval": {"top_k": 50},
       "generation": {"top_k": 6, "structured_output": True, "superseded_context": "compact"}}
DOC_META = {D168: {"so_hieu": D168, "ngay_hieu_luc": "2025-01-01"}, D238: {"so_hieu": D238, "ngay_hieu_luc": "2026-08-15"}}
TODAY = datetime.date(2026, 11, 26)


class FakeLLM:
    """LLM giả: trả JSON theo `reply` (dict hoặc hàm (system, user) -> dict); ghi lại prompt để test kiểm tra."""
    provider, model, api_key = "fake", "fake-model", None

    def __init__(self, reply=None, finish_reason="STOP", fail=None):
        self.reply, self.finish_reason, self.fail, self.calls = reply, finish_reason, fail, []

    def call(self, system_prompt, user_prompt):
        self.calls.append((system_prompt, user_prompt))
        if self.fail:
            raise self.fail
        r = self.reply(system_prompt, user_prompt) if callable(self.reply) else (self.reply or {"answer": "Trả lời mẫu.", "citations": [], "refused": False, "caveats": []})
        ok = isinstance(r, dict)
        return {"text": json.dumps(r, ensure_ascii=False) if ok else str(r),
                "parsed": {"answer": r.get("answer", ""), "citations": r.get("citations", []), "refused": r.get("refused"), "caveats": r.get("caveats", []), "json_ok": True}
                if ok else {"answer": str(r), "citations": None, "refused": None, "caveats": [], "json_ok": False},
                "finish_reason": self.finish_reason, "usage": {"totalTokenCount": 7}, "latency_ms": 12.0, "prompt_sha256": "x", "cached": False}


def make_graph(tmp=None):
    tmp = Path(tmp or tempfile.mkdtemp())
    am, oe = tmp / "am.csv", tmp / "oe.csv"
    with open(am, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(HEAD); w.writerows(ROWS)
    with open(oe, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f); w.writerow("doc,dieu,khoan,diem,hieu_luc_tu,nguon_chunk,ghi_chu".split(","))
        w.writerow([D168, "6", "3", "m", "2026-01-01", f"{D168}|53|2|None", "Điều 53 khoản 2"])
    return AmendmentGraph.from_csv(am, CORPUS, original_effective_path=oe)


def make_service(llm=None, tmp=None):
    graph = make_graph(tmp)
    retr = TemporalRetriever(BM25Retriever(CORPUS, CFG), graph, overfetch=10)
    return LegalQAService(CFG, CORPUS, graph, retr, llm, retriever_name="bm25", doc_meta=DOC_META, clock=lambda: TODAY, git_sha="test")
