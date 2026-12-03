"""Cấu hình API từ biến môi trường (không dùng thư viện ngoài)."""
import ipaddress
import os
from dataclasses import dataclass, field


def _bool(v, default=False):
    if v is None:
        return default
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def _list(v):
    return [x.strip() for x in (v or "").split(",") if x.strip()]


@dataclass(frozen=True)
class Settings:
    api_keys: tuple = ()                 # API_KEYS="k1,k2": rỗng = không yêu cầu khoá (chỉ nên dùng khi chạy cục bộ)
    rate_limit_per_minute: int = 30      # RATE_LIMIT_PER_MINUTE, áp chung cho /v1/*; 0 = tắt. Bộ đếm nằm trong bộ nhớ của từng tiến trình
    cors_origins: tuple = ()             # CORS_ORIGINS="https://a.com,https://b.com"
    trust_proxy: bool = False            # TRUST_PROXY: lấy IP khách từ X-Forwarded-For (chỉ bật khi đứng sau reverse proxy tin cậy)
    ui_api_key: str = field(default="", repr=False)
    trusted_proxies: tuple = ()
    log_level: str = "INFO"              # LOG_LEVEL
    log_format: str = "json"             # LOG_FORMAT=json|text
    log_questions: bool = False          # LOG_QUESTIONS: mặc định KHÔNG ghi nội dung câu hỏi (riêng tư)
    extra: dict = field(default_factory=dict)

    @classmethod
    def from_env(cls, env=None):
        e = os.environ if env is None else env
        try:
            rl = int(e.get("RATE_LIMIT_PER_MINUTE", "30"))
        except ValueError:
            rl = 30
        return cls(api_keys=tuple(_list(e.get("API_KEYS"))), rate_limit_per_minute=max(rl, 0), cors_origins=tuple(_list(e.get("CORS_ORIGINS"))),
                   ui_api_key=e.get("UI_API_KEY", ""), trusted_proxies=tuple(ipaddress.ip_network(x, strict=False) for x in _list(e.get("TRUSTED_PROXIES"))),
                   trust_proxy=_bool(e.get("TRUST_PROXY")), log_level=e.get("LOG_LEVEL", "INFO").upper(),
                   log_format=e.get("LOG_FORMAT", "json").lower(), log_questions=_bool(e.get("LOG_QUESTIONS")))
