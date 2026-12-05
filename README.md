# vn-traffic-rag

**Hỏi đáp pháp luật giao thông đường bộ Việt Nam (RAG): corpus pháp luật có kiểm chứng, bộ đánh giá 76 câu và baseline truy xuất BM25 / Dense / Hybrid.**

> **Giai đoạn hiện tại: dữ liệu → đánh giá → truy xuất.** Dự án đã có corpus được parse có cấu trúc, bộ eval đã duyệt và ba retriever so sánh được với nhau. **Chưa có bước sinh câu trả lời bằng LLM, chưa có API hay giao diện.** Hàm chấm điểm phía câu trả lời đã viết sẵn (`facts_coverage`, tỷ lệ từ chối đúng) nhưng chưa nối vào `src/eval/run.py` vì chưa có generator.

---

## Mục lục

1. [Bài toán và vì sao khó](#1-bài-toán-và-vì-sao-khó)
2. [Kiến trúc tổng quan](#2-kiến-trúc-tổng-quan)
3. [Corpus](#3-corpus)
4. [Cấu trúc thư mục](#4-cấu-trúc-thư-mục)
5. [Cài đặt và chạy (Windows / PowerShell)](#5-cài-đặt-và-chạy-windows--powershell)
6. [Pipeline xử lý dữ liệu](#6-pipeline-xử-lý-dữ-liệu)
7. [Truy xuất](#7-truy-xuất)
8. [Bộ đánh giá](#8-bộ-đánh-giá)
9. [Kết quả](#9-kết-quả)
10. [Quyết định thiết kế và lý do](#10-quyết-định-thiết-kế-và-lý-do)
11. [Giới hạn đã biết](#11-giới-hạn-đã-biết)
12. [Hướng phát triển](#12-hướng-phát-triển)
13. [Miễn trừ trách nhiệm](#13-miễn-trừ-trách-nhiệm)

---

## 1. Bài toán và vì sao khó

Câu hỏi mẫu: *"Ô tô vượt đèn đỏ bị phạt bao nhiêu, có bị trừ điểm bằng lái không?"*

Đây không phải bài toán "chia văn bản thành đoạn 500 token rồi nhúng". Văn bản luật Việt Nam có những đặc điểm làm RAG ngây thơ thất bại:

| Đặc điểm | Hệ quả kỹ thuật | Cách dự án xử lý |
|---|---|---|
| Mức phạt nằm ở **câu dẫn của khoản** ("Phạt tiền từ … đối với người điều khiển xe thực hiện một trong các hành vi sau đây:"), còn hành vi nằm ở các **điểm a), b), c)** | Chunk theo điểm đứng riêng thì mất mức phạt; chunk theo khoản thì quá dài và nhiễu | Chunk mức **điểm**, ghép câu dẫn của khoản và lời dẫn của Điều vào từng chunk |
| Điểm đứng riêng không nói rõ loại xe (ô tô hay xe máy), chỉ tiêu đề Điều mới nói | Truy xuất nhầm giữa Điều 6 (ô tô) và Điều 7 (xe máy) | Thêm *breadcrumb* `văn bản > Điều N. Tiêu đề` vào văn bản được index |
| Một câu hỏi cần **nhiều khoản ở các nơi khác nhau** (hành vi + trừ điểm GPLX + tước GPLX) | Cần nhiều chunk cùng lúc, `hit@k` đơn lẻ không đủ | Có loại câu `multi_provision` và metric `recall@k` |
| **Hiệu lực theo thời gian**: Luật 36/2024 bị Luật 118/2025 sửa; NĐ 168/2024 bị NĐ 238/2026 sửa, nhiều mốc hiệu lực khác nhau | Cùng câu hỏi, đáp án khác nhau trước/sau 15/08/2026 | Mỗi câu eval có `as_of`; có loại câu `temporal` (21 câu); bảng `data/amendments.csv` |
| Văn bản **sửa đổi** chứa đoạn trích dẫn nguyên khoản/điểm của văn bản khác, kể cả tiêu đề "Điều N." của văn bản bị sửa | Parser nhầm đoạn trích dẫn thành Điều thật | Chế độ `--amending`: chỉ nhận Điều 1, 2, 3… liên tiếp |
| Người dùng viết không dấu, viết tắt, tiếng lóng ("18-20 củ", "quên đem bằng") | Lệch từ vựng so với văn phong luật | Chuẩn hoá khẩu ngữ + mở rộng khái niệm pháp lý (mục 7.5) và 14 câu eval `colloquial` |

---

## 2. Kiến trúc tổng quan

```mermaid
flowchart LR
    A["Văn bản gốc<br/>.doc / .docx / PDF Công báo"] --> B["pandoc / LibreOffice / pdftotext"]
    B --> C["clean_text.py<br/>(chỉ với PDF Công báo)"]
    C --> D["parse_law.py<br/>Điều → khoản → điểm"]
    B --> D
    D --> E[("data/processed/*.jsonl<br/>2.059 chunk, 1.892 được index")]
    E --> F["corpus.py<br/>lọc Điều + breadcrumb"]
    F --> G["BM25"]
    F --> H["Dense<br/>multilingual-e5-small"]
    Q["Câu hỏi + as_of"] --> X["query.py<br/>chuẩn hoá + mở rộng"]
    X --> G
    X --> H
    G --> R["RRF (k=60)"]
    H --> R
    R --> T["Top-k chunk"]
    T -.->|"chưa làm"| L["LLM sinh câu trả lời<br/>có trích dẫn"]
    T --> M["eval/run.py<br/>hit@k, recall@k, MRR"]
```

Nguyên tắc xuyên suốt: **mọi tham số ảnh hưởng tới index hoặc truy vấn nằm trong một file duy nhất `configs/baseline.yaml`**, và mỗi lần chạy eval ghi lại cấu hình + sha256 của corpus và bộ câu hỏi.

---

## 3. Corpus

### 3.1 Bốn văn bản

| Văn bản | Vai trò | Nguồn file | Cách lấy text | Số Điều | Số chunk (parse) | Số chunk (index) | Cấp chunk |
|---|---|---|---|---|---|---|---|
| **Luật 36/2024/QH15** — Trật tự, an toàn giao thông đường bộ | Luật gốc | Công báo số 977+978 và 979+980 (PDF **có text layer**) | `pdftotext` → `clean_text.py` | 89 | 790 | 790 | điểm / khoản |
| **NĐ 168/2024/NĐ-CP** — Xử phạt vi phạm hành chính | Nghị định gốc (mức phạt) | **Word .doc** (104 trang) | LibreOffice → `.docx` → `pandoc` | 55 | 1.045 | 1.045 | điểm / khoản |
| **NĐ 238/2026/NĐ-CP** | Sửa đổi NĐ 168 | **Word .doc** | LibreOffice → `.docx` → `pandoc` | 21 | 21 | 21 | **Điều** (`--amending`) |
| **Luật 118/2025/QH15** | Sửa đổi Luật 36 (và 9 luật khác) | **Word .docx** | `pandoc` | 11 | 203 | **36** (chỉ Điều 7 và Điều 11) | điểm / khoản (`--amending`) |
| **Tổng** | | | | | **2.059** | **1.892** | |

Số liệu trên được tính lại từ `data/processed/*.jsonl` và `load_corpus()`; `corpus_sha256` hiện tại bắt đầu bằng `42919afc3569`.

**Vì sao Luật 118 chỉ index Điều 7 và Điều 11?** Luật 118/2025 sửa 10 luật. Chỉ Điều 7 (sửa Luật 36/2024) và Điều 11 (hiệu lực thi hành) thuộc phạm vi. Điều 8 sửa Luật Đường bộ 35/2024 cũng là giao thông nhưng bị loại vì corpus v1 chưa có Luật 35/2024. Khi mở rộng: thêm `"8"` vào `include_dieu` của Luật 118 trong `configs/baseline.yaml`, thêm các dòng Điều 8 vào `data/amendments.csv`, chạy lại `check_amendments`.

**Vì sao dùng bản Word thay vì PDF scan + OCR?** OCR từng đọc sai dấu tiếng Việt và làm mất tiêu đề "Điều" (đọc thành "Diều/Biều/Điêu"). Các bản scan ban đầu của NĐ 168, NĐ 238, Luật 118 đã được **thay hoàn toàn** bằng bản Word; riêng NĐ 168 còn được đối chiếu với bản scan cũ trước khi thay. Script `ocr_normalize.py` và chế độ `--lenient` vẫn còn trong repo nhưng **không dùng cho corpus hiện tại**.

### 3.2 Chất lượng parse (kiểm lại bằng `validate()`)

| Văn bản | Điều thiếu | Chunk < 25 ký tự | Chunk > 2.500 ký tự | Chunk còn chữ "Chương" |
|---|---|---|---|---|
| Luật 36 | 0 | 0 | 0 | 2 |
| NĐ 168 | 0 | 0 | 0 | 20 (đều là tham chiếu chéo, đã kiểm) |
| NĐ 238 | 0 | 0 | **4** (chunk mức Điều, dài theo thiết kế) | 0 |
| Luật 118 | 0 | 3 | 0 | 0 |

Với NĐ 168: 736 khoảng tiền "từ X đến Y" đều có X < Y. Việc chạy lại `parse_law.py` từ `data/interim/*.txt` cho ra file `data/processed/*.jsonl` **giống hệt từng byte** với bản đã có (đã kiểm cho cả 4 văn bản).

### 3.3 Hiệu lực theo thời gian (đọc từ chính văn bản, ghi trong `data/manifest.json`)

| Văn bản | Ban hành / thông qua | Hiệu lực |
|---|---|---|
| Luật 36/2024/QH15 | thông qua 27/06/2024 | 01/01/2025. Khoản 3 Điều 10 ban đầu 01/01/2026, được Luật 118 sửa thành **01/07/2026** |
| NĐ 168/2024/NĐ-CP | ban hành 26/12/2024 | 01/01/2025. Riêng điểm m khoản 3 Điều 6, điểm e khoản 4 Điều 26, điểm b khoản 1 Điều 27: 01/01/2026. Điểm b khoản 1 Điều 32: theo pháp luật bảo vệ môi trường về kiểm định khí thải xe mô tô, xe gắn máy (khoản 2 Điều 53) |
| Luật 118/2025/QH15 | thông qua 10/12/2025 | 01/07/2026. Riêng điểm a khoản 20 Điều 7: 01/01/2026 |
| NĐ 238/2026/NĐ-CP | ban hành 26/06/2026 | **15/08/2026**. Chuyển tiếp: áp dụng nghị định có hiệu lực tại thời điểm thực hiện hành vi. Thiết bị ghi hình người lái xe: 01/01/2028; khoang chở khách: 01/01/2029 |

### 3.4 `data/amendments.csv` (76 dòng)

Bảng thủ công ghi *văn bản nào sửa Điều/khoản/điểm nào của văn bản nào*: 52 dòng NĐ 238 → NĐ 168 và 24 dòng Luật 118 → Luật 36. Cột: `van_ban_sua, dieu_sua, van_ban_bi_sua, dieu, khoan, diem, hanh_dong, hieu_luc_tu, trang_pdf, ghi_chu`. Bảng ban đầu lập từ ảnh trang; `trang_pdf` là số trang trong bản PDF scan ban đầu.

Hai script kiểm tra tự động:

| Script | Việc kiểm | Kết quả hiện tại |
|---|---|---|
| `check_amendments` | 105 mục tiêu bị sửa (Điều/khoản/điểm) đều tồn tại trong văn bản gốc, trừ mục đánh dấu MỚI | **105 đã kiểm, 0 cần xem lại** |
| `check_amendment_sources` | Dòng trong CSV khớp với Điều/khoản sửa đổi tương ứng trong NĐ 238 / Luật 118 | **59 khớp, 10 lệch.** Cả 10 dòng lệch đều là `238/2026/NĐ-CP` Điều 19 (dòng 19.5, 19.7–19.9, 19.12–19.17). Nguyên nhân: Điều 19 dài 2.612 ký tự còn script chỉ tìm trong 400 ký tự đầu; chuỗi "Điều N" tương ứng đều có trong Điều 19 nhưng nằm sau mốc đó. Xem [mục 11](#11-giới-hạn-đã-biết) |

> `amendments.csv` hiện **chỉ dùng để kiểm tra**; retriever chưa đọc nó (xem mục 11).

---

## 4. Cấu trúc thư mục

```text
vn-traffic-rag/
├── configs/
│   └── baseline.yaml            # cấu hình tập trung (corpus, tokenizer, BM25, dense, hybrid, eval)
├── data/
│   ├── manifest.json            # nguồn, ngày hiệu lực, sha256 của file gốc    [commit]
│   ├── amendments.csv           # bảng văn bản nào sửa văn bản nào              [commit]
│   ├── raw/                     # file gốc .doc/.docx/.pdf                       [gitignore]
│   ├── interim/*.txt            # text đã trích xuất / làm sạch                  [gitignore]
│   └── processed/*.jsonl        # chunk đã parse                                 [gitignore]
├── src/
│   ├── config.py                # nạp + kiểm tra cấu hình YAML
│   ├── ingest/
│   │   ├── clean_text.py        # bỏ header/footer/chữ ký số của Công báo
│   │   ├── ocr_normalize.py     # sửa cấu trúc lỗi OCR (không dùng cho corpus hiện tại)
│   │   ├── parse_law.py         # Điều → khoản → điểm → chunk JSONL + validate()
│   │   ├── check_amendments.py  # mục tiêu bị sửa có trong văn bản gốc không
│   │   └── check_amendment_sources.py  # dòng CSV có khớp văn bản sửa đổi không
│   ├── retrieval/
│   │   ├── corpus.py            # nạp chunk, lọc Điều, breadcrumb, corpus_sha256
│   │   ├── tokenize.py          # NFC, số tiền, chuẩn hoá số, tuỳ chọn bỏ dấu / pyvi
│   │   ├── bm25.py              # BM25 Okapi tự cài đặt
│   │   ├── dense.py             # encoder + chỉ mục vector có kiểm tra metadata
│   │   ├── fusion.py            # Reciprocal Rank Fusion
│   │   ├── query.py             # chuẩn hoá tiếng lóng + mở rộng truy vấn
│   │   └── retrievers.py        # BM25Retriever, DenseRetriever, HybridRetriever
│   └── eval/
│       ├── metrics.py           # hit@k, recall@k, MRR, facts, từ chối, distractor
│       ├── check_questions.py   # kiểm tra tính toàn vẹn bộ câu hỏi + rò rỉ dev/test
│       └── run.py               # chạy một retriever, ghi runs/*.json
├── eval/
│   ├── make_questions.py        # NGUỒN của bộ eval (sửa ở đây rồi chạy lại)
│   ├── questions.jsonl          # 76 câu (sinh ra từ make_questions.py)     [commit]
│   └── CHANGELOG.md             # lịch sử phiên bản bộ eval và lý do sửa
├── tests/                       # 37 test (36 chạy mặc định, 1 cần pyvi)
├── runs/                        # kết quả mỗi lần chạy eval                      [gitignore]
└── artifacts/dense/             # vector embedding đã tính (1892×384, float32)   [gitignore]
```

---

## 5. Cài đặt và chạy (Windows / PowerShell)

Phát triển trên Windows, Python 3.11 (đã chạy thử bộ test trên Python 3.12). Repo **không có** `requirements.txt`; các gói cần thiết:

| Mục đích | Gói |
|---|---|
| Cốt lõi (BM25, eval, test) | `pyyaml`, `numpy`, `pytest` |
| Dense retriever (tuỳ chọn) | `sentence-transformers` |
| Tách từ tiếng Việt (tuỳ chọn, chưa đánh giá) | `pyvi` |
| Dựng lại corpus từ file gốc (tuỳ chọn) | LibreOffice (`soffice`), `pandoc`, `pdftotext` (poppler) |

```powershell
git clone <repo-url>
cd vn-traffic-rag
python -m venv .venv
.\.venv\Scripts\Activate.ps1

$env:PYTHONUTF8 = "1"          # tránh lỗi mã hoá tiếng Việt khi in / đọc file trên Windows
pip install pyyaml numpy pytest
pip install sentence-transformers pyvi      # tuỳ chọn
```

### 5.1 Chạy test

```powershell
python -m pytest -q tests
```

Kết quả hiện tại: `36 passed, 1 skipped` (test bị bỏ qua là `test_pyvi_mode_smoke` khi chưa cài `pyvi`). Test **không cần** dữ liệu thật hay tải model: dùng văn bản mẫu tự viết và một encoder giả xác định (`FakeEncoder`, dựa trên crc32).

### 5.2 Kiểm tra dữ liệu và bộ eval

```powershell
python -m src.eval.check_questions
python -m src.ingest.check_amendments 168/2024/NĐ-CP=data\processed\168-2024-nd-cp.jsonl 36/2024/QH15=data\processed\36-2024-qh15.jsonl
python -m src.ingest.check_amendment_sources
```

Kết quả hiện tại: `76 câu … vấn đề: 0`; `đã kiểm tra 105 mục tiêu, cần xem lại 0`; `khớp 59, lệch 10` (xem mục 3.4).

### 5.3 Chạy retriever trên bộ eval

```powershell
python -m src.eval.run --retriever bm25   --split dev
python -m src.eval.run --retriever dense  --split dev    # lần đầu tải model từ HuggingFace, vector lưu ở artifacts\
python -m src.eval.run --retriever hybrid --split dev
```

- Mặc định chỉ chạy tập `dev`. `--split test` **bị khoá**: cần thêm `--allow-test`, và chỉ dùng cho báo cáo cuối.
- Mỗi lần chạy ghi `runs\<thời gian>_<retriever>_<split>.json` (xem [mục 8.6](#86-nội-dung-một-file-run)).
- Nếu đổi corpus, model hoặc prefix, `DenseRetriever` dừng với lỗi *"Chỉ mục vector không khớp cấu hình hiện tại … Hãy build lại"*. Xoá thư mục `artifacts\dense\<tên-model>` rồi chạy lại.

### 5.4 Sinh lại bộ câu hỏi

```powershell
python eval\make_questions.py      # chạy từ thư mục gốc; ghi eval\questions.jsonl
python -m src.eval.check_questions
```

Kết quả sinh ra **giống hệt từng byte** với `eval/questions.jsonl` đang có (chia split dùng seed cố định).

### 5.5 Dựng lại corpus từ file gốc

Repo không chứa văn bản gốc (`data/raw/` bị gitignore). `data/manifest.json` ghi tên file và **sha256** của từng bản gốc để bạn xác nhận đúng phiên bản.

```powershell
$env:PYTHONUTF8 = "1"

# Luật 36/2024 (Công báo PDF có text layer): trích text rồi làm sạch
pdftotext -layout data\raw\36-2024-qh15.pdf       a.txt
pdftotext -layout data\raw\36-2024-qh15_tiep.pdf  b.txt
python src\ingest\clean_text.py data\interim\36-2024-qh15.txt a.txt b.txt
python src\ingest\parse_law.py data\interim\36-2024-qh15.txt "36/2024/QH15" data\processed\36-2024-qh15.jsonl diem

# Văn bản Word: .doc -> .docx -> text thuần
soffice --headless --convert-to docx data\raw\168_2024_NĐ_CP.doc
pandoc 168_2024_NĐ_CP.docx -t plain --wrap=none -o data\interim\168-2024-nd-cp.txt
python src\ingest\parse_law.py data\interim\168-2024-nd-cp.txt "168/2024/NĐ-CP" data\processed\168-2024-nd-cp.jsonl diem

# Văn bản SỬA ĐỔI: bắt buộc --amending
python src\ingest\parse_law.py data\interim\238-2026-nd-cp.txt "238/2026/NĐ-CP" data\processed\238-2026-nd-cp.jsonl dieu --amending
python src\ingest\parse_law.py data\interim\118-2025-qh15.txt "118/2025/QH15" data\processed\118-2025-qh15.jsonl diem --amending

python -m pytest -q tests
```

> `parse_law.py` in ra `validate()` (số Điều, Điều thiếu, chunk ngắn/dài, chunk còn chữ "Chương") ra stderr. **Luật 118 chạy thiếu `--amending` sẽ parse sai** (13 Điều thay vì 11, báo thiếu Điều 12–30 vì nhầm đoạn trích dẫn thành Điều thật).
> Tên tham số `-layout` của `pdftotext` và tên file trung gian ở trên là ví dụ; điều quan trọng là file `interim` cuối cùng khớp với tên trong `configs/baseline.yaml`.

---

## 6. Pipeline xử lý dữ liệu

### 6.1 Làm sạch (`clean_text.py`)
Bỏ các dòng nhiễu của Công báo: header "CÔNG BÁO/Số …", dấu chữ ký số (Người ký, Email, Cơ quan, Thời gian ký), số trang đứng riêng, "(Xem tiếp Công báo …)", tên luật lặp ở đầu mỗi số. Nhiều file đầu vào = nhiều số Công báo của cùng một văn bản. Danh sách `NOISE` là cấu hình theo từng nguồn.

### 6.2 Parse (`parse_law.py`)
Máy trạng thái đọc từng dòng, nhận ra:

| Cấp | Mẫu nhận diện | Ràng buộc |
|---|---|---|
| Điều | `Điều N. Tiêu đề` | Tiêu đề bị ngắt dòng được nối lại |
| Khoản | `N. Nội dung` | **Phải liên tiếp** (n = khoản trước + 1) |
| Điểm | `a) Nội dung` | Theo thứ tự bảng chữ cái pháp luật Việt Nam `a b c d đ e g h i k l m n o p q r s t u v x y` (**bỏ f, j, w, z**) |
| Chương / Mục / chữ ký | `Chương I`, `CHỦ TỊCH QUỐC HỘI`, `TM. CHÍNH PHỦ`… | Đóng Điều hiện tại để tiêu đề chương không rò vào Điều trước |

Ba chế độ:

- **strict** (mặc định): kiểm tra số khoản và chữ điểm liên tiếp, dùng cho text sạch.
- **`--amending`**: chỉ nhận Điều 1, 2, 3… liên tiếp, bỏ qua tiêu đề "Điều N." nằm trong đoạn trích dẫn.
- **`--lenient`**: chịu lỗi OCR (bỏ sót tối đa 2 khoản, nhầm d/đ, i/¡/1, l/1). Chỉ dùng khi buộc phải dùng bản scan.

### 6.3 Chunk
Mỗi chunk là một dòng JSONL: `doc_id, dieu, khoan, diem, breadcrumb, text`.

- `level=diem`: mỗi điểm một chunk = `lời dẫn Điều + câu dẫn khoản + "a)" + nội dung điểm`. Khoản không có điểm → một chunk mức khoản. Điều không có khoản → một chunk mức Điều.
- `level=dieu`: mỗi Điều một chunk (dùng cho văn bản sửa đổi).
- `breadcrumb` = `"<số hiệu> > Điều N. <tiêu đề>"`.
- ID chunk: `"<văn bản>|<điều>|<khoản>|<điểm>"`, ví dụ `168/2024/NĐ-CP|6|3|a`.

Ví dụ nội dung được index cho chunk trên (đã cắt): `168/2024/NĐ-CP > Điều 6. Xử phạt, trừ điểm giấy phép lái xe của người điều khiển xe ô tô … Phạt tiền từ 800.000 đồng đến 1.000.000 đồng đối với người điều khiển xe thực hiện một trong các hành vi vi phạm sau đây: a) Điều khiển xe chạy quá tốc độ quy định từ 05 km/h đến dưới 10 k…`

Độ dài chunk (ký tự, trung vị / lớn nhất): Luật 36: 209 / 711; NĐ 168: 290 / 1.555; NĐ 238: 747 / 3.496; Luật 118 (Điều 7, 11): 350 / 2.444.

---

## 7. Truy xuất

### 7.1 Cấu hình (`configs/baseline.yaml`)

| Nhóm | Tham số | Giá trị hiện tại |
|---|---|---|
| `corpus` | `include_breadcrumb` | `true` |
| `tokenizer` | `mode` / `strip_accents` | `syllable` / `false` |
| `bm25` | `k1`, `b` | `1.5`, `0.75` (mặc định chuẩn, **chưa chỉnh**) |
| `dense` | `model` | `intfloat/multilingual-e5-small` |
| | `query_prefix` / `passage_prefix` | `"query: "` / `"passage: "` |
| | `batch_size` | `32` |
| `query` | `expand` | `true` |
| `hybrid` | `rrf_k`, `depth` | `60`, `50` (xem lưu ý ở mục 9.1) |
| `retrieval` | `top_k` | `50` |
| `eval` | `ks` | `[1, 3, 5, 10, 50]` |

### 7.2 Tokenizer (`tokenize.py`)
1. Chuẩn hoá **Unicode NFC** trước tiên: văn bản Word và người dùng có thể gõ NFC hoặc NFD, cùng chữ nhưng khác chuỗi byte; nếu không chuẩn hoá, BM25 trượt âm thầm.
2. Chữ thường; tuỳ chọn bỏ dấu (`strip_accents`, `đ` → `d`).
3. Tuỳ chọn tách từ ghép bằng `pyvi` (`mode: pyvi`).
4. Regex `\d+(?:[.,]\d+)+|\w+`: số tiền như `18.000.000` hoặc `1,35` giữ nguyên **một token**.
5. Chuẩn hoá số: `05` và `5` là một ("05 mét" trong luật, người dùng gõ "5 mét").

Mặc định tách theo **âm tiết** (`syllable`). Chế độ `pyvi` có trong code nhưng **chưa có lần chạy eval nào dùng**.

### 7.3 BM25 (`bm25.py`)
Tự cài đặt BM25 Okapi: `idf = log(1 + (N − n + 0.5) / (n + 0.5))` (kiểu Lucene, luôn ≥ 0). Mỗi từ truy vấn chỉ tính một lần. Hoà điểm → theo thứ tự chunk, nên kết quả **xác định**. Test `test_bm25_matches_formula` đối chiếu với công thức tính tay.

### 7.4 Dense (`dense.py`) và Hybrid (`fusion.py`)
- **Dense**: `intfloat/multilingual-e5-small` (384 chiều), chuẩn hoá vector nên cosine = tích vô hướng; passage và query được thêm prefix `passage: ` / `query: ` đúng theo yêu cầu của họ model E5. `sentence-transformers` được import muộn để máy chưa cài vẫn chạy được BM25.
- **Chỉ mục vector** lưu `emb.npy` cùng `meta.json` (model, hai prefix, `corpus_sha256`); khi nạp lại, nếu lệch bất kỳ trường nào thì **báo lỗi thay vì trả kết quả sai**.
- **Hybrid**: Reciprocal Rank Fusion, `score(d) = Σ 1 / (k + rank)`, `k = 60`, mỗi retriever lấy `depth` ứng viên. RRF chỉ dùng **thứ hạng**, không cần chuẩn hoá điểm giữa BM25 (không bị chặn trên) và cosine (trong [−1, 1]).

### 7.5 Chuẩn hoá khẩu ngữ và mở rộng truy vấn (`query.py`)
Bật bằng `query.expand: true`; áp dụng cho **cả hai** phía BM25 và dense.

- **Tiền tệ**: `18-20 củ` → `18 đến 20 triệu đồng`; `5 củ` → `5 triệu đồng`; `5 lít/xị` → `5 trăm nghìn đồng`; `500k` → `500 nghìn đồng`.
- **Đại từ / viết tắt**: `tui, tớ` → `người điều khiển`; `ko, k` → `không`; `bn` → `bao nhiêu`; `mng` → `mọi người`; `gplx, bằng lái, bằng xe` → `giấy phép lái xe`; `oto, xe hoi, xe hơi` → `ô tô`.
- **Mở rộng khái niệm pháp lý** (bảy nhóm, có hỗ trợ gõ không dấu): đèn tín hiệu; không mang giấy phép lái xe / tạm giữ phương tiện; xe mô tô, xe máy; chạy quá tốc độ; nồng độ cồn; thay đổi nhận diện biển số; dừng xe, đỗ xe.

Đây là **bộ quy tắc viết tay**, hẹp và chưa được kiểm chứng trên tập test (xem mục 11).

---

## 8. Bộ đánh giá

### 8.1 Thành phần
`eval/questions.jsonl`: **76 câu**, trạng thái `reviewed` cho toàn bộ (v0.3.1, 24/11/2026). Bộ câu hỏi được sinh từ `eval/make_questions.py`; **muốn sửa câu hỏi thì sửa ở đó rồi chạy lại**, không sửa tay file JSONL.

| Loại câu | Số câu | Ý nghĩa |
|---|---|---|
| `lookup` | 6 | Tra cứu mức phạt đơn |
| `rule_lookup` | 9 | Tra quy tắc / điều kiện |
| `multi_provision` | 14 | Hành vi ở một khoản, trừ điểm / tước GPLX ở khoản khác |
| `temporal` | 21 | Đáp án đổi theo `as_of` (trước/sau 01/07/2026, 15/08/2026…) |
| `cross_document` | 3 | Cần cả luật lẫn nghị định |
| `negative_inference` | 2 | Suy luận từ sự vắng mặt của quy định |
| `ambiguous` | 2 | Phải bao quát mọi trường hợp hoặc hỏi lại |
| `out_of_corpus` / `out_of_scope_in_file` / `false_premise` | 3 / 1 / 1 | Phải từ chối hoặc đính chính tiền đề sai |
| `colloquial` | 14 | Câu đời thường do người dùng tự viết (không dấu, lóng, kể chuyện, câu mồi) |

69/76 câu có `gold_refs` (7 câu từ chối / tiền đề sai không có). Phân bố `expected_behavior`: `answer` 67, `refuse_out_of_corpus` 5, `cover_all_cases_or_clarify` 2, `refuse_out_of_scope` 1, `correct_false_premise` 1.

### 8.2 Schema một câu hỏi

```json
{
  "id": "S01", "type": "lookup", "intent_type": "lookup",
  "as_of": "2026-11-22",
  "question": "Người điều khiển xe máy không đội mũ bảo hiểm … bị phạt bao nhiêu?",
  "answer": "Phạt tiền từ 400.000 đồng đến 600.000 đồng (điểm h khoản 2 Điều 7 NĐ 168/2024).",
  "gold_refs": [{"doc": "168/2024/NĐ-CP", "dieu": "7", "khoan": "2", "diem": "h"}],
  "anchors": ["400.000", "600.000", "mũ bảo hiểm"],
  "facts": [["400.000", "400 nghìn", "400 ngàn", "400k"], ["600.000", "600 nghìn", "600 ngàn", "600k"]],
  "expected_behavior": "answer",
  "note": "", "variant_of": null, "noise": [], "distractor_refs": [],
  "source": "assistant_draft", "status": "reviewed", "split": "test"
}
```

- `gold_refs`: chunk đúng. `diem: "*"` nghĩa là *bất kỳ điểm nào của khoản đó* (dùng khi nội dung cần nằm ở câu dẫn vốn đã ghép vào mọi chunk điểm).
- **`anchors` và `facts` là hai thứ khác nhau**: `anchors` là chuỗi **nguyên văn** phải có trong văn bản gold (kiểm bằng `check_questions`); `facts` là kiểm tra **phía câu trả lời**, cho phép cách viết thay thế (`800.000` ~ `800 nghìn`, `01 tháng 7 năm 2026` ~ `01/07/2026`), và câu trả lời mẫu phải thoả chính `facts` của nó. Tách ra vì trước đây 11 fact bắt hệ thống trả lời đúng mà vẫn bị chấm sai.
- `noise` (loại nhiễu), `intent_type`, `variant_of` (diễn đạt lại một câu có sẵn), `distractor_refs` (chunk "mồi": giống từ khoá nhưng ngoài phạm vi, dùng cho câu từ chối).
- Có 9 câu biến thể (`variant_of`), kế thừa split của câu gốc.

### 8.3 Chia dev / test chống rò rỉ
- **Dev 46 câu (40 có gold) / Test 30 câu (29 có gold).**
- Chia theo **thành phần liên thông**: các câu dùng chung chunk gold, hoặc là biến thể của nhau, **luôn nằm cùng một tập**, nên không chunk gold nào nằm ở cả dev lẫn test.
- Ngoại lệ có chủ đích và có liệt kê: các điểm của khoản trừ điểm (Điều 6 khoản 16, Điều 7 khoản 13 NĐ 168) là bảng tra cứu dùng chung của mọi câu `multi_provision` ("hub"). `check_questions` in danh sách hub và **báo lỗi nếu có rò rỉ ngoài danh sách đó**.
- Tìm kiếm cục bộ với seed cố định để test chiếm ~40% và đều theo loại câu.
- **Quy ước**: chỉnh tham số trên `dev`; `test` chỉ chạy để báo cáo cuối.

### 8.4 Kiểm tra tự động (`check_questions`)
Mọi `gold_refs` / `distractor_refs` tồn tại trong corpus; mọi `anchors` có trong văn bản gold; câu trả lời mẫu thoả `facts`; id duy nhất; biến thể cùng split với câu gốc; câu từ chối không có gold; không rò rỉ dev/test. **Giới hạn**: kiểm tra này chỉ bảo đảm số liệu trong đáp án có trong gold, **không bảo đảm lập luận pháp lý đúng**, nên các câu có `note` (suy luận từ sự vắng mặt, cấu trúc hay giả định) cần duyệt tay.

### 8.5 Metric (`src/eval/metrics.py`)

| Metric | Định nghĩa |
|---|---|
| `hit@k` | Có ít nhất một gold nằm trong top-k |
| `recall@k` | Tỷ lệ gold (đã khử trùng lặp) nằm trong top-k |
| `MRR` | Nghịch đảo hạng của gold đầu tiên |
| Mức **chunk** | So cả (văn bản, Điều, khoản, điểm) |
| Mức **Điều** | Chỉ so (văn bản, Điều): cho biết retriever có tìm đúng Điều dù chunk khác độ mịn |
| `facts_coverage`, tỷ lệ từ chối đúng (heuristic regex), `distractor_hits` | **Đã viết, chưa nối vào `run.py`** (chờ có generator) |

Hệ thống phải nhận `as_of` cùng câu hỏi vì nhiều câu có đáp án khác nhau trước/sau 15/08/2026 (hiện baseline nhận nhưng **bỏ qua**).

### 8.6 Nội dung một file run
`runs\<thời gian>_<retriever>_<split>.json` gồm: cấu hình đầy đủ, `questions_sha256`, `corpus_sha256`, `eval_status`, metric tổng và theo loại câu (cả hai mức), hạng tốt nhất của gold từng câu (*reachability*), danh sách câu mà gold không nằm trong top-k, độ trễ (trung vị / p95), thời gian build index, kích thước chỉ mục BM25, top-10 từng câu. Trường `eval_status` ghi rõ số liệu còn tạm thời khi eval chưa được duyệt.

### 8.7 Lịch sử bộ eval (tóm tắt `eval/CHANGELOG.md`)
Bản duyệt bởi một người khác (v0.3) đã phát hiện và sửa các lỗi thật: T18 ghi sai nguồn quy tắc không trừ điểm khi GPLX đang bị tước; T17 không đo được thay đổi vì giới hạn 04 giờ liên tục đã có ở bản gốc; C10 nhầm mốc thiết bị giám sát hành trình; C09 trích sai điều khoản độ tuổi lái xe; nhiều gold thiếu điểm; thẩm quyền xử phạt phải ghi rõ "đối với cá nhân". v0.1 sửa lập luận sai về hiệu lực của Luật 118 (ngày thông qua không quyết định hiệu lực). Mọi thay đổi eval được commit thành phiên bản mới kèm lý do. **Vì split đổi ở v0.3, các file run cũ không còn so sánh được với eval hiện tại.**

---

## 9. Kết quả

Tất cả số liệu dưới đây trên tập **dev**: 46 câu, trong đó **40 câu có gold**; corpus 1.892 chunk; bộ eval `reviewed`; cùng `questions_sha256` / `corpus_sha256` (trừ khi ghi chú). Chưa có lần chạy **test** nào trong `runs/`.

### 9.1 So sánh các retriever (mức chunk)

| Retriever | hit@1 | hit@3 | hit@5 | hit@10 | hit@50 | recall@10 | MRR |
|---|---|---|---|---|---|---|---|
| BM25 (không mở rộng truy vấn) | 0.325 | 0.650 | 0.700 | 0.775 | 0.900 | 0.616 | 0.487 |
| BM25 + mở rộng truy vấn † | 0.300 | 0.675 | 0.775 | 0.900 | 0.950 | 0.679 | 0.512 |
| Dense (e5-small) | **0.425** | 0.625 | 0.750 | 0.875 | 0.950 | **0.636** | 0.570 |
| Hybrid RRF (không mở rộng, depth 50) | 0.400 | 0.675 | 0.825 | 0.850 | 0.925 | 0.631 | 0.562 |
| **Hybrid RRF + mở rộng (depth 100)** | **0.450** | **0.700** | **0.850** | **0.950** | **1.000** | **0.696** | **0.614** |

### 9.2 Cùng bảng ở mức Điều

| Retriever | hit@1 | hit@5 | hit@10 | hit@50 | recall@10 | MRR |
|---|---|---|---|---|---|---|
| BM25 | 0.375 | 0.800 | 0.825 | 0.975 | 0.813 | 0.554 |
| BM25 + mở rộng † | 0.350 | 0.875 | 0.925 | 1.000 | 0.913 | 0.567 |
| Dense | 0.475 | 0.900 | 0.925 | 1.000 | 0.809 | 0.647 |
| Hybrid (không mở rộng) | 0.425 | 0.900 | 0.975 | 0.975 | 0.847 | 0.622 |
| **Hybrid + mở rộng (depth 100)** | **0.500** | **0.950** | **1.000** | **1.000** | **0.884** | **0.680** |

† Dòng này **không có trong `runs/`**: tái chạy khi viết README bằng `run()` với `query.expand` bật, ghi ra thư mục tạm; kết quả xác định nên tái lập được bằng cách đặt `query.expand: true` rồi chạy `--retriever bm25`.
Số liệu BM25 không mở rộng được tái lập **đúng từng chữ số** khi chạy lại trên bộ eval hiện tại (file run BM25 gốc ghi `draft_unreviewed` vì chạy trước khi eval được duyệt xong).

**Chi phí** (đo trong lần chạy, phụ thuộc máy): BM25 build 0,1 giây, chỉ mục 0,83 MB, trễ trung vị ~3 ms; Dense build lần đầu ~147 giây (gồm nạp model và mã hoá 1.892 chunk), vector 1892×384 float32 ≈ 2,9 MB, trễ trung vị ~30 ms/câu; Hybrid ~39–72 ms/câu (hai lần chạy đo ở hai mức `depth`/mở rộng khác nhau).

**Lưu ý tái lập quan trọng**: lần chạy Hybrid tốt nhất dùng `hybrid.depth = 100`, còn `configs/baseline.yaml` hiện ghi `depth: 50`. Để tái lập đúng dòng cuối bảng, đặt `depth: 100`. Ngoài ra lần chạy này đổi **đồng thời hai biến** (bật `query.expand` và tăng `depth` 50 → 100) nên chưa tách được đóng góp riêng của từng thay đổi trong Hybrid; riêng với BM25, mở rộng truy vấn làm hit@10 tăng 0,775 → 0,900 nhưng hit@1 giảm nhẹ.

### 9.3 Theo loại câu (Hybrid + mở rộng, dev, mức chunk)

| Loại | n (có gold) | hit@5 | MRR |
|---|---|---|---|
| `rule_lookup` | 6 | 1.00 | 1.000 |
| `negative_inference` | 1 | 1.00 | 1.000 |
| `cross_document` | 1 | 1.00 | 1.000 |
| `temporal` | 12 | 1.00 | 0.635 |
| `lookup` | 4 | 0.75 | 0.778 |
| `multi_provision` | 8 | 0.75 | 0.358 |
| `colloquial` | 6 | 0.67 | 0.432 |
| `ambiguous` | 2 | 0.50 | 0.183 |

### 9.4 Cách đọc các con số này

1. **Mẫu rất nhỏ.** Chỉ 40 câu có gold: **một câu = 2,5 điểm phần trăm** ở `hit@k`. Chênh lệch kiểu 0,425 so với 0,450 là *một câu*; số liệu ở dòng loại câu còn nhỏ hơn (n = 1–12). Không nên kết luận Dense hơn hay kém Hybrid chỉ từ bảng này.
2. **Xu hướng đủ rõ**: lấy đúng *Điều* trong top-10 gần như luôn được (Hybrid + mở rộng: 40/40), lấy đúng *chunk* trong top-10 là 38/40; nhưng chỉ 18/40 câu có chunk đúng ở **hạng 1**. Nút thắt hiện tại là **độ chính xác ở đầu danh sách** (hướng cho reranker), không phải khả năng tìm thấy.
3. **`multi_provision` yếu nhất** (MRR 0,358): câu hỏi cần chunk ở nhiều khoản khác nhau mà `hit@k` chỉ cần một chunk trúng; `recall@k` nghiêm khắc hơn.
4. **Số liệu dev có xu hướng lạc quan**: bộ quy tắc mở rộng truy vấn viết tay, tham số `depth` và việc chọn cấu hình đều được thực hiện nhìn trên dev. Con số đáng tin để báo cáo cuối là con số trên **test**, chạy **một lần** khi đóng băng cấu hình.
5. **`temporal` hit@5 = 1,0 không có nghĩa hệ thống xử lý đúng hiệu lực**: metric này chỉ đo việc tìm thấy chunk; baseline **bỏ qua `as_of`**.

---

## 10. Quyết định thiết kế và lý do

| Quyết định | Lý do |
|---|---|
| **Tập trung toàn bộ tham số vào `configs/baseline.yaml`**, index lúc build và truy vấn lúc chạy cùng đọc một nguồn | Tránh *train/serve skew* phiên bản truy xuất: nếu index được dựng bằng tokenizer/model/prefix này mà truy vấn dùng cái khác, kết quả sai **mà không báo lỗi**. Đổi một nơi thì cả hai phía đổi theo |
| **Lưu `meta.json` (model, prefix, `corpus_sha256`) cạnh vector và từ chối nạp khi lệch** | Cùng lý do trên, áp dụng cho chỉ mục đã lưu: dừng ngay với thông báo "hãy build lại" thay vì trả kết quả sai |
| **Chunk mức điểm, ghép câu dẫn + breadcrumb** | Mức phạt ở câu dẫn, loại xe ở tiêu đề Điều; điểm đứng riêng không đủ nghĩa |
| **Văn bản sửa đổi chunk mức Điều** | Bên trong có đoạn trích dẫn khoản/điểm của văn bản bị sửa; cắt nhỏ sẽ làm trộn lẫn hai văn bản. Đánh đổi: chunk dài (tới 3.496 ký tự) |
| **Parser strict kiểm tra khoản/điểm liên tiếp**, `--lenient` chỉ cho OCR | Parser dễ dãi che lỗi dữ liệu; strict biến lỗi cấu trúc thành lỗi nhìn thấy được (`validate()`) |
| **Bỏ OCR, dùng bản Word** | OCR làm sai dấu và mất tiêu đề Điều; sai ở tầng dữ liệu thì mọi phép đo phía sau đều vô nghĩa |
| **Chuẩn hoá NFC + giữ nguyên token số tiền + coi `05` = `5`** | Mỗi cái là một lỗi **im lặng**: NFC/NFD khác byte, "18.000.000" bị tách thành ba mảnh, "05 mét" trong luật vs "5 mét" người dùng gõ. Có test riêng cho từng cái |
| **RRF thay vì cộng điểm có trọng số** | BM25 và cosine khác thang đo; RRF chỉ dùng thứ hạng nên không cần chuẩn hoá, và không có trọng số để vô tình "tune" trên dev |
| **Xây eval trước khi chọn phương pháp truy xuất** | Tránh chọn phương pháp rồi viết câu hỏi hợp với nó |
| **Tách `anchors` (nguyên văn) và `facts` (phía câu trả lời)** | Chuỗi nguyên văn trong luật không phải lúc nào cũng là cách một câu trả lời đúng diễn đạt; gộp hai thứ khiến chấm sai hệ thống đúng |
| **Chia split theo thành phần liên thông chunk gold chung** | Chỉ gom theo `variant_of` thì vẫn còn chunk gold nằm ở cả dev lẫn test (đã gặp ở v0.2) |
| **Khoá `--split test` sau `--allow-test`** | Cơ chế kỹ thuật để không vô tình chỉnh tham số trên test |
| **Mỗi file run ghi sha256 của eval + corpus + cấu hình đầy đủ** | Nhìn một file run biết ngay nó có so sánh được với file khác hay không |
| **`data/raw`, `interim`, `processed`, `runs`, `artifacts` bị gitignore; commit `manifest.json` (sha256), `amendments.csv`, `eval/questions.jsonl`** | Không đưa văn bản gốc và artifact sinh ra vào git; các file *quyết định kết quả* và tự kiểm chứng được thì giữ lại. Dữ liệu dựng lại được và xác minh được qua sha256 |
| **`.gitattributes`: `* text=auto eol=lf`** | Phát triển trên Windows nhưng giữ LF để hash/diff ổn định giữa các máy |
| **Không chỉnh `k1`/`b`, chunking, trọng số hybrid trước khi eval được duyệt** | Quy ước chống tự lừa mình: tham số chỉnh trên eval chưa duyệt là chỉnh theo lỗi của chính eval |

---

## 11. Giới hạn đã biết

1. **Chưa có bước sinh câu trả lời.** Dự án mới dừng ở truy xuất; metric phía câu trả lời chưa nối vào `run.py`.
2. **Chưa lọc theo hiệu lực.** `as_of` được nhận nhưng bỏ qua; `data/amendments.csv` chưa được retriever dùng. Với câu `temporal`, hệ thống có thể trả chunk của văn bản đã bị sửa mà không biết.
3. **Tập test chưa được chạy**; số liệu dev có khả năng lạc quan (mục 9.4).
4. **Mẫu eval nhỏ** (40 câu có gold trên dev, 29 trên test).
5. **Mở rộng truy vấn là bộ quy tắc viết tay**, chỉ phủ bảy nhóm chủ đề; không tổng quát hoá cho vi phạm ngoài danh sách đó.
6. **Truy vấn gõ không dấu**: `strip_accents` có sẵn nhưng **chưa đánh giá**; một phần việc xử lý không dấu hiện nằm ở quy tắc mở rộng.
7. **`pyvi` chưa được đánh giá**; mọi kết quả dùng tokenizer âm tiết.
8. **Corpus chưa có Luật Đường bộ 35/2024**; Điều 8 của Luật 118 bị loại.
9. **Điều 19 NĐ 238** được tách thành 17 dòng trong `amendments.csv` (loại hành động + Điều bị ảnh hưởng); cột khoản/điểm **chưa bóc tách**.
10. **`check_amendment_sources` báo 10 dòng lệch** (tất cả thuộc Điều 19 NĐ 238) do cửa sổ tìm kiếm 400 ký tự. Đây là điểm yếu của script chứ không phải của dữ liệu, nhưng cần sửa (ví dụ quét theo từng khoản của Điều 19) trước khi tin vào con số "0 lệch". Phiên bản README trước ghi "57 khớp, 0 lệch", không còn đúng với dữ liệu và script hiện tại.
11. **`configs/baseline.yaml` (`depth: 50`) chưa khớp lần chạy Hybrid tốt nhất (`depth: 100`)**; cần đặt lại cho nhất quán.
12. **Heuristic nhận diện từ chối** (regex) chỉ để chấm nhanh; cần LLM-judge hoặc người duyệt.
13. **Cần duyệt tay** cột `ghi_chu` của `amendments.csv`, 17 dòng Điều 19 NĐ 238, và 20–30 chunk ngẫu nhiên của mỗi văn bản đối chiếu bản gốc (đặc biệt NĐ 168: Điều 6, 7, 20, 21).
14. Chưa có `requirements.txt`; chưa có CI.

---

## 12. Hướng phát triển

*Đề xuất, sắp theo mức độ ưu tiên; chưa triển khai.*

1. Đồng bộ `baseline.yaml` với lần chạy tốt nhất; tách ablation `expand` và `depth`; sửa `check_amendment_sources`.
2. Dùng `as_of` + `amendments.csv` để **lọc / hợp nhất theo hiệu lực** (đo bằng nhóm `temporal`).
3. **Reranker** cross-encoder để cải thiện hit@1 / MRR (nút thắt chính ở mục 9.4).
4. **Generator** có trích dẫn (Điều/khoản/điểm) và quy tắc từ chối; nối `facts_coverage`, tỷ lệ từ chối, `distractor_hits` vào `run.py`.
5. Đánh giá `pyvi`, truy vấn không dấu, và chỉnh `k1`/`b` (trên dev, sau khi đã đóng băng quy trình).
6. Bổ sung Luật Đường bộ 35/2024 và Điều 8 Luật 118.
7. Chạy `--split test --allow-test` **một lần** để có con số báo cáo cuối.
8. Thêm `requirements.txt`, CI chạy `pytest` và các script kiểm tra.

---

## 13. Miễn trừ trách nhiệm

Đây là dự án kỹ thuật phục vụ nghiên cứu và học tập, **không phải tư vấn pháp lý**. Corpus phản ánh bốn văn bản tại thời điểm thu thập và có thể không còn đầy đủ hoặc đúng với quy định hiện hành. Khi cần áp dụng, hãy đối chiếu văn bản chính thức hoặc hỏi người có chuyên môn.
