"""Client gọi LLM tối giản (chỉ dùng thư viện chuẩn):
- Bảo mật: gửi Gemini API key qua header `x-goog-api-key` (không đặt trên URL).
- Gemini 2.5 Flash: hỗ trợ `thinkingBudget`, `responseMimeType=application/json`, đọc `finishReason` và `usageMetadata`.
- Độ tin cậy: retry cả lỗi HTTP 429/5xx lẫn lỗi mạng/timeout; cache theo SHA-256 của prompt + cấu hình.
"""
import hashlib
import logging
import json
import os
import re
import time
import threading
from src.cache_io import atomic_output
import urllib.error
import urllib.request
from pathlib import Path

log = logging.getLogger("vnrag.llm")

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def _resolve_api_key(provider, explicit_key=None, env=None):
    env = os.environ if env is None else env
    if explicit_key:
        return explicit_key
    if provider == "gemini":
        return env.get("GEMINI_API_KEY") or env.get("GOOGLE_API_KEY")
    return (
        env.get("OPENAI_API_KEY")
        or env.get("GROQ_API_KEY")
        or env.get("OPENROUTER_API_KEY")
    )


def llm_error_message(exc, client):
    text = f"{type(exc).__name__}: {exc}"
    for key in (getattr(client, "api_key", None), _resolve_api_key(getattr(client, "provider", "gemini"))):
        if key:
            text = text.replace(key, "***")
    return text[:300]


