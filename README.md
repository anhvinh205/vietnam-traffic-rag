# vn-traffic-rag — hỏi đáp pháp luật giao thông theo thời điểm

> ⚠️ Thông tin tham khảo do hệ thống tự động tạo từ các văn bản pháp luật đã nạp; **không phải tư vấn pháp lý**. Hãy đối chiếu văn bản chính thức và hỏi cơ quan có thẩm quyền hoặc luật sư trước khi áp dụng.

## Tổng quan
Hệ thống RAG hỏi đáp **pháp luật giao thông đường bộ Việt Nam theo thời điểm**, trên 4 văn bản (1.892 chunk): Luật 36/2024/QH15 (790), NĐ 168/2024/NĐ-CP (1.045), Luật 118/2025/QH15 (36, gồm Điều 7 và Điều 11) và NĐ 238/2026/NĐ-CP (21).
Pháp luật liên tục được sửa, nên cùng một câu hỏi có đáp án khác nhau ở các ngày khác nhau. Điểm khác biệt của dự án:

- **Truy xuất theo thời điểm (`as_of`)**: đồ thị sửa đổi dựng từ `data/amendments.csv` và `data/original_effective.csv` (91 cạnh, 8 vị trí áp dụng muộn); chỉ dùng bản sửa đổi đã có hiệu lực vào ngày đó, đánh dấu điều khoản gốc đã bị thay, kéo bản sửa đổi lên trước; xử lý cả hiệu lực riêng của chính điều khoản và các mốc **áp dụng muộn** (2028, 2029).
- **Hậu kiểm câu trả lời** bằng cùng bộ kiểm tra lỗi thời gian dùng khi đánh giá: câu trả lời có trích điều khoản đã bị thay / chưa hiệu lực / số tiền của bản sửa chưa hiệu lực hay không.
- **Đánh giá có khoảng tin cậy** (`src/eval/compare.py`): so sánh ghép cặp theo câu trên bộ 76 câu (`eval/questions.jsonl`: 46 dev / 30 test, trong đó 40 dev và 29 test có `gold_refs`), bootstrap + kiểm định chính xác + hiệu chỉnh đa so sánh, đã kiểm chứng bằng mô phỏng; kèm cổng CI chống suy giảm chất lượng.
- **Đưa vào vận hành được**: FastAPI, giao diện Streamlit, Docker (image `api` nhẹ dùng BM25 không cần torch), CI (lint, test, dữ liệu, cổng chất lượng, smoke test Docker).

## Đọc mã nguồn

Bắt đầu từ [các endpoint FastAPI](src/api/main.py), sau đó theo `LegalQAService.ask` trong [lớp dịch vụ](src/service/core.py) để thấy cách một câu hỏi đi từ truy xuất đến câu trả lời.

| Khi cần tìm | Mở ở đâu |
|---|---|
| Giao diện và cách gọi backend | [Streamlit](app/streamlit_app.py) và [client](src/ui/client.py) |
| Xếp hạng điều khoản và xử lý ngày hiệu lực | [Các retriever](src/retrieval/retrievers.py) và [đồ thị sửa đổi](src/retrieval/amendments.py) |
| Prompt, lời gọi mô hình và cache | [src/generation/](src/generation/) |
| Đọc văn bản gốc và tạo kho điều khoản | [src/ingest/](src/ingest/) và [data/](data/) |
| Chấm kết quả, kiểm tra trích dẫn | [Bộ chấm](src/eval/generation.py) và [bộ đọc trích dẫn](src/eval/citations.py) |
| Câu hỏi mẫu, baseline và báo cáo | [eval/](eval/), `runs/` (tạo khi chạy, gitignore) và [reports/](reports/) |
| Cấu hình, phụ thuộc và kiểm thử | [configs/](configs/), [requirements/](requirements/) và [tests/](tests/) |

Xem [sơ đồ kiến trúc](docs/architecture.md) để theo dõi luồng xử lý, hoặc [hướng dẫn kỹ thuật](docs/technical-guide.md) để dựng dữ liệu và chạy đánh giá.

