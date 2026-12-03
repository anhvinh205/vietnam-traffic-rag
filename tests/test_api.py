"""Test FastAPI bằng TestClient với dịch vụ tổng hợp (không cần dữ liệu thật, không gọi mạng) + smoke test trên dữ liệu thật."""
import pytest
from conftest import requires_data
from fastapi.testclient import TestClient
from synth import D168, D238, FakeLLM, make_service

from src.api.main import RateLimiter, create_app
from src.api.settings import Settings

Q = {"question": "Chủ tịch Ủy ban nhân dân cấp xã phạt tiền tối đa bao nhiêu?", "as_of": "2026-11-22"}


@pytest.fixture
def client():
    llm = FakeLLM({"answer": "Theo Điều 13 NĐ 238/2026, tối đa 37.500.000 đồng.", "refused": False, "caveats": [],
                   "citations": [{"doc": D238, "dieu": "13"}]})
    with TestClient(create_app(make_service(llm), Settings(rate_limit_per_minute=0))) as c:
        yield c


def test_health_ready_info_and_root(client):
    assert client.get("/health").json()["status"] == "ok"
    r = client.get("/ready").json(); assert r["status"] == "ready" and r["chunks"] == 7 and r["llm"] is True
    i = client.get("/info").json()
    assert i["corpus"]["n_chunks"] == 7 and i["examples"] and "không phải tư vấn pháp lý" in i["disclaimer"]
    assert client.get("/").json()["docs"] == "/docs"


def test_retrieve_endpoint_point_in_time_and_contract(client):
    r = client.post("/v1/retrieve", json={**Q, "top_k": 4})
    assert r.status_code == 200
    j = r.json()
    assert j["as_of"] == "2026-11-22" and j["as_of_source"] == "request" and 1 <= len(j["sources"]) <= 4
    st = {s["id"]: s["status"] for s in j["sources"]}
    assert st[f"{D238}|13|None|None"] == "amendment_in_force" and st[f"{D168}|42|1|b"] == "superseded"
    early = client.post("/v1/retrieve", json={**Q, "as_of": "2026-03-01"}).json()
    assert f"{D238}|13|None|None" not in [s["id"] for s in early["sources"]]
    assert "text" not in client.post("/v1/retrieve", json={**Q, "include_text": False}).json()["sources"][0] or \
        client.post("/v1/retrieve", json={**Q, "include_text": False}).json()["sources"][0]["text"] is None


def test_ask_endpoint_returns_answer_citations_and_guardrail_fields(client):
    j = client.post("/v1/ask", json=Q).json()
    assert j["answer"].startswith("Theo Điều 13") and j["degraded"] is False and j["model"] == "fake-model"
    assert j["citations"][0]["in_sources"] is True and j["guardrail"] == [] and j["sources"] and "disclaimer" in j
    assert j["as_of_source"] == "request" and set(j["latency_ms"]) == {"retrieval", "llm", "total"}


def test_ask_extracts_date_from_question_and_defaults_to_today(client):
    j = client.post("/v1/ask", json={"question": "Ngày 01/03/2026 chủ tịch xã phạt tiền tối đa bao nhiêu?"}).json()
    assert j["as_of"] == "2026-03-01" and j["as_of_source"] == "question"
    j = client.post("/v1/ask", json={"question": "chủ tịch xã phạt tiền tối đa bao nhiêu?"}).json()
    assert j["as_of"] == "2026-11-26" and j["as_of_source"] == "default_today"


def test_ask_without_llm_is_degraded_not_an_error():
    with TestClient(create_app(make_service(None), Settings(rate_limit_per_minute=0))) as c:
        r = c.post("/v1/ask", json=Q)
        assert r.status_code == 200 and r.json()["degraded"] is True and r.json()["answer"] is None and r.json()["sources"]
        assert c.post("/v1/ask", json={**Q, "use_llm": False}).json()["degraded"] is False


@pytest.mark.parametrize("payload,status", [
    ({}, 422), ({"question": ""}, 422), ({"question": "   "}, 422), ({"question": "x" * 1001}, 422),
    ({"question": "hỏi", "as_of": "2026-13-45"}, 422), ({"question": "hỏi", "as_of": "hôm qua"}, 422),
    ({"question": "hỏi", "top_k": 0}, 422), ({"question": "hỏi", "top_k": 31}, 422), ({"question": "hỏi", "top_k": "nhiều"}, 422)])
