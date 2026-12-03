"""Hàm thuần (không phụ thuộc streamlit) cho giao diện: nhãn trạng thái, so sánh hai thời điểm, bảng lịch sử sửa đổi."""
import datetime

VN_TZ = datetime.timezone(datetime.timedelta(hours=7))
BADGE = {
    "in_force": ("🟢", "Đang hiệu lực"),
    "superseded": ("🔴", "Đã bị thay thế"),
    "repealed": ("⚫", "Đã bị bãi bỏ"),
    "modified": ("🟡", "Đã sửa đổi một phần"),
    "maybe_modified": ("🟡", "Có thể đã sửa đổi"),
    "not_yet_effective": ("⏳", "Chưa có hiệu lực"),
    "amendment_in_force": ("🔵", "Văn bản sửa đổi (đã hiệu lực)"),
    "amendment_not_yet_effective": ("⏳", "Văn bản sửa đổi (chưa hiệu lực)"),
}


def today_vn():
    return datetime.datetime.now(VN_TZ).date()


def badge(status):
    icon, label = BADGE.get(status, ("⚪", status))
    return f"{icon} {label}"


def source_title(s):
    return f"[{s['rank']}] {s['citation']} · {badge(s['status'])}"


def diff_sources(a, b):
    """So hai danh sách nguồn (kết quả `retrieve` tại hai thời điểm): chỉ ở A, chỉ ở B, đổi trạng thái."""
    ma, mb = {s["id"]: s for s in a}, {s["id"]: s for s in b}
    changed = [{"id": i, "citation": mb[i]["citation"], "from": ma[i]["status"], "to": mb[i]["status"]} for i in ma if i in mb and ma[i]["status"] != mb[i]["status"]]
    for i in ma:
        if i not in mb:
            continue
        before, after = ma[i].get("pending_application", []), mb[i].get("pending_application", [])
        if before != after:
            changed.append({"id": i, "citation": mb[i]["citation"], "pending_before": before, "pending_after": after})
    return {"only_a": [ma[i] for i in ma if i not in mb], "only_b": [mb[i] for i in mb if i not in ma], "changed": changed}


def edge_rows(edges):
    """Bảng cạnh sửa đổi cho st.dataframe."""
    rows = []
    for e in edges:
        rows.append({
            "Hiệu lực từ": e["effective_from"], "Đã hiệu lực tại ngày chọn": "có" if e["in_force_at_as_of"] else "chưa",
            "Văn bản sửa đổi": f"{e['amending_doc']} · {e['amending_ref']}", "Hành động": e["action"], "Kết quả": e["status"],
            "Điều khoản liên quan": "; ".join(c["citation"] for c in e["chunks"]) or "; ".join(e.get("new_targets", [])),
            "Áp dụng muộn": "; ".join(f"{a['from']} ({a['ap_dung']})" if a.get("ap_dung") else a["from"] for a in e["applies_from"]),
        })
    return rows


def backend_label(backend, info):
    llm = info.get("llm", {})
    return (f"{backend.kind} · retriever {info.get('retriever')} · "
            + (f"LLM {llm.get('model')}" if llm.get("configured") else "không có LLM (chỉ tra cứu)"))
