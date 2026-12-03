"""Giao diện Streamlit: hỏi đáp pháp luật giao thông THEO THỜI ĐIỂM.

Chạy:  streamlit run app/streamlit_app.py
  - Có biến môi trường API_URL (vd http://localhost:8000): gọi FastAPI qua HTTP (kiến trúc 2 container trong docker-compose).
  - Không có API_URL: chạy dịch vụ ngay trong tiến trình (một container / Streamlit Community Cloud); cần data/processed.
"""
import datetime
import hashlib
import json

import streamlit as st

from src.ui import client, helpers

st.set_page_config(page_title="Hỏi đáp pháp luật giao thông theo thời điểm", page_icon="⚖️", layout="wide")


def authenticated_subject():
    user = getattr(st, "user", None)
    if user is not None and getattr(user, "is_logged_in", False):
        if user.get("sub") and user.get("iss"):
            claims = json.dumps([user["iss"], user["sub"]], ensure_ascii=False)
            return hashlib.sha256(claims.encode()).hexdigest()
    return None


@st.cache_resource(show_spinner="Đang nạp dữ liệu và chỉ mục...")
def get_backend():
    backend = client.make_backend()
    backend.client_id = authenticated_subject
    return backend


@st.cache_data(ttl=60, show_spinner=False)
def load_info(_backend, backend_id):
    """`backend_id` là khoá cache (backend không băm được): API khác hoặc backend khác không dùng chung thông tin."""
    return _backend.info()


def use_example(question, as_of):
    """Callback on_click: chạy TRƯỚC khi các widget được dựng lại nên được phép gán session_state của chúng."""
    st.session_state["question"] = question
    st.session_state["as_of_mode"] = "Chọn ngày" if as_of else "Hôm nay"
    if as_of:
        st.session_state["as_of_date"] = datetime.date.fromisoformat(as_of)


def show_sources(sources, key):
    if not sources:
        st.caption("Không có nguồn nào.")
    for s in sources:
        with st.expander(helpers.source_title(s)):
            st.caption(s.get("breadcrumb") or "")
            if s["status"] in ("superseded", "repealed"):
                st.error("Điều khoản gốc này không còn là quy định hiện hành tại ngày tham chiếu; xem văn bản sửa đổi: " + (", ".join(s["replaced_by"] or s["amended_by"]) or "—"))
            if s["status"] == "not_yet_effective":
                st.warning(f"Chưa có hiệu lực tại ngày tham chiếu (hiệu lực từ {s.get('effective_from')}).")
            for a in s.get("applies_from") or []:
                st.info(f"Áp dụng muộn hơn ngày hiệu lực: từ {a['from']}" + (f" — {a['ap_dung']}" if a.get("ap_dung") else ""))
            if s.get("text"):
                st.write(s["text"])
            st.code(s["id"], language=None)


def show_answer(res):
    c1, c2, c3 = st.columns(3)
    c1.metric("Ngày tham chiếu", res["as_of"], help={"request": "bạn chọn", "question": "lấy từ câu hỏi", "default_today": "mặc định: hôm nay"}.get(res["as_of_source"]))
    c2.metric("Retriever", res["retriever"])
    c3.metric("Thời gian", f"{res['latency_ms']['total']:.0f} ms")
    for w in res.get("warnings", []):
        st.warning(w)
    if res.get("degraded"):
        st.info(f"Không tạo được câu trả lời: {res.get('llm_error')}. Dưới đây là các điều khoản tìm được.")
    elif res.get("answer") is not None:
        st.subheader("Câu trả lời")
        if res.get("refused"):
            st.warning("Hệ thống từ chối trả lời vì ngữ cảnh không đủ căn cứ.")
        st.write(res["answer"])
        for g in res.get("guardrail", []):
            st.error(f"⚠ Hậu kiểm: {g['message']} ({g['label']})")
        if res.get("caveats"):
            st.markdown("**Lưu ý**\n" + "\n".join(f"- {c}" for c in res["caveats"]))
        if res.get("citations"):
            st.markdown("**Trích dẫn**")
            for c in res["citations"]:
                st.markdown(f"- {'✅' if c['in_sources'] else '❓'} {c['label']}" + (f" · {helpers.badge(c['status'])}" if c.get("status") else ""))
    st.subheader("Nguồn")
    show_sources(res["sources"], "ask")