## Kết quả (Điều MRR, có khoảng tin cậy 95%)
Hiệu của lớp `temporal` so với retriever gốc, ghép cặp theo câu (metric chính chọn trước: Điều MRR, p gốc; báo cáo đầy đủ trong `reports/`):

| Retriever | dev (40 câu) | test (29 câu) |
|---|---|---|
| bm25 → bm25+temporal | 0.567 → 0.652 (Δ +0.085, CI [+0.020; +0.168], p=0.031; tốt hơn) | 0.684 → 0.716 (Δ +0.032, CI [-0.007; +0.083], p=0.188; chưa phân biệt được) |
| dense → dense+temporal | 0.647 → 0.767 (Δ +0.119, CI [+0.047; +0.205], p=0.002; tốt hơn) | 0.563 → 0.635 (Δ +0.072, CI [+0.004; +0.163], p=0.062; xu hướng tốt hơn) |
| hybrid → hybrid+temporal | 0.680 → 0.760 (Δ +0.080, CI [+0.018; +0.154], p=0.020; tốt hơn) | 0.656 → 0.705 (Δ +0.049, CI [-0.003; +0.133], p=0.250; chưa phân biệt được) |

Đọc kết quả: trên **dev** cả ba retriever cải thiện có ý nghĩa thống kê ở metric chính. Trên **test** (29 câu) cả ba Δ vẫn dương nhưng chỉ dense đạt mức xu hướng, còn lại khoảng tin cậy chứa 0: với 29 câu, mức hiệu nhỏ nhất phát hiện được (MDE80) lớn hơn hoặc xấp xỉ các Δ quan sát, nên **chưa đủ bằng chứng trên test**, không phải bằng chứng là không có tác dụng. Tập test đã được dùng cho truy xuất nên chỉ là kiểm tra phụ.
Phần sinh câu trả lời mới được kiểm tra bằng đáp án mẫu và dữ liệu tổng hợp (xem [hướng dẫn kỹ thuật](docs/technical-guide.md)); **chưa có lần chạy sinh thật nào với LLM**, nên chưa có số liệu sinh để báo cáo.

## Bắt đầu nhanh

### Chạy cục bộ

Khuyến nghị **Python 3.12** (trùng với `Dockerfile` và bộ phiên bản đã ghim trong `requirements/constraints.txt`). Trên Windows, chạy từ thư mục gốc của dự án và bật `PYTHONUTF8=1` để `pip` và các script đọc đúng UTF-8:

```powershell
$env:PYTHONUTF8 = "1"
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -c requirements/constraints.txt -r requirements/dev.txt
.\.venv\Scripts\python -m uvicorn src.api.main:app --port 8000 --no-proxy-headers
```

*(Nếu dùng Python 3.11, cài không kèm `-c requirements/constraints.txt`: `pip install -r requirements/dev.txt`.)* Lệnh cuối mở API tại `http://localhost:8000/docs`.

Để mở giao diện, chạy `.\.venv\Scripts\python -m streamlit run app/streamlit_app.py` trong cửa sổ thứ hai. Đặt `$env:API_URL = "http://localhost:8000"` trong cửa sổ đó nếu muốn giao diện gọi API vừa khởi động (không đặt thì giao diện tự chạy dịch vụ ngay trong tiến trình).

Trên Linux hoặc macOS với Make (Python 3.12):

```bash
python -m venv .venv && source .venv/bin/activate        # Windows CMD: .venv\Scripts\activate
make install-dev                                          # hoặc: pip install -c requirements/constraints.txt -r requirements/dev.txt
make test                                                 # chạy bộ kiểm thử cục bộ
export GEMINI_API_KEY=...                                 # tuỳ chọn; không có thì chỉ tra cứu
make api                                                  # http://localhost:8000/docs
make ui                                                   # http://localhost:8501 (không đặt API_URL: chạy dịch vụ ngay trong tiến trình)
```

### Kiểm tra, đánh giá và chạy sinh (CLI)

Chạy trong `.venv` đã cài `requirements/dev.txt` (tránh lẫn gói cũ trên Python toàn cục):

