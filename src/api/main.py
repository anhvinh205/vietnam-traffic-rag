"""FastAPI cho hệ thống hỏi đáp pháp luật giao thông theo thời điểm.

Chạy:  uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers      (tài liệu tương tác: /docs)
Khởi tạo dịch vụ nằm trong `lifespan` để tiến trình lên được kể cả khi dữ liệu lỗi: `/health` luôn 200 (liveness), `/ready` chỉ 200 khi dịch vụ đã nạp
xong (readiness), các endpoint `/v1/*` trả 503 kèm lý do nếu chưa sẵn sàng.
"""
import hashlib
import ipaddress
import contextlib
import datetime
import json
import logging
import re
import secrets
import time
import uuid
from typing import Optional

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.schemas import AskRequest, AskResponse, ErrorResponse, ProvisionResponse, RetrieveRequest, RetrieveResponse
from src.api.settings import Settings
from src.service.core import DISCLAIMER, LegalQAService, ServiceError
from src.rate_limit import RateLimiter
from src.version import __version__

log = logging.getLogger("vnrag.api")
_RID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
EXAMPLES = [
    {"question": "Xe máy chạy quá tốc độ từ 10 đến 20 km/h bị phạt bao nhiêu?", "as_of": None},
    {"question": "Mức phạt đối với người điều khiển xe mô tô không đội mũ bảo hiểm là bao nhiêu?", "as_of": "2026-03-01"},
    {"question": "Mức phạt đối với người điều khiển xe mô tô không đội mũ bảo hiểm là bao nhiêu?", "as_of": "2026-11-22"},
]

DESCRIPTION = f"""
Hỏi đáp **pháp luật giao thông đường bộ Việt Nam theo thời điểm** (Luật 36/2024, NĐ 168/2024, cùng các sửa đổi của Luật 118/2025 và NĐ 238/2026).

Điểm khác biệt: mỗi câu hỏi có một **ngày tham chiếu `as_of`**; hệ thống chỉ dùng quy định đã có hiệu lực vào ngày đó, đánh dấu điều khoản gốc đã bị thay
và kéo bản sửa đổi tương ứng vào ngữ cảnh. Câu trả lời được hậu kiểm bằng cùng bộ kiểm tra lỗi thời gian dùng khi đánh giá.

> {DISCLAIMER}
"""
TAGS = [{"name": "hỏi đáp", "description": "Truy xuất và sinh câu trả lời."}, {"name": "điều khoản", "description": "Trạng thái và lịch sử sửa đổi của một điều khoản."},
        {"name": "vận hành", "description": "Sức khoẻ, thông tin phiên bản và dữ liệu."}]


