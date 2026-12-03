"""Test giao diện: hàm thuần, client HTTP, hợp đồng UI↔API và chạy ứng dụng Streamlit bằng AppTest (headless)."""
import datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest
from synth import D168, D238, FakeLLM, make_service

from src.api.main import create_app
from src.api.settings import Settings
from src.ui import client, helpers

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")
Q = "Chủ tịch Ủy ban nhân dân cấp xã phạt tiền tối đa bao nhiêu?"


# ------------------------------------------------------------------ hàm thuần
def test_badge_and_title_and_unknown_status():
    assert helpers.badge("superseded") == "🔴 Đã bị thay thế" and helpers.badge("lạ") == "⚪ lạ"
    assert helpers.source_title({"rank": 2, "citation": "Điều 6", "status": "in_force"}) == "[2] Điều 6 · 🟢 Đang hiệu lực"


def test_diff_sources_reports_changed_only_a_only_b():
    a = [{"id": "x", "citation": "X", "status": "in_force"}, {"id": "y", "citation": "Y", "status": "in_force"}]
    b = [{"id": "x", "citation": "X", "status": "superseded"}, {"id": "z", "citation": "Z", "status": "amendment_in_force"}]
    d = helpers.diff_sources(a, b)
    assert d["changed"] == [{"id": "x", "citation": "X", "from": "in_force", "to": "superseded"}]
    assert [s["id"] for s in d["only_a"]] == ["y"] and [s["id"] for s in d["only_b"]] == ["z"]
    assert helpers.diff_sources(a, a) == {"only_a": [], "only_b": [], "changed": []}


def test_edge_rows_formats_deferral_and_new_targets():
    e = [{"effective_from": "2026-08-15", "in_force_at_as_of": True, "amending_doc": D238, "amending_ref": "7.1", "action": "sua_doi_bo_sung", "status": "superseded",
          "chunks": [], "new_targets": ["Điều 20 khoản 5 điểm n"], "applies_from": [{"from": "2028-01-01", "ap_dung": "điểm l"}, {"from": "2029-01-01", "ap_dung": ""}]}]
    r = helpers.edge_rows(e)[0]
    assert r["Đã hiệu lực tại ngày chọn"] == "có" and r["Điều khoản liên quan"] == "Điều 20 khoản 5 điểm n" and r["Áp dụng muộn"] == "2028-01-01 (điểm l); 2029-01-01"


def test_today_vn_is_a_date_close_to_utc_today():
    assert abs((helpers.today_vn() - datetime.datetime.now(datetime.timezone.utc).date()).days) <= 1


# ------------------------------------------------------------------ client HTTP
def _http(handler):
    return client.HttpBackend("http://api.test", client=httpx.Client(base_url="http://api.test", transport=httpx.MockTransport(handler)))


def test_http_backend_maps_errors():
    def handler(req):
        p = req.url.path
        if p == "/info":
            return httpx.Response(503, json={"error": {"code": "service_unavailable", "message": "đang khởi động"}, "request_id": "r"})
        if p == "/v1/ask":
            raise httpx.ReadTimeout("chậm", request=req)
        if p == "/v1/retrieve":
            raise httpx.ConnectError("từ chối kết nối", request=req)
        return httpx.Response(502, text="<html>bad gateway</html>")
    b = _http(handler)
    with pytest.raises(client.BackendError) as e:
        b.info()
    assert (e.value.code, e.value.status, e.value.message) == ("service_unavailable", 503, "đang khởi động")
    with pytest.raises(client.BackendError) as e:
        b.ask("q")
    assert e.value.code == "timeout"
    with pytest.raises(client.BackendError) as e:
        b.retrieve("q")
    assert e.value.code == "unreachable" and "api.test" in e.value.message
    with pytest.raises(client.BackendError) as e:
        b.provision("a|b|c|d")
    assert e.value.code == "http_error" and e.value.status == 502