def init_state():
    """Giá trị mặc định đặt qua session_state (không truyền `value=`): widget vừa có `value=` vừa bị gán qua session_state sẽ sinh cảnh báo."""
    today = helpers.today_vn()
    for k, v in {"as_of_date": today, "cmp_a": datetime.date(2026, 3, 1), "cmp_b": today, "prov_date": today,
                 "cmp_q": "Chủ tịch Ủy ban nhân dân cấp xã có quyền phạt tiền đến bao nhiêu?"}.items():
        st.session_state.setdefault(k, v)


def main():
    init_state()
    st.title("⚖️ Hỏi đáp pháp luật giao thông theo thời điểm")
    try:
        backend = get_backend()
        info = load_info(backend, f"{backend.kind}:{getattr(backend, 'base_url', id(backend))}")
    except Exception as e:      # dữ liệu thiếu, API chưa lên...
        st.error(f"Không khởi động được backend: {e}")
        st.stop()
    st.warning(info["disclaimer"], icon="⚠️")

    with st.sidebar:
        st.header("Thiết lập")
        st.caption(helpers.backend_label(backend, info))
        for w in info.get("startup_warnings", []):
            st.caption("⚠ " + w)
        mode = st.radio("Ngày tham chiếu", ["Hôm nay", "Chọn ngày", "Lấy từ câu hỏi"], key="as_of_mode",
                        help="Hệ thống chỉ dùng quy định đã có hiệu lực vào ngày này.")
        picked = st.date_input("Ngày", min_value=datetime.date(2025, 1, 1), max_value=datetime.date(2030, 12, 31),
                               key="as_of_date", disabled=mode != "Chọn ngày")
        as_of = {"Hôm nay": helpers.today_vn().isoformat(), "Chọn ngày": picked.isoformat(), "Lấy từ câu hỏi": None}[mode]
        top_k = st.slider("Số nguồn", 4, 20, 10, key="top_k")
        llm_ok = info["llm"]["configured"]
        retrieve_only = st.checkbox("Chỉ tra cứu (không gọi LLM)", value=not llm_ok, disabled=not llm_ok, key="retrieve_only")
        st.divider()
        c = info["corpus"]
        st.caption(f"{c['n_chunks']} chunk · sha256 {c['sha256'][:10]}…")
        for d in c["documents"]:
            st.caption(f"• {d['doc']} — hiệu lực {d.get('ngay_hieu_luc', '?')}")
        st.caption(f"Đồ thị sửa đổi: {info['amendment_graph']['n_edges']} cạnh")

    tab_ask, tab_cmp, tab_prov = st.tabs(["Hỏi đáp", "So sánh theo thời điểm", "Điều khoản & lịch sử"])

    with tab_ask:
        st.caption("Ví dụ:")
        cols = st.columns(len(info.get("examples", [])) or 1)
        for i, ex in enumerate(info.get("examples", [])):
            label = ex["question"][:46] + ("…" if len(ex["question"]) > 46 else "") + (f" ({ex['as_of']})" if ex.get("as_of") else "")
            cols[i].button(label, key=f"ex{i}", use_container_width=True, on_click=use_example, args=(ex["question"], ex.get("as_of")))
        q = st.text_area("Câu hỏi", key="question", height=100, max_chars=1000, placeholder="Ví dụ: Mức phạt khi không đội mũ bảo hiểm là bao nhiêu?")
        if st.button("Hỏi", type="primary", key="ask", disabled=not q.strip()):
            try:
                with st.spinner("Đang tra cứu..."):
                    st.session_state["last"] = backend.ask(q, as_of=as_of, top_k=top_k, use_llm=not retrieve_only)
            except client.BackendError as e:
                st.session_state.pop("last", None)
                st.error(f"{e.message} ({e.code})")
        if "last" in st.session_state:
            show_answer(st.session_state["last"])

    with tab_cmp:
        st.write("Cùng một câu hỏi, hai ngày tham chiếu khác nhau: xem điều khoản nào đổi trạng thái, xuất hiện hoặc biến mất.")
        cq = st.text_input("Câu hỏi", key="cmp_q")
        d1, d2 = st.columns(2)
        a_date = d1.date_input("Ngày A", min_value=datetime.date(2025, 1, 1), max_value=datetime.date(2030, 12, 31), key="cmp_a")
        b_date = d2.date_input("Ngày B", min_value=datetime.date(2025, 1, 1), max_value=datetime.date(2030, 12, 31), key="cmp_b")
        if st.button("So sánh", key="compare", disabled=not cq.strip()):
            try:
                ra = backend.retrieve(cq, as_of=a_date.isoformat(), top_k=top_k)
                rb = backend.retrieve(cq, as_of=b_date.isoformat(), top_k=top_k)
                st.session_state["cmp"] = (ra, rb)
            except client.BackendError as e:
                st.session_state.pop("cmp", None)
                st.error(f"{e.message} ({e.code})")
        if "cmp" in st.session_state:
            ra, rb = st.session_state["cmp"]
            diff = helpers.diff_sources(ra["sources"], rb["sources"])
            st.subheader("Khác biệt")
            if not (diff["only_a"] or diff["only_b"] or diff["changed"]):
                st.success("Không có khác biệt trong top nguồn giữa hai ngày.")
            for ch in diff["changed"]:
                if "pending_after" in ch:
                    before = ", ".join(ch["pending_before"]) or "không còn"
                    after = ", ".join(ch["pending_after"]) or "không còn"
                    st.markdown(f"- **{ch['citation']}** · Mốc áp dụng còn chờ: {before} → {after}")
                    continue
                st.markdown(f"- **{ch['citation']}**: {helpers.badge(ch['from'])} → {helpers.badge(ch['to'])}")
            for s in diff["only_a"]:
                st.markdown(f"- Chỉ có ở ngày A: **{s['citation']}** · {helpers.badge(s['status'])}")
            for s in diff["only_b"]:
                st.markdown(f"- Chỉ có ở ngày B: **{s['citation']}** · {helpers.badge(s['status'])}")
            ca, cb = st.columns(2)
            with ca:
                st.markdown(f"**Ngày A: {ra['as_of']}**")
                show_sources(ra["sources"], "cmp_a")
            with cb:
                st.markdown(f"**Ngày B: {rb['as_of']}**")
                show_sources(rb["sources"], "cmp_b")

    with tab_prov:
        last = st.session_state.get("last")
        options = [s["id"] for s in last["sources"]] if last else []
        pick = st.selectbox("Chọn từ kết quả vừa hỏi", ["—", *options], key="prov_pick")
        typed = st.text_input("hoặc nhập mã chunk", key="prov_typed", placeholder="168/2024/NĐ-CP|42|1|b")
        pdate = st.date_input("Ngày tham chiếu", min_value=datetime.date(2025, 1, 1), max_value=datetime.date(2030, 12, 31), key="prov_date")
        chunk_id = typed.strip() or (pick if pick != "—" else "")
        if chunk_id:
            try:
                p = backend.provision(chunk_id, as_of=pdate.isoformat())
            except client.BackendError as e:
                st.error(f"{e.message} ({e.code})")
            else:
                st.subheader(p["citation"])
                st.markdown(f"**Trạng thái tại {p['as_of']}:** {helpers.badge(p['status'])}")
                st.write(p["text"])
                if p.get("own_effective_from"):
                    st.info(f"Điều khoản này có mốc hiệu lực riêng: {p['own_effective_from']}.")
                for dfr in p.get("deferred_application", []):
                    st.info(f"Áp dụng muộn: từ {dfr['from']} (theo bản sửa đổi có hiệu lực từ {dfr['since']}).")
                if p.get("amended_by_edges"):
                    st.markdown("**Bị sửa đổi bởi**")
                    st.dataframe(helpers.edge_rows(p["amended_by_edges"]), use_container_width=True, hide_index=True)
                if p.get("amends_edges"):
                    st.markdown("**Văn bản này sửa đổi**")
                    st.dataframe(helpers.edge_rows(p["amends_edges"]), use_container_width=True, hide_index=True)
                if not p.get("amended_by_edges") and not p.get("amends_edges"):
                    st.caption("Chưa có sửa đổi nào ghi nhận cho điều khoản này.")


main()