def test_validation_errors_use_the_error_envelope(client, payload, status):
    r = client.post("/v1/ask", json=payload)
    assert r.status_code == status
    j = r.json()
    assert j["error"]["code"] == "validation_error" and j["request_id"] and isinstance(j["error"]["details"], list)


def test_request_id_is_echoed_or_generated_and_headers(client):
    r = client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert r.headers["X-Request-ID"] == "abc-123" and r.headers["X-Content-Type-Options"] == "nosniff" and float(r.headers["X-Process-Time-ms"]) >= 0
    bad = client.get("/health", headers={"X-Request-ID": "bad id with spaces!"}).headers["X-Request-ID"]
    assert bad != "bad id with spaces!" and len(bad) == 32
    assert client.post("/v1/ask", json=Q).headers["Cache-Control"] == "no-store"
    assert client.post("/v1/ask", json={"question": ""}).json()["request_id"]


def test_provision_endpoint_with_history_and_404(client):
    r = client.get(f"/v1/provisions/{D168}|42|1|b", params={"as_of": "2026-11-22"})
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "superseded" and j["amended_by_edges"][0]["effective_from"] == "2026-08-15" and j["citation"].startswith("điểm b khoản 1 Điều 42")
    assert "amended_by_edges" not in client.get(f"/v1/provisions/{D168}|42|1|b", params={"history": "false"}).json()
    nf = client.get("/v1/provisions/khong|co|chunk|nay")
    assert nf.status_code == 404 and nf.json()["error"]["code"] == "not_found"
    assert client.get(f"/v1/provisions/{D168}|42|1|b", params={"as_of": "bậy"}).status_code == 422


def test_api_key_authentication_on_v1_only():
    app = create_app(make_service(FakeLLM()), Settings(api_keys=("s3cret-key", "other"), rate_limit_per_minute=0))
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200 and c.get("/info").status_code == 200       # vận hành không cần khoá
        assert c.post("/v1/ask", json=Q).status_code == 401
        assert c.post("/v1/ask", json=Q, headers={"X-API-Key": "sai"}).json()["error"]["code"] == "unauthorized"
        assert c.post("/v1/retrieve", json=Q).status_code == 401 and c.get(f"/v1/provisions/{D168}|42|1|b").status_code == 401
        assert c.post("/v1/ask", json=Q, headers={"X-API-Key": "other"}).status_code == 200


def test_rate_limit_on_business_routes_with_retry_after_envelope():
    app = create_app(make_service(FakeLLM()), Settings(rate_limit_per_minute=3))
    with TestClient(app) as c:
        codes = [c.post("/v1/ask", json=Q).status_code for _ in range(5)]
        assert codes == [200, 200, 200, 429, 429]
        r = c.post("/v1/ask", json=Q)
        assert r.json()["error"]["code"] == "rate_limited" and "giây" in r.json()["error"]["message"]
        assert c.post("/v1/retrieve", json=Q).status_code == 429
        assert c.get(f"/v1/provisions/{D168}|42|1|b").status_code == 429
        assert int(r.headers["Retry-After"]) > 0 and c.get("/health").status_code == 200


def test_rate_limiter_sliding_window_and_isolation():
    now = [1000.0]
    rl = RateLimiter(2, clock=lambda: now[0])
    assert rl.check("a")[0] and rl.check("a")[0] and not rl.check("a")[0]
    assert rl.check("b")[0]                                                  # khoá khác không ảnh hưởng
    now[0] += 61
    assert rl.check("a")[0]                                                  # cửa sổ trượt: hết 60 giây thì được lại
    assert RateLimiter(0).check("x") == (True, 0)


def test_service_unavailable_is_503_but_health_stays_up(monkeypatch):
    import src.api.main as m

    def boom(*a, **k):
        raise FileNotFoundError("data/processed/36-2024-qh15.jsonl")
    monkeypatch.setattr(m.LegalQAService, "from_config", staticmethod(boom))
    with TestClient(create_app(None, Settings(rate_limit_per_minute=0))) as c:
        assert c.get("/health").status_code == 200
        r = c.get("/ready")
        assert r.status_code == 503 and r.json()["error"]["code"] == "service_unavailable" and "FileNotFoundError" in r.json()["error"]["message"]
        assert c.post("/v1/ask", json=Q).status_code == 503