def test_http_backend_sends_api_key_and_json_payload():
    seen = {}

    def handler(req):
        seen["key"], seen["body"], seen["path"] = req.headers.get("x-api-key"), req.content, req.url.path
        return httpx.Response(200, json={"ok": True})
    b = client.HttpBackend("http://api.test", api_key="K", client=httpx.Client(base_url="http://api.test", headers={"X-API-Key": "K"}, transport=httpx.MockTransport(handler)))
    b.ask("hỏi gì đó", as_of="2026-03-01", top_k=5, use_llm=False)
    assert seen["key"] == "K" and b'"use_llm":false' in seen["body"].replace(b" ", b"") and seen["path"] == "/v1/ask"


def test_ui_client_against_the_real_api_contract():
    """HttpBackend → FastAPI thật (TestClient): UI và API dùng cùng một hợp đồng dữ liệu."""
    llm = FakeLLM({"answer": "Theo Điều 13 NĐ 238/2026.", "refused": False, "caveats": [], "citations": [{"doc": D238, "dieu": "13"}]})
    with TestClient(create_app(make_service(llm), Settings(rate_limit_per_minute=0)), base_url="http://testserver") as tc:
        b = client.HttpBackend("http://testserver", client=tc)
        assert b.info()["corpus"]["n_chunks"] == 7
        a = b.ask(Q, as_of="2026-11-22")
        assert a["answer"].startswith("Theo Điều 13") and a["sources"][0]["status"] == "amendment_in_force"
        assert b.retrieve(Q, as_of="2026-03-01")["as_of"] == "2026-03-01"
        p = b.provision(f"{D168}|42|1|b", as_of="2026-11-22")
        assert p["status"] == "superseded"
        with pytest.raises(client.BackendError) as e:
            b.provision("không|có|chunk|này")
        assert e.value.code == "not_found" and e.value.status == 404
        with pytest.raises(client.BackendError) as e:
            b.retrieve("", as_of="2026-03-01")
        assert e.value.code == "validation_error"


def test_make_backend_chooses_http_when_api_url_is_set(monkeypatch):
    b = client.make_backend({"API_URL": "http://api:8000/", "API_KEY": "k", "API_TIMEOUT": "5"})
    assert b.kind == "http" and b.base_url == "http://api:8000"


# ------------------------------------------------------------------ chạy ứng dụng Streamlit
@pytest.fixture(autouse=True)
def _clear_streamlit_caches():
    """cache_resource / cache_data sống suốt tiến trình: xoá để backend giả của test này không rò sang test khác."""
    import streamlit as st
    st.cache_resource.clear(); st.cache_data.clear()
    yield


@pytest.fixture
def app(monkeypatch):
    svc = make_service(FakeLLM({"answer": "Theo Điều 13 NĐ 238/2026, tối đa 37.500.000 đồng.", "refused": False, "caveats": ["Kiểm tra thẩm quyền."],
                                "citations": [{"doc": D238, "dieu": "13"}]}))
    monkeypatch.setattr(client, "make_backend", lambda env=None: client.InProcessBackend(svc))
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def text_of(at):
    parts = [m.value for m in at.markdown] + [e.value for e in at.error] + [w.value for w in at.warning] + [i.value for i in at.info] + [s.value for s in at.subheader]
    parts += [c.value for c in at.caption] + [m.value for m in at.metric]
    return "\n".join(map(str, parts))


def test_app_renders_disclaimer_sidebar_and_tabs(app):
    assert "không phải tư vấn pháp lý" in text_of(app)
    assert any("168/2024/NĐ-CP" in c.value for c in app.sidebar.caption) and len(app.tabs) == 3
    assert [b.key for b in app.button if b.key and b.key.startswith("ex")] == ["ex0", "ex1", "ex2"]


def test_app_ask_flow_shows_answer_citations_sources_and_status(app):
    app.session_state["as_of_mode"] = "Chọn ngày"
    app.session_state["as_of_date"] = datetime.date(2026, 11, 22)
    app.text_area(key="question").input(Q).run()
    app.checkbox(key="retrieve_only").uncheck().run()
    app.button(key="ask").click().run()
    assert not app.exception, [e.value for e in app.exception]
    t = text_of(app)
    assert "Theo Điều 13 NĐ 238/2026" in t and "Kiểm tra thẩm quyền." in t and "2026-11-22" in t
    assert "✅ Điều 13 238/2026/NĐ-CP" in t                                       # trích dẫn nằm trong nguồn
    assert "🔵 Văn bản sửa đổi (đã hiệu lực)" in " ".join(e.label for e in app.expander) or any("🔵" in e.label for e in app.expander)
    assert any("🔴" in e.label for e in app.expander)                              # bản gốc đã bị thay được đánh dấu


