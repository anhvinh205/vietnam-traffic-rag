import json
import urllib.error
from src.generation import llm, prompt, run as gen_run
from conftest import requires_data


def test_prompt_includes_temporal_flags_compact_superseded_and_extracts_date():
    cmap = {
        "168/2024/NĐ-CP|42|1|b": {"index_text": "168/2024/NĐ-CP > Điều 42. Phạt tiền cũ 5.000.000 đồng."},
        "238/2026/NĐ-CP|13|None|None": {"index_text": "238/2026/NĐ-CP > Điều 13. Sửa đổi Điều 42: 37.500.000 đồng."},
        "238/2026/NĐ-CP|18|None|None": {"index_text": "238/2026/NĐ-CP > Điều 18. Quy định ghi hình người lái..."},
    }
    hits = [
        {"id": "168/2024/NĐ-CP|42|1|b", "status": "superseded", "amended_by": ["238/2026/NĐ-CP|13|None|None"]},
        {"id": "238/2026/NĐ-CP|13|None|None", "status": "amendment_in_force", "effective_from": "2026-08-15"},
        {
            "id": "238/2026/NĐ-CP|18|None|None",
            "status": "amendment_in_force",
            "effective_from": "2026-08-15",
            "applies_from": [{"from": "2028-01-01", "ap_dung": "ghi hình người lái xe tải"}],
        },
    ]
    sys_p, usr_p = prompt.build_messages("Ngày 01/09/2026 mức phạt tối đa?", hits, cmap)
    assert "as_of): 2026-09-01" in usr_p
    assert "Bản gốc đã bị thay/bãi bỏ bởi 238/2026/NĐ-CP|13|None|None" in usr_p
    assert "Phạt tiền cũ 5.000.000 đồng" not in usr_p   # compact đã loại text cũ khi có bản sửa đổi
    assert "2028-01-01" in usr_p
    assert '"citations"' in sys_p

    _, usr_no_status = prompt.build_messages("Hôm nay?", hits, cmap, as_of="2026-11-22", include_status=False, superseded_context="full")
    assert "trạng_thái=" not in usr_no_status and "Phạt tiền cũ 5.000.000 đồng" in usr_no_status


def test_gemini_uses_header_thinking_budget_and_json_mode(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-gem-key")
    url, headers, payload = llm.build_request(
        "gemini", "gemini-2.5-flash", "SYS", "USR", temperature=0.0, max_tokens=1024, thinking_budget=0, structured_output=True
    )
    assert "key=" not in url and headers["x-goog-api-key"] == "secret-gem-key"
    assert payload["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 0}
    assert payload["generationConfig"]["responseMimeType"] == "application/json"

    resp = {
        "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": '{"answer":"Phạt 800k","citations":[],"refused":false,"caveats":[]}'}]}}],
        "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20},
    }
    text, fin, usage = llm.extract_metadata("gemini", resp)
    assert fin == "STOP" and usage["promptTokenCount"] == 100
    assert llm.parse_structured_output(text)["json_ok"] is True


@requires_data
def test_retry_network_cache_and_resume(monkeypatch, tmp_path):
    calls = {"n": 0}

    class FakeResp:
        def __init__(self, body): self.body = body
        def read(self): return json.dumps(self.body).encode("utf-8")
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake_urlopen(req, timeout=60):
        calls["n"] += 1
        if calls["n"] == 1:
            raise urllib.error.URLError("temporary network glitch")
        body = {"answer": "Phạt 800.000 đồng (điểm a khoản 3 Điều 6 NĐ 168/2024).", "citations": [{"doc": "168/2024/NĐ-CP", "dieu": "6", "khoan": "3", "diem": "a"}], "refused": False, "caveats": []}
        return FakeResp({"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(body, ensure_ascii=False)}]}}], "usageMetadata": {"totalTokenCount": 50}})

    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)

    cache_dir = tmp_path / "cache"
    client = llm.FreeTierLLM(provider="gemini", model="gemini-2.5-flash", delay_s=0.0, cache_dir=cache_dir)
    r1 = client.call("s", "u")
    r2 = client.call("s", "u")
    assert calls["n"] == 2 and r1["cached"] is False and r2["cached"] is True

    from src.config import load_config
    cfg = load_config("configs/baseline.yaml")
    summary1, _ = gen_run.run(cfg, retriever="bm25", temporal=True, split="dev", llm=client, limit=2, out_dir=tmp_path)
    jpath = summary1["jsonl_log"]
    calls_before_resume = calls["n"]
    summary2, _ = gen_run.run(cfg, retriever="bm25", temporal=True, split="dev", llm=client, limit=2, out_dir=tmp_path, resume_jsonl=jpath)
    assert calls["n"] == calls_before_resume
    assert summary2["n_questions"] == 2 and summary2["n_errors"] == 0


@requires_data
def test_resume_repairs_partial_tail_and_checks_model_and_dry_run(tmp_path):
    from synth import FakeLLM
    from src.config import load_config
    cfg = load_config()
    client = FakeLLM()
    opts = dict(retriever="bm25", limit=1, llm=client, out_dir=tmp_path)
    dry, _ = gen_run.run(cfg, dry_run=True, **opts)
    path = dry["jsonl_log"]
    with open(path, "ab") as f:
        f.write(b'{"answer":"')
    real, _ = gen_run.run(cfg, resume_jsonl=path, **opts)
    assert len(client.calls) == 1 and real["generation_eval"]["validity"]["n_evaluated"] == 1
    gen_run.run(cfg, resume_jsonl=path, **opts)
    assert len(client.calls) == 1
    client.model = "other-model"
    gen_run.run(cfg, resume_jsonl=path, **opts)
    assert len(client.calls) == 2
