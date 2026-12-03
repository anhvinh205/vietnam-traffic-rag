# Kiến trúc

## 1. Từ văn bản pháp luật đến câu trả lời

```mermaid
flowchart LR
  subgraph Offline["Offline (một lần, có kiểm tra)"]
    PDF["PDF / Word<br/>Luật 36, NĐ 168, NĐ 238, Luật 118"] --> PARSE["parse → chunk theo Điều/khoản/điểm<br/>data/processed/*.jsonl"]
    CSV["amendments.csv<br/>(điều/khoản/điểm bị sửa + ngày hiệu lực<br/>+ mốc áp dụng muộn)"] --> GRAPH
    OE["original_effective.csv<br/>(hiệu lực riêng của chunk gốc)"] --> GRAPH
    PARSE --> GRAPH["Đồ thị sửa đổi<br/>chunk sửa đổi → chunk gốc"]
  end
  subgraph Online["Online (mỗi câu hỏi)"]
    Q["Câu hỏi + as_of"] --> RET["Truy xuất<br/>BM25 / dense / hybrid"]
    RET --> TEMP["Lớp temporal<br/>lọc bản sửa đổi chưa hiệu lực<br/>đánh dấu bản gốc bị thay<br/>kéo bản sửa đổi lên trước"]
    GRAPH --> TEMP
    TEMP --> PROMPT["Prompt có trạng thái pháp lý<br/>(compact: rút gọn bản gốc đã bị thay)"]
    PROMPT --> LLM["LLM (Gemini free tier / OpenAI-compat)<br/>JSON: answer, citations, refused, caveats"]
    LLM --> GUARD["Hậu kiểm<br/>trích dẫn ∈ nguồn? lỗi thời gian?"]
    GUARD --> OUT["Câu trả lời + nguồn + cảnh báo"]
  end
```

## 2. Vì sao cần `as_of`

Cùng một câu hỏi có thể có hai đáp án đúng ở hai thời điểm. Ví dụ Điều 42 NĐ 168 (thẩm quyền xử phạt của UBND các cấp) bị Điều 13 NĐ 238 thay thế từ 2026-08-15:

```mermaid
sequenceDiagram
  participant U as Người dùng
  participant S as Dịch vụ
  participant G as Đồ thị sửa đổi
  U->>S: "Chủ tịch UBND cấp xã phạt tối đa bao nhiêu?" as_of=2026-03-01
  S->>G: trạng thái chunk 168|42|1|b tại 2026-03-01
  G-->>S: in_force (NĐ 238 chưa có hiệu lực; bị loại khỏi kết quả)
  S-->>U: dùng điểm b khoản 1 Điều 42 NĐ 168
  U->>S: cùng câu hỏi, as_of=2026-11-22
  S->>G: trạng thái chunk 168|42|1|b tại 2026-11-22
  G-->>S: superseded bởi 238|13 (hiệu lực 2026-08-15)
  S-->>U: kéo Điều 13 NĐ 238 lên trước; bản gốc được rút gọn + gắn cờ
```

Trạng thái của một chunk gốc: `in_force`, `superseded`, `repealed`, `modified`, `not_yet_effective`; chunk sửa đổi: `amendment_in_force`. Mốc **áp dụng muộn** (vd thiết bị ghi hình từ 2028/2029) tách khỏi ngày hiệu lực và được lưu theo từng vị trí (`ap_dung_tu_vi_tri`).

## 3. Triển khai

```mermaid
flowchart LR
  B["Trình duyệt"] -->|8501| UI["ui<br/>Streamlit"]
  UI -->|HTTP, X-API-Key| API["api<br/>FastAPI + uvicorn<br/>BM25 + đồ thị (trong bộ nhớ)"]
  C["Client khác"] -->|8000| API
  API -->|HTTPS| LLM["Gemini API"]
  API --- V[("volume llm_cache")]
  API -. đọc .-> D["data/processed + amendments.csv<br/>(nằm trong image)"]
```

- **Một worker mỗi container**: chỉ mục BM25 (~1,9 nghìn chunk) và bộ đếm giới hạn tốc độ nằm trong bộ nhớ; mở rộng bằng cách chạy thêm bản sao phía sau bộ cân bằng tải (giới hạn tốc độ khi đó tính theo từng bản sao).
- **Không giữ trạng thái người dùng**: API không lưu câu hỏi; log mặc định không ghi nội dung câu hỏi (`LOG_QUESTIONS=false`); cache LLM chỉ lưu khi bật `LLM_CACHE_DIR` (khoá là băm của prompt, nội dung là câu trả lời của mô hình).
- **Hạ cấp có kiểm soát**: LLM lỗi / hết quota / thiếu khoá → `/v1/ask` vẫn trả 200 với `degraded=true` và các nguồn tra cứu, không trả 5xx.
- **Sức khoẻ**: `/health` (liveness, luôn 200 khi tiến trình sống), `/ready` (200 khi đã nạp xong dữ liệu; 503 kèm lý do nếu nạp lỗi).

## 4. Kiểm soát chất lượng

| Lớp | Công cụ | Bắt được gì |
|---|---|---|
| Dữ liệu | `src.ingest.validate_data` | chunk trùng/thiếu trường, vị trí sửa đổi không tồn tại, mốc ngày sai, bộ câu hỏi lệch kho chunk |
| Truy xuất | `src.eval.gate` | suy giảm so với baseline đã lưu (ghép cặp theo câu, khoảng tin cậy) |
| So sánh | `src.eval.compare` | Δ kèm khoảng tin cậy, p-value, MDE; tránh kết luận từ chênh lệch vài câu |
| Sinh | `src/eval/generation.py` + hậu kiểm lúc chạy | trích điều khoản đã bị thay / chưa hiệu lực, số tiền của bản sửa chưa hiệu lực, trích dẫn ngoài ngữ cảnh |
| Mã | `pytest` (≥ 80% độ phủ), `ruff`, `hadolint`, `actionlint` | hồi quy, lỗi cú pháp/import, Dockerfile, workflow |
