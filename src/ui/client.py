"""Backend cho giao diện: gọi API qua HTTP (`API_URL`) hoặc chạy dịch vụ ngay trong tiến trình (không cần API).

Module này cố ý KHÔNG import `src.service` ở mức module để image giao diện (chỉ cần streamlit + httpx) không phải mang theo cả lõi truy xuất.
"""
import os
import re
import weakref
from urllib.parse import quote


class BackendError(Exception):
    def __init__(self, code, message, status=None):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


class HttpBackend:
    kind = "http"

    def __init__(self, base_url, api_key=None, timeout=90.0, client=None):
        import httpx
        self.client_id = None
        self.base_url = base_url.rstrip("/")
        self._c = client or httpx.Client(base_url=self.base_url, timeout=timeout, headers={"X-API-Key": api_key} if api_key else {})

        self._close = weakref.finalize(self, self._c.close) if client is None else None

    def close(self):
        if self._close:
            self._close()

    def _req(self, method, path, **kw):
        import httpx
        try:
            if self.client_id and (subject := self.client_id()):
                kw["headers"] = {"X-UI-Subject": subject}
            r = self._c.request(method, path, **kw)
        except httpx.TimeoutException:
            raise BackendError("timeout", "API không phản hồi kịp (quá thời gian chờ).") from None
        except httpx.HTTPError as e:
            raise BackendError("unreachable", f"Không kết nối được API tại {self.base_url} ({type(e).__name__}).") from None
        try:
            body = r.json()
        except ValueError:
            body = None
        if r.is_success and isinstance(body, dict):
            return body
        err = body.get("error") if isinstance(body, dict) else None
        if isinstance(err, dict):
            raise BackendError(err.get("code", "error"), err.get("message", "API trả lỗi."), r.status_code)
        raise BackendError("http_error", f"Phản hồi API không hợp lệ (HTTP {r.status_code}).", r.status_code)

    def info(self):
        return self._req("GET", "/info")

    def retrieve(self, question, as_of=None, top_k=8):
        return self._req("POST", "/v1/retrieve", json={"question": question, "as_of": as_of, "top_k": top_k})

    def ask(self, question, as_of=None, top_k=None, use_llm=True):
        return self._req("POST", "/v1/ask", json={"question": question, "as_of": as_of, "top_k": top_k, "use_llm": use_llm})

    def provision(self, chunk_id, as_of=None):
        if not re.fullmatch(r"[\w-]+(?:/[\w-]+)*\|[\w-]+\|[\w-]+\|[\w-]+", chunk_id):
            raise BackendError("not_found", "Mã chunk không hợp lệ.", 404)
        return self._req("GET", f"/v1/provisions/{quote(chunk_id, safe='')}", params={"as_of": as_of} if as_of else None)


class InProcessBackend:
    kind = "in-process"

    def __init__(self, service, env=None, client_id=None):
        from src.rate_limit import RateLimiter
        from src.api.settings import Settings
        self.service = service
        self.limiter = RateLimiter(Settings.from_env(env).rate_limit_per_minute)
        self.client_id = client_id or (lambda: "local")

    def _call(self, fn, *a, **k):
        from src.service.core import ServiceError
        allowed, retry = self.limiter.check(self.client_id() or "anonymous")
        if not allowed:
            raise BackendError("rate_limited", f"Quá nhiều yêu cầu; thử lại sau {retry} giây.", 429)
        try:
            return fn(*a, **k)
        except ServiceError as e:
            raise BackendError(e.code, e.message, e.status) from None

    def info(self):
        from src.api.main import EXAMPLES
        return {**self.service.info(), "examples": EXAMPLES}

    def retrieve(self, question, as_of=None, top_k=8):
        return self._call(self.service.retrieve, question, as_of=as_of, top_k=top_k)

    def ask(self, question, as_of=None, top_k=None, use_llm=True):
        return self._call(self.service.ask, question, as_of=as_of, top_k=top_k, use_llm=use_llm)

    def provision(self, chunk_id, as_of=None):
        return self._call(self.service.provision, chunk_id, as_of=as_of)


def make_backend(env=None):
    env = os.environ if env is None else env
    url = env.get("API_URL", "").strip()
    if url:
        return HttpBackend(url, api_key=env.get("API_KEY") or None, timeout=float(env.get("API_TIMEOUT", "90")))
    from src.service.core import LegalQAService
    return InProcessBackend(LegalQAService.from_config(env=env), env=env)