def _post_json(url, payload, headers, timeout=60, retries=4):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers}, method="POST")
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            e.close()
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(min(2 ** (attempt + 1), 30))
                continue
            raise RuntimeError(f"LLM API lỗi HTTP {e.code}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt < retries:
                time.sleep(min(2 ** (attempt + 1), 30))
                continue
            raise RuntimeError(f"LLM API lỗi kết nối/timeout: {e}") from e


def build_request(
    provider,
    model,
    system_prompt,
    user_prompt,
    temperature=0.0,
    max_tokens=1024,
    base_url="",
    api_key=None,
    thinking_budget=0,
    structured_output=True,
):
    """Tạo `(url, headers, payload)` cho Gemini (header `x-goog-api-key`) hoặc OpenAI-compatible."""
    key = _resolve_api_key(provider, api_key)
    if provider == "gemini":
        if not key:
            raise RuntimeError("Thiếu GEMINI_API_KEY (hoặc GOOGLE_API_KEY) trong biến môi trường.")
        url = GEMINI_ENDPOINT.format(model=model)
        headers = {"x-goog-api-key": key}
        gen_cfg = {"temperature": temperature, "maxOutputTokens": max_tokens}
        if thinking_budget is not None and "2.5" in model:
            budget = int(thinking_budget)
            if "pro" in model.lower():      # theo tài liệu Gemini API, dòng 2.5 Pro không tắt được thinking (tối thiểu 128) — cần xác minh phiên bản hiện hành
                budget = max(budget, 128)
            gen_cfg["thinkingConfig"] = {"thinkingBudget": budget}
        if structured_output:
            gen_cfg["responseMimeType"] = "application/json"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_cfg,
        }
        return url, headers, payload

    if provider == "openai_compat":
        if not base_url:
            raise RuntimeError("Cần `generation.base_url` khi dùng provider=openai_compat.")
        url = base_url.rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        payload = {
            "model": model,
            "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if structured_output:
            payload["response_format"] = {"type": "json_object"}
        return url, headers, payload

    raise ValueError(f"Provider không hỗ trợ: {provider}")


def extract_metadata(provider, resp):
    """Trích `(text, finish_reason, usage)` từ phản hồi JSON của API."""
    if provider == "gemini":
        cands = resp.get("candidates") or []
        c0 = cands[0] if cands else {}
        parts = (c0.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        return text, c0.get("finishReason"), resp.get("usageMetadata") or {}
    choices = resp.get("choices") or []
    c0 = choices[0] if choices else {}
    text = ((c0.get("message") or {}).get("content") or "").strip()
    return text, c0.get("finish_reason"), resp.get("usage") or {}


def extract_text(provider, resp):
    return extract_metadata(provider, resp)[0]


def parse_structured_output(text: str):
    """Parse JSON có cấu trúc `{answer, citations, refused, caveats}`; fallback sang text thường nếu LLM trả ngoài JSON."""
    s = (text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.S).strip()
    try:
        obj = json.loads(s)
        if isinstance(obj, dict) and isinstance(obj.get("answer"), str):
            return {
                "answer": str(obj.get("answer") or ""),
                "citations": obj.get("citations") if isinstance(obj.get("citations"), list) else [],
                "refused": obj.get("refused") if isinstance(obj.get("refused"), bool) else None,
                "caveats": obj.get("caveats") if isinstance(obj.get("caveats"), list) else [],
                "json_ok": True,
            }
    except Exception:
        pass
    return {"answer": text, "citations": None, "refused": None, "caveats": [], "json_ok": False}


def is_cacheable(out, structured_output=True):
    """Chỉ cache phản hồi hoàn chỉnh: finish_reason bình thường, có nội dung, và (nếu yêu cầu JSON) JSON hợp lệ.
    Bản cắt cụt (MAX_TOKENS), bị chặn, rỗng hay JSON lỗi KHÔNG được cache để lần chạy lại gọi API lần nữa."""
    if not isinstance(out, dict) or not isinstance(out.get("text"), str) or not out["text"].strip():
        return False
    if out.get("finish_reason") and str(out["finish_reason"]).upper() not in ("STOP", "STOP_SEQUENCE", "END_TURN"):
        return False
    parsed = out.get("parsed")
    return isinstance(parsed, dict) and isinstance(parsed.get("answer"), str) and bool(parsed["answer"].strip()) and (
        not structured_output or parsed.get("json_ok") is True)


def prompt_hash(provider, model, temperature, thinking_budget, structured_output, system_prompt, user_prompt, max_tokens=None, base_url=""):
    h = hashlib.sha256()
    for part in (provider, model, str(temperature), str(thinking_budget), str(structured_output), str(max_tokens), base_url or "", system_prompt, user_prompt):
        h.update(part.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


class FreeTierLLM:
    """Wrapper gọi API free-tier có cache theo hash prompt, theo dõi `usage`/`finish_reason` và giãn cách request."""

    def __init__(
        self,
        provider="gemini",
        model="gemini-2.5-flash",
        base_url="",
        temperature=0.0,
        max_tokens=1024,
        thinking_budget=0,
        structured_output=True,
        delay_s=4.0,
        api_key=None,
        cache_dir=None,
        max_concurrent=4,
    ):
        self.provider = provider
        self.model = model
        self.base_url = base_url
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.thinking_budget = thinking_budget
        self.structured_output = structured_output
        self.delay_s = delay_s
        self.api_key = api_key
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self._capacity = threading.BoundedSemaphore(max(1, int(max_concurrent)))
        self._next_call = 0.0
        self._schedule_lock = threading.Lock()

    def call(self, system_prompt, user_prompt):
        """Trả về dict `{text, parsed, finish_reason, usage, latency_ms, prompt_sha256, cached}`."""
        ph = prompt_hash(
            self.provider, self.model, self.temperature, self.thinking_budget,
            self.structured_output, system_prompt, user_prompt,
            max_tokens=self.max_tokens, base_url=self.base_url,
        )
        if self.cache_dir:
            cf = self.cache_dir / f"{ph}.json"
            try:
                cached_obj = json.loads(cf.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                cached_obj = None
            if is_cacheable(cached_obj, self.structured_output) and cached_obj.get("prompt_sha256") == ph:
                parsed = self._parse(cached_obj["text"])
                if parsed.get("answer") and (not self.structured_output or parsed["json_ok"]):
                    return {**cached_obj, "parsed": parsed, "finish_reason": cached_obj.get("finish_reason"),
                            "usage": {}, "latency_ms": 0.0, "cached": True}

        if not self._capacity.acquire(blocking=False):
            raise RuntimeError("LLM đang xử lý đủ số yêu cầu đồng thời. Vui lòng thử lại sau.")
        try:
            return self._generate(system_prompt, user_prompt, ph)
        finally:
            self._capacity.release()

    def _generate(self, system_prompt, user_prompt, ph):
        with self._schedule_lock:
            now = time.monotonic()
            slot = max(now, self._next_call)
            self._next_call = slot + self.delay_s
        if slot > now:
            time.sleep(slot - now)
        url, headers, payload = build_request(
            self.provider, self.model, system_prompt, user_prompt,
            self.temperature, self.max_tokens, self.base_url, self.api_key,
            self.thinking_budget, self.structured_output,
        )
        t0 = time.perf_counter()
        resp = _post_json(url, payload, headers)
        lat_ms = round((time.perf_counter() - t0) * 1000, 2)

        text, finish_reason, usage = extract_metadata(self.provider, resp)
        parsed = self._parse(text)
        out = {
            "text": text,
            "parsed": parsed,
            "finish_reason": finish_reason,
            "usage": usage,
            "latency_ms": lat_ms,
            "prompt_sha256": ph,
            "cached": False,
        }
        if self.cache_dir and is_cacheable(out, self.structured_output):
            try:        # cache chỉ để tiết kiệm quota: không ghi được (hệ thống tệp chỉ đọc, sai quyền, đầy đĩa) thì bỏ qua, không làm hỏng lời gọi
                with atomic_output(self.cache_dir / f"{ph}.json") as f:
                    f.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))
            except OSError as e:
                log.warning("không ghi được cache LLM (%s): %s", type(e).__name__, e)
        return out

    def _parse(self, text):
        if self.structured_output:
            return parse_structured_output(text)
        return {"answer": text, "citations": None, "refused": None, "caveats": [], "json_ok": False}

    def generate(self, system_prompt, user_prompt):
        return self.call(system_prompt, user_prompt)["parsed"]["answer"]