def test_app_retrieve_only_when_checkbox_is_on_and_degraded_message(monkeypatch):
    svc = make_service(None)
    monkeypatch.setattr(client, "make_backend", lambda env=None: client.InProcessBackend(svc))
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert at.checkbox(key="retrieve_only").value is True and at.checkbox(key="retrieve_only").disabled     # không có LLM: mặc định chỉ tra cứu
    at.text_area(key="question").input(Q).run()
    at.button(key="ask").click().run()
    assert not at.exception and "Nguồn" in [s.value for s in at.subheader] and len(at.expander) >= 1


def test_app_example_button_fills_question_without_streamlit_warnings(app, caplog):
    import logging
    with caplog.at_level(logging.WARNING):
        app.button(key="ex1").click().run()
    assert not app.exception and "mũ bảo hiểm" in app.text_area(key="question").value
    assert app.session_state["as_of_mode"] == "Chọn ngày" and app.session_state["as_of_date"] == datetime.date(2026, 3, 1)
    assert not [r for r in caplog.records if "default value but also had its value set" in r.getMessage()]      # không còn cảnh báo widget


def test_app_compare_tab_shows_status_change_between_two_dates(app):
    app.session_state["cmp_a"] = datetime.date(2026, 3, 1)
    app.session_state["cmp_b"] = datetime.date(2026, 11, 22)
    app.text_input(key="cmp_q").set_value(Q).run()
    app.button(key="compare").click().run()
    assert not app.exception, [e.value for e in app.exception]
    t = text_of(app)
    assert "Khác biệt" in t and "🟢 Đang hiệu lực" in t and "🔴 Đã bị thay thế" in t                 # cùng điều khoản đổi từ hiệu lực sang bị thay thế
    assert "Chỉ có ở ngày B" in t                                                                   # bản sửa đổi chỉ xuất hiện ở ngày B


def test_app_provision_tab_shows_history_table(app):
    app.session_state["prov_date"] = datetime.date(2026, 11, 22)
    app.text_input(key="prov_typed").set_value(f"{D168}|42|1|b").run()
    assert not app.exception, [e.value for e in app.exception]
    assert any("Bị sửa đổi bởi" in str(m.value) for m in app.markdown)
    assert len(app.dataframe) >= 1
    app.text_input(key="prov_typed").set_value("khong|co|chunk|nay").run()
    assert any("not_found" in e.value for e in app.error)


def test_app_shows_error_when_backend_cannot_start(monkeypatch):
    def boom(env=None):
        raise FileNotFoundError("data/processed/36-2024-qh15.jsonl")
    monkeypatch.setattr(client, "make_backend", boom)
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert any("Không khởi động được backend" in e.value for e in at.error)


def test_ui_bad_response_shape_and_literal_chunk_ids():
    for response in (httpx.Response(502, json={"error": "gateway"}), httpx.Response(200, text="<html>")):
        b = _http(lambda req: response)
        with pytest.raises(client.BackendError, match="Phản hồi API"):
            b.info()

    requests = []
    b = _http(lambda req: requests.append(req) or httpx.Response(200, json={"ok": True}))
    with pytest.raises(client.BackendError):
        b.provision("mã?ngoài|1|1|a")
    assert requests == []
    b.provision(f"{D168}|42|1|b")
    assert requests[0].url.path == f"/v1/provisions/{D168}|42|1|b"


def test_ui_limits_in_process_by_verified_identity():
    b = client.InProcessBackend(make_service(FakeLLM()), env={"RATE_LIMIT_PER_MINUTE": "1"})
    b.ask(Q, use_llm=False)
    with pytest.raises(client.BackendError) as exc:
        b.retrieve(Q)
    assert exc.value.status == 429
    b.client_id = lambda: "second-user"
    assert b.retrieve(Q)["sources"]
