"""Schema yêu cầu / phản hồi của API (hiển thị trong OpenAPI tại /docs)."""
import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

EXAMPLE_Q = "Xe máy chạy quá tốc độ từ 10 đến 20 km/h bị phạt bao nhiêu?"


class _Question(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000, description="Câu hỏi tiếng Việt về pháp luật giao thông đường bộ.", examples=[EXAMPLE_Q])
    as_of: Optional[datetime.date] = Field(None, description="Ngày tham chiếu (YYYY-MM-DD): chỉ dùng quy định đã có hiệu lực vào ngày này. "
                                           "Bỏ trống: lấy ngày trong câu hỏi, nếu không có thì hôm nay (giờ Việt Nam).", examples=["2026-03-01"])
    include_text: bool = Field(True, description="Trả kèm toàn văn từng nguồn.")

    @field_validator("question")
    @classmethod
    def _strip(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("Câu hỏi không được để trống.")
        return v


class RetrieveRequest(_Question):
    top_k: int = Field(8, ge=1, le=30, description="Số nguồn trả về.")


class AskRequest(_Question):
    top_k: Optional[int] = Field(None, ge=1, le=30, description="Số nguồn đưa vào prompt (mặc định theo cấu hình, 12).")
    use_llm: bool = Field(True, description="False: chỉ tra cứu, không gọi LLM.")


class Source(BaseModel):
    rank: int
    id: str = Field(..., description="Mã chunk: `văn bản|điều|khoản|điểm`.")
    doc: str
    dieu: str
    khoan: Optional[str] = None
    diem: Optional[str] = None
    citation: str = Field(..., description="Cách gọi đầy đủ, vd `điểm m khoản 3 Điều 6 168/2024/NĐ-CP`.")
    breadcrumb: Optional[str] = None
    score: Optional[float] = None
    status: str = Field(..., description="in_force | superseded | repealed | modified | maybe_modified | not_yet_effective | amendment_in_force")
    status_vi: str
    effective_from: Optional[str] = None
    amended_by: list[str] = []
    replaced_by: list[str] = []
    explained_by: list[str] = []
    applies_from: list[dict[str, Any]] = Field([], description="Mốc áp dụng muộn hơn ngày hiệu lực: [{from, ap_dung}].")
    pending_application: list[str] = Field(default_factory=list)
    pulled: bool = Field(False, description="Chunk sửa đổi được kéo thêm vào vì thay thế một chunk gốc trong kết quả.")
    text: Optional[str] = None


class Citation(BaseModel):
    doc: Optional[str] = None
    dieu: str
    khoan: Optional[str] = None
    diem: Optional[str] = None
    label: str
    in_sources: bool = Field(..., description="Trích dẫn có nằm trong các nguồn đã đưa cho mô hình hay không.")
    source_ids: list[str] = []
    status: Optional[str] = None


class GuardrailItem(BaseModel):
    error: str
    message: str
    label: str
    ref: dict[str, Optional[str]]
    applies_from: Optional[list[str]] = None
    amounts: Optional[list[int]] = None


class RetrieveResponse(BaseModel):
    question: str
    as_of: str
    as_of_source: str = Field(..., description="request | question | default_today")
    retriever: str
    top_k: int
    sources: list[Source]
    warnings: list[str] = []
    latency_ms: dict[str, float]
    disclaimer: str


class AskResponse(BaseModel):
    question: str
    as_of: str
    as_of_source: str
    retriever: str
    answer: Optional[str] = None
    refused: Optional[bool] = None
    caveats: list[str] = []
    citations: list[Citation] = []
    sources: list[Source] = []
    guardrail: list[GuardrailItem] = Field([], description="Cảnh báo hậu kiểm: câu trả lời có thể trích điều khoản đã bị thay / chưa hiệu lực.")
    warnings: list[str] = []
    degraded: bool = Field(False, description="True khi LLM không dùng được: chỉ có nguồn tra cứu, không có câu trả lời.")
    llm_error: Optional[str] = None
    model: Optional[str] = None
    usage: dict[str, Any] = {}
    finish_reason: Optional[str] = None
    cached: bool = False
    latency_ms: dict[str, float]
    disclaimer: str


class ProvisionResponse(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    doc: str
    dieu: str
    khoan: Optional[str] = None
    diem: Optional[str] = None
    citation: str
    breadcrumb: Optional[str] = None
    text: str
    as_of: str
    status: str
    status_vi: str
    effective_from: Optional[str] = None
    amended_by: list[str] = []
    replaced_by: list[str] = []
    explained_by: list[str] = []


class ErrorBody(BaseModel):
    code: str
    message: str
    details: Optional[Any] = None


class ErrorResponse(BaseModel):
    error: ErrorBody
    request_id: Optional[str] = None