```bash
ruff check .                                              # kiểm tra lint
python -m pytest --cov=src --cov-fail-under=80            # bộ test + độ phủ >= 80%
python -m src.ingest.validate_data                        # kiểm tra dữ liệu & đồ thị sửa đổi
python -m src.eval.gate --retriever bm25 --split dev      # cổng chống suy giảm retrieval
python -m src.eval.run --retriever bm25 --split dev --temporal
python -m src.generation.run --retriever bm25 --temporal --split dev --dry-run --limit 3
python -m src.eval.generation --split dev --oracle        # kiểm tra bộ chấm bằng đáp án mẫu
```

- *Ghi chú test:* `tests/test_ui.py` cần `starlette>=0.40` (đã ghim trong `requirements/dev.txt` và `constraints.txt`) để không lỗi `DEFAULT_EXCLUDED_CONTENT_TYPES` với `streamlit`. Hai test tuỳ chọn tự skip nếu thiếu điều kiện: `test_pyvi_mode_smoke` (cần `pip install pyvi`) và test đối chiếu file run thật trong `tests/test_compare.py` (cần có file `hybrid+temporal_dev` trong `runs/`).
- *Ghi chú `src.generation.run`:* đọc `generation.model` từ `configs/baseline.yaml` thay vì biến môi trường `GENERATION_MODEL`; dùng `--retriever hybrid` nếu đã cài thêm `requirements/dense.txt`.

### Docker
```bash
cp .env.example .env                                      # Windows CMD: copy .env.example .env — điền GEMINI_API_KEY (tuỳ chọn), API_KEYS (nên bật khi mở ra ngoài)
docker compose up -d --build --wait                       # api :8000 + ui :8501 (chờ healthy)
docker compose --profile hybrid up --build api-hybrid     # retriever hybrid (nặng: torch CPU + tải model lần đầu), cổng 8001
docker compose down                                       # dừng container (giữ volume cache; thêm -v để xoá cache)
```
Image `api` chỉ cần numpy + pyyaml + FastAPI (retriever BM25); `api-hybrid` thêm sentence-transformers. Container chạy bằng người dùng không phải root (UID 10001), hệ thống tệp chỉ đọc, bỏ mọi capability; cache LLM nằm trong volume `llm_cache`.

### Cấu hình (biến môi trường; xem `.env.example`)
| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `GEMINI_API_KEY` | trống | Không có khoá: chế độ chỉ tra cứu (`/v1/ask` trả `degraded=true` cùng các nguồn) |
| `GENERATION_PROVIDER` / `MODEL` / `BASE_URL` | gemini / gemini-2.5-flash / trống | `openai_compat` dùng cho Groq, OpenRouter, Ollama (`GENERATION_MODEL` trong `.env` ghi đè `configs/baseline.yaml` khi chạy API/UI) |
| `RETRIEVER` | `bm25` | `bm25` \| `hybrid` \| `dense` (cần sentence-transformers; thiếu thì tự lùi về bm25 và ghi vào `/info.startup_warnings`) |
| `API_KEYS` | trống | Danh sách khoá phân tách bằng dấu phẩy: bật yêu cầu header `X-API-Key` cho `/v1/*` |
| `RATE_LIMIT_PER_MINUTE` | 30 | Hạn mức chung cho các endpoint `/v1/*` theo khóa đã xác thực hoặc IP, tính theo tiến trình. Giá trị 0 tắt giới hạn. |
| `LLM_DELAY_S`, `LLM_CACHE_DIR` | 4, trống | Giãn cách lời gọi LLM (free-tier); thư mục cache phản hồi |
| `CORS_ORIGINS` | trống | Danh sách origin được phép dùng API từ trình duyệt |
| `TRUST_PROXY`, `TRUSTED_PROXIES` | false, trống | Chỉ đọc chuỗi IP qua các proxy có IP hoặc CIDR trong danh sách. Chạy Uvicorn với `--no-proxy-headers` để ứng dụng kiểm tra được địa chỉ peer gốc. Compose đã đặt cờ này. |
| `LLM_MAX_CONCURRENT` | 4 | Số yêu cầu LLM đồng thời mỗi tiến trình. Khi đầy, API trả nguồn tra cứu và báo LLM đang bận. |
| `LOG_LEVEL`, `LOG_FORMAT`, `LOG_QUESTIONS` | INFO, json, false | Log JSON một dòng mỗi yêu cầu; **không ghi nội dung câu hỏi** trừ khi bật |