# ----------------------------------------------------------------------------- log JSON
class JsonFormatter(logging.Formatter):
    def format(self, record):
        d = {"ts": datetime.datetime.fromtimestamp(record.created, datetime.timezone.utc).isoformat(timespec="milliseconds"),
             "level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        d.update(getattr(record, "ctx", {}) or {})
        if record.exc_info:
            d["exc"] = self.formatException(record.exc_info)
        return json.dumps(d, ensure_ascii=False)


def setup_logging(settings):
    root = logging.getLogger("vnrag")
    root.setLevel(settings.log_level)
    if not any(getattr(h, "_vnrag", False) for h in root.handlers):
        h = logging.StreamHandler()
        h._vnrag = True
        h.setFormatter(JsonFormatter() if settings.log_format == "json" else logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        root.addHandler(h)
        root.propagate = False


# ----------------------------------------------------------------------------- giới hạn tốc độ
def _client_id(request, settings, api_key):
    if settings.api_keys and api_key:
        key_id = "key:" + hashlib.sha256(api_key.encode()).hexdigest()
        subject = request.headers.get("x-ui-subject", "")
        if (settings.ui_api_key and secrets.compare_digest(api_key.encode(), settings.ui_api_key.encode())
                and re.fullmatch("[0-9a-f]{64}", subject)):
            return key_id + ":" + subject
        return key_id
    peer = request.client.host if request.client else "unknown"
    if settings.trust_proxy:
        try:
            for hop in reversed(request.headers.get("x-forwarded-for", "").split(",")):
                addr = ipaddress.ip_address(peer)
                if not any(addr in network for network in settings.trusted_proxies):
                    break
                peer = str(ipaddress.ip_address(hop.strip()))
        except ValueError:
            peer = request.client.host if request.client else "unknown"
    return "ip:" + peer


def _error(status, code, message, request, details=None, headers=None):
    rid = getattr(request.state, "request_id", None)
    body = {"error": {"code": code, "message": message, **({"details": details} if details is not None else {})}, "request_id": rid}
    return JSONResponse(body, status_code=status, headers=headers)


# ----------------------------------------------------------------------------- ứng dụng
def create_app(service: Optional[LegalQAService] = None, settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or Settings.from_env()
    setup_logging(settings)
    limiter = RateLimiter(settings.rate_limit_per_minute)

    @contextlib.asynccontextmanager
    async def lifespan(app):
        app.state.startup_error = None
        if service is not None:
            app.state.service = service
        else:
            app.state.service = None
            t0 = time.perf_counter()
            try:
                app.state.service = LegalQAService.from_config()
                log.info("dịch vụ đã nạp", extra={"ctx": {"seconds": round(time.perf_counter() - t0, 2), "chunks": len(app.state.service.corpus),
                                                         "retriever": app.state.service.retriever_name, "llm": app.state.service.llm_available}})
            except Exception as e:
                app.state.startup_error = f"{type(e).__name__}: {e}"[:300]
                log.error("không nạp được dịch vụ: %s", app.state.startup_error)
        yield

    app = FastAPI(title="Hỏi đáp pháp luật giao thông theo thời điểm", version=__version__, description=DESCRIPTION, openapi_tags=TAGS, lifespan=lifespan,
                  responses={401: {"model": ErrorResponse}, 422: {"model": ErrorResponse}, 429: {"model": ErrorResponse}, 503: {"model": ErrorResponse}})
    app.state.settings, app.state.service, app.state.startup_error = settings, service, None
    if settings.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["GET", "POST"], allow_headers=["*", "X-API-Key"])

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id", "")
        request.state.request_id = rid if _RID.match(rid) else uuid.uuid4().hex
        t0 = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["X-Request-ID"] = request.state.request_id
            response.headers["X-Process-Time-ms"] = f"{(time.perf_counter() - t0) * 1000:.1f}"
            response.headers["X-Content-Type-Options"] = "nosniff"
            if request.url.path.startswith("/v1/"):
                response.headers["Cache-Control"] = "no-store"          # câu hỏi của người dùng không được cache trung gian
            return response
        finally:
            if request.url.path not in ("/health",):
                log.info("request", extra={"ctx": {"request_id": request.state.request_id, "method": request.method, "path": request.url.path,
                                                   "status": status, "ms": round((time.perf_counter() - t0) * 1000, 1)}})

    @app.exception_handler(ServiceError)
    async def _service_error(request, exc):
        return _error(exc.status, exc.code, exc.message, request, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request, exc):
        det = [{"loc": [str(x) for x in e["loc"]], "msg": e["msg"]} for e in exc.errors()]
        return _error(422, "validation_error", "Dữ liệu gửi lên không hợp lệ.", request, details=det)

    @app.exception_handler(Exception)
    async def _unhandled(request, exc):
        log.error("lỗi không xử lý", exc_info=exc, extra={"ctx": {"request_id": getattr(request.state, "request_id", None), "path": request.url.path}})
        return _error(500, "internal_error", "Lỗi nội bộ. Hãy gửi kèm request_id khi báo lỗi.", request)

    # ------------------------------------------------------------ phụ thuộc
    def get_service(request: Request) -> LegalQAService:
        svc = request.app.state.service
        if svc is None:
            raise ServiceError("service_unavailable", f"Dịch vụ chưa sẵn sàng: {request.app.state.startup_error or 'đang khởi động'}.", 503)
        return svc

    def require_key(request: Request, x_api_key: Optional[str] = Header(None, alias="X-API-Key")):
        if settings.api_keys and not any(secrets.compare_digest((x_api_key or "").encode(), k.encode()) for k in settings.api_keys):
            raise ServiceError("unauthorized", "Thiếu hoặc sai X-API-Key.", 401)
        request.state.api_key = x_api_key if settings.api_keys else None

    def rate_limit(request: Request):
        ok, retry = limiter.check(_client_id(request, settings, getattr(request.state, "api_key", None)))
        if not ok:
            error = ServiceError("rate_limited", f"Quá nhiều yêu cầu; thử lại sau {retry} giây.", 429)
            error.headers = {"Retry-After": str(retry)}
            raise error

    # ------------------------------------------------------------ vận hành
    @app.get("/", include_in_schema=False)
    def root():
        return {"name": "vn-traffic-rag", "version": __version__, "docs": "/docs", "health": "/health", "disclaimer": DISCLAIMER}

    @app.get("/health", tags=["vận hành"], summary="Liveness: tiến trình còn sống")
    def health():
        return {"status": "ok", "version": __version__}

    @app.get("/ready", tags=["vận hành"], summary="Readiness: dữ liệu và chỉ mục đã nạp xong", responses={503: {"model": ErrorResponse}})
    def ready(request: Request):
        svc = get_service(request)
        return {"status": "ready", "chunks": len(svc.corpus), "retriever": svc.retriever_name, "llm": svc.llm_available}

    @app.get("/info", tags=["vận hành"], summary="Phiên bản, dữ liệu đã nạp, cấu hình truy xuất và LLM")
    def info(svc: LegalQAService = Depends(get_service)):
        return {**svc.info(), "examples": EXAMPLES}

    # ------------------------------------------------------------ nghiệp vụ
    @app.post("/v1/retrieve", response_model=RetrieveResponse, tags=["hỏi đáp"], dependencies=[Depends(require_key), Depends(rate_limit)],
              summary="Tra cứu điều khoản theo thời điểm (không gọi LLM)")
    def retrieve(req: RetrieveRequest, svc: LegalQAService = Depends(get_service)):
        return svc.retrieve(req.question, as_of=req.as_of.isoformat() if req.as_of else None, top_k=req.top_k, include_text=req.include_text)

    @app.post("/v1/ask", response_model=AskResponse, tags=["hỏi đáp"], dependencies=[Depends(require_key), Depends(rate_limit)],
              summary="Trả lời câu hỏi theo thời điểm, kèm nguồn, trích dẫn và cảnh báo hậu kiểm")
    def ask(req: AskRequest, request: Request, svc: LegalQAService = Depends(get_service)):
        res = svc.ask(req.question, as_of=req.as_of.isoformat() if req.as_of else None, top_k=req.top_k, use_llm=req.use_llm, include_text=req.include_text)
        if settings.log_questions:
            log.info("câu hỏi", extra={"ctx": {"request_id": request.state.request_id, "question": res["question"], "as_of": res["as_of"]}})
        return res

    @app.get("/v1/provisions/{chunk_id:path}", response_model=ProvisionResponse, tags=["điều khoản"], dependencies=[Depends(require_key), Depends(rate_limit)],
             summary="Một điều khoản: trạng thái tại as_of và lịch sử sửa đổi")
    def provision(chunk_id: str, as_of: Optional[datetime.date] = Query(None, description="YYYY-MM-DD; mặc định hôm nay"),
                  history: bool = Query(True, description="Kèm các cạnh sửa đổi, mốc áp dụng muộn"), svc: LegalQAService = Depends(get_service)):
        return svc.provision(chunk_id, as_of=as_of.isoformat() if as_of else None, include_history=history)

    return app


app = create_app()