def test_unhandled_error_becomes_500_envelope_without_leaking_details():
    svc = make_service(FakeLLM())
    svc.retrieve = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("chi tiết nội bộ nhạy cảm"))
    with TestClient(create_app(svc, Settings(rate_limit_per_minute=0)), raise_server_exceptions=False) as c:
        r = c.post("/v1/retrieve", json=Q)
        assert r.status_code == 500 and r.json()["error"]["code"] == "internal_error" and "nhạy cảm" not in r.text and r.json()["request_id"]


def test_cors_only_when_configured():
    with TestClient(create_app(make_service(FakeLLM()), Settings(cors_origins=("https://app.example",), rate_limit_per_minute=0))) as c:
        ok = c.options("/v1/ask", headers={"Origin": "https://app.example", "Access-Control-Request-Method": "POST"})
        assert ok.headers.get("access-control-allow-origin") == "https://app.example"
        no = c.options("/v1/ask", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        assert "access-control-allow-origin" not in no.headers
    with TestClient(create_app(make_service(FakeLLM()), Settings(rate_limit_per_minute=0))) as c:
        assert "access-control-allow-origin" not in c.get("/health", headers={"Origin": "https://x.example"}).headers


def test_openapi_documents_every_public_route(client):
    spec = client.get("/openapi.json").json()
    assert {"/health", "/ready", "/info", "/v1/retrieve", "/v1/ask", "/v1/provisions/{chunk_id}"} <= set(spec["paths"])
    assert spec["info"]["version"] == "0.1.0" and "AskRequest" in spec["components"]["schemas"]


def test_settings_from_env_parsing():
    s = Settings.from_env({"API_KEYS": " a , b ,", "RATE_LIMIT_PER_MINUTE": "x", "CORS_ORIGINS": "https://a.com,https://b.com", "TRUST_PROXY": "TRUE", "LOG_FORMAT": "TEXT"})
    assert s.api_keys == ("a", "b") and s.rate_limit_per_minute == 30 and s.cors_origins == ("https://a.com", "https://b.com") and s.trust_proxy and s.log_format == "text"
    assert Settings.from_env({"RATE_LIMIT_PER_MINUTE": "-5"}).rate_limit_per_minute == 0 and not Settings.from_env({}).log_questions


@requires_data
def test_real_data_smoke(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False); monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("LLM_ENABLED", "false")
    with TestClient(create_app(None, Settings(rate_limit_per_minute=0))) as c:
        assert c.get("/ready").status_code == 200
        i = c.get("/info").json()
        assert i["corpus"]["n_chunks"] == 1892 and i["corpus"]["sha256"].startswith("42919afc3569") and i["amendment_graph"]["unresolved"] == 0
        j = c.post("/v1/retrieve", json={"question": "Chủ tịch Ủy ban nhân dân cấp xã có quyền phạt tiền đến bao nhiêu?", "as_of": "2026-11-22", "top_k": 10}).json()
        assert any(s["status"] == "amendment_in_force" for s in j["sources"]) or any(s["status"] == "superseded" for s in j["sources"])
        p = c.get(f"/v1/provisions/{D168}|42|1|b", params={"as_of": "2026-11-22"}).json()
        assert p["status"] == "superseded" and p["amended_by_edges"]


def test_client_quota_identity_requires_authentication_or_trusted_peer():
    from ipaddress import ip_network
    from starlette.requests import Request
    from src.api.main import _client_id

    def peer(addr):
        return Request({"type": "http", "client": (addr, 123), "headers": [(b"x-forwarded-for", b"10.0.0.9, 192.0.2.1")]})

    public = Settings(trust_proxy=True, trusted_proxies=(ip_network("127.0.0.0/8"),))
    assert _client_id(peer("127.0.0.1"), public, "unverified") == "ip:192.0.2.1"
    assert _client_id(peer("192.0.2.2"), public, None) == "ip:192.0.2.2"
    keys = Settings(api_keys=("abcdefgh-a", "abcdefgh-b"))
    assert _client_id(peer("127.0.0.1"), keys, keys.api_keys[0]) != _client_id(peer("127.0.0.1"), keys, keys.api_keys[1])


def test_invalid_embedded_dates_are_client_errors(client):
    for route in ("ask", "retrieve"):
        r = client.post("/v1/" + route, json={"question": "Ngày 2026-99-99 phạt bao nhiêu?"})
        assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_as_of"