> **Lưu ý khi dùng Gemini API key mới:** nếu `gemini-2.5-flash` trả về HTTP 404 (`no longer available to new users`), hãy đặt `GENERATION_MODEL=gemini-3.5-flash-lite` (hoặc một model hỗ trợ `generateContent` từ `/v1beta/models`) trong `.env`, và cập nhật `generation.model` trong [configs/baseline.yaml](configs/baseline.yaml) nếu chạy `src.generation.run`.

### Bảo mật khi chạy và đưa lên GitHub
- **Không commit khoá bí mật:** đặt API key trong `.env` hoặc biến môi trường shell; `.env` và `.env.*` đã nằm trong `.gitignore` (chỉ giữ `.env.example`). Luôn kiểm tra `git status` trước khi `git add`/`git push`.
- **Bảo vệ API khi mở ra ngoài:** đặt `API_KEYS` (và `UI_API_KEY` nếu UI gọi qua HTTP), giới hạn `CORS_ORIGINS`, giữ `LOG_QUESTIONS=false`, và chỉ bật `TRUST_PROXY=true` khi đứng sau proxy tin cậy đã liệt kê trong `TRUSTED_PROXIES`.

## API
Tài liệu tương tác tại `/docs` (OpenAPI). Mọi lỗi dùng cùng một phong bì `{"error": {"code", "message", "details?"}, "request_id"}`.

| Endpoint | Mô tả |
|---|---|
| `GET /health`, `GET /ready` | Liveness / readiness (503 kèm lý do nếu nạp dữ liệu lỗi) |
| `GET /info` | Phiên bản, `corpus_sha256`, số chunk, số cạnh sửa đổi, trạng thái LLM, ví dụ |
| `POST /v1/retrieve` | Tra cứu điều khoản theo thời điểm (không gọi LLM) |
| `POST /v1/ask` | Trả lời, kèm nguồn, trích dẫn (có đánh dấu nằm trong nguồn hay không), cảnh báo hậu kiểm; LLM lỗi thì `degraded=true`, không trả 5xx |
| `GET /v1/provisions/{chunk_id}?as_of=` | Một điều khoản: trạng thái tại `as_of`, lịch sử sửa đổi, mốc áp dụng muộn |

```bash
curl -s localhost:8000/v1/retrieve -H 'Content-Type: application/json' \
  -d '{"question":"Chủ tịch Ủy ban nhân dân cấp xã có quyền phạt tiền đến bao nhiêu?","as_of":"2026-03-01","top_k":5,"include_text":false}' | jq '.sources[] | {citation, status}'
# đổi as_of thành 2026-11-22: điểm b khoản 1 Điều 42 NĐ 168 chuyển thành "superseded" và Điều 13 NĐ 238 xuất hiện ở đầu danh sách
curl -s localhost:8000/v1/ask -H 'Content-Type: application/json' -H 'X-API-Key: ...' \
  -d '{"question":"Ngày 01/03/2026 phạt xe máy vượt đèn đỏ bao nhiêu?"}' | jq '{as_of, answer, guardrail, degraded}'
```
Ngày tham chiếu lấy theo thứ tự: tham số `as_of`, ngày có trong câu hỏi (vd "ngày 01/03/2026"), hôm nay theo giờ Việt Nam; phản hồi nêu rõ nguồn gốc (`as_of_source`).

## Giao diện Streamlit (`app/streamlit_app.py`)

Ở chế độ in-process, các phiên ẩn danh chia sẻ hạn mức để bảo vệ quota khi mở phiên mới. Khi Streamlit xác thực OIDC, hạn mức tách theo người dùng. Ở chế độ HTTP, đặt một khóa riêng của UI trong cả `API_KEYS` và `UI_API_KEY` để API nhận định danh người dùng đã xác thực từ UI. Giữ khóa này trên máy chủ.
Ba tab: **Hỏi đáp** (câu trả lời, trích dẫn, nguồn có nhãn trạng thái), **So sánh theo thời điểm** (cùng câu hỏi ở hai ngày: điều khoản nào đổi trạng thái, xuất hiện hay biến mất), **Điều khoản & lịch sử** (bảng các cạnh sửa đổi, mốc áp dụng muộn). Có `API_URL` thì gọi API qua HTTP (kiến trúc 2 container); không có thì chạy dịch vụ ngay trong tiến trình (một container, hoặc Streamlit Community Cloud: đặt `GEMINI_API_KEY` trong Secrets).

## CI/CD (`.github/workflows/`)
| Job | Kiểm tra |
|---|---|
| `lint` | `ruff`, `hadolint` |
| `test` | `pytest` trên Python 3.11 và 3.12, độ phủ ≥ 80%; 3.12 dùng đúng phiên bản trong `requirements/constraints.txt` |
| `data` | `python -m src.ingest.validate_data` (kho chunk, bảng sửa đổi, đồ thị, bộ câu hỏi) và `python -m src.eval.gate` (BM25 + temporal trên dev so với `eval/baselines/`) |
| `docker` | `docker compose up --wait`, rồi kiểm tra bằng `curl`/`jq`: cùng câu hỏi tại hai ngày cho kết quả khác nhau đúng như kỳ vọng, giao diện lên |
| `docker.yml` | Gắn tag `v*` thì build và đẩy image `api`, `ui` lên GHCR |

Khi thay đổi truy xuất có chủ đích (làm cổng đỏ vì metric đổi): chạy `python -m src.eval.gate --retriever bm25 --split dev --update-baseline`, commit baseline mới cùng lý do (theo quy ước eval của dự án).

## Dữ liệu
Quyết định: **`data/processed/*.jsonl` (kho chunk đã parse, 1,4 MB, văn bản pháp luật công khai) được theo dõi trong git**, cùng `manifest.json`, `amendments.csv`, `original_effective.csv`, `eval/questions.jsonl` và `eval/baselines/`. Lý do: Docker, CI và Streamlit Community Cloud chỉ có bản clone, không có PDF gốc. `data/raw` và `data/interim` vẫn bị bỏ qua. Nếu bạn muốn giữ `data/processed` ngoài git, CI vẫn chạy (các job `data` và `docker` tự bỏ qua, các test cần dữ liệu được đánh dấu skip) nhưng Docker build phải chạy trên máy đã có dữ liệu.
Toàn vẹn: `python -m src.ingest.validate_data`; mã băm kho chunk (`corpus_sha256`, hiện `42919afc3569…`) hiện ở `/info` và trong mọi file run, nên có thể kiểm tra API đang chạy đúng dữ liệu đã dùng khi đánh giá.

## Hạn chế và lưu ý
- Chỉ gồm 4 văn bản; thay đổi pháp luật ban hành sau khi nạp dữ liệu không được phản ánh. Không thay thế tư vấn pháp lý.
- Chất lượng truy xuất ở mức baseline (BM25 là retriever mặc định của image); hybrid tốt hơn nhưng nặng.
- Chưa chạy sinh thật với LLM; hành vi API Gemini (`thinkingBudget`, `finishReason`) cần xác minh bằng một lần gọi thử. LLM không tất định.
- Image `api` và `ui` được kiểm tra build + smoke test bằng Docker Compose trong CI (`.github/workflows/ci.yml`); image `api-hybrid` không build trong CI mặc định do kéo PyTorch và model nặng.
- Giới hạn tốc độ và chỉ mục nằm trong bộ nhớ từng tiến trình (một worker mỗi container). Không bật `API_KEYS` thì API mở: chỉ nên làm vậy khi chạy cục bộ.
- Mẫu đánh giá nhỏ (dev 40, test 29 câu): đọc khoảng tin cậy, không đọc điểm số đơn lẻ.
