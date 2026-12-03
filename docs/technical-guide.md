# Dữ liệu, truy xuất và đánh giá

Các lệnh trong tài liệu này chạy từ thư mục gốc của dự án.

## Trạng thái từng văn bản (xem data/manifest.json)
| Văn bản | Nguồn file | Cách lấy text | Điều | Chunk | Tin cậy |
|---|---|---|---|---|---|
| Luật 36/2024/QH15 | Công báo 977+978, 979+980 (có text layer) | pdftotext | 89 (đủ) | 790 | Cao |
| NĐ 168/2024/NĐ-CP | **Word .doc** (104 trang) | LibreOffice -> .docx -> pandoc | 55 (đủ) | 1045 | **Cao** (đã thay bản OCR) |
| NĐ 238/2026/NĐ-CP | **Word .doc** | LibreOffice -> .docx -> pandoc | 21 (đủ) | 21 (mức Điều, `--amending`) | **Cao** |
| Luật 118/2025/QH15 | **Word .docx** | pandoc | 11 (đủ; Điều 7 có đủ 23 khoản) | 203 | **Cao** |

## Chất lượng bản NĐ 168 (.doc)
- 55 Điều, 1045 chunk, không có chunk dài bất thường; 736 khoảng tiền 'từ X đến Y' đều X < Y.
- 20 chunk chứa chữ 'Chương' đều là tham chiếu chéo (đã kiểm).
- amendments.csv: `python -m src.ingest.check_amendments ...` kiểm 105 mục tiêu bị sửa đều có trong văn bản gốc.

## Đối chiếu bảng sửa đổi
- `python -m src.ingest.check_amendments ...`: 105 mục tiêu bị sửa đều tồn tại trong Luật 36 / NĐ 168 gốc (0 lỗi).
- `python -m src.ingest.check_amendment_sources`: 57 dòng khớp với Điều/khoản sửa đổi trong NĐ 238 và Luật 118 (0 lệch).
- Điều 19 NĐ 238 đã tách thành 17 dòng; vị trí (điều/khoản/điểm) được bóc tách tự động từ chính văn bản bằng `python -m src.ingest.refine_article19 [--write]` và ghi vào cột `dieu` theo quy ước "6 k2 đ.a; 7 k1 đ.e; 55". Script đối chiếu tập Điều với CSV, hành động với động từ của văn bản, và từng vị trí với NĐ 168 gốc; có lệch thì không ghi.
- Văn bản sửa đổi dùng `--amending` (chỉ nhận Điều 1,2,3... liên tiếp) vì đoạn trích dẫn bên trong chứa tiêu đề Điều của văn bản khác.

## Phạm vi Luật 118/2025 trong corpus v1
- Giữ Điều 7 (sửa Luật 36/2024) và Điều 11 (hiệu lực). Điều 8 sửa Luật Đường bộ 35/2024 cũng là giao thông nhưng bị loại vì corpus v1 chưa có Luật 35/2024.
- Khi mở rộng sang Luật Đường bộ (đợt 2): thêm "8" vào `include_dieu` của Luật 118 trong `configs/baseline.yaml`, thêm các dòng Điều 8 vào `data/amendments.csv` và chạy lại `check_amendments`.

## Việc BẮT BUỘC làm trước khi dùng làm đáp án chuẩn
1. Giữ nguyên bản .doc/.docx làm nguồn. Không dùng PDF scan + OCR cho corpus (OCR sai dấu và từng làm mất tiêu đề Điều).
2. Đọc 20–30 chunk ngẫu nhiên của mỗi văn bản đối chiếu bản gốc (NĐ 168: Điều 6, 7, 20, 21).
3. data/amendments.csv ban đầu lập từ ảnh trang, nay đã đối chiếu tự động với văn bản gốc; vẫn nên duyệt tay cột `ghi_chu` và 17 dòng Điều 19 NĐ 238 (đã bóc tách tự động, cần xem lại bằng mắt, nhất là 19.11 có 28 vị trí).

## Pipeline (Windows, PowerShell)
    $env:PYTHONUTF8 = "1"
    pip install pymupdf pytest
    # Công báo có text layer:
    python src\ingest\clean_text.py data\interim\luat36.txt a.txt b.txt
    python src\ingest\parse_law.py data\interim\luat36.txt "36/2024/QH15" data\processed\luat36.jsonl diem
    # Word: soffice --headless --convert-to docx file.doc ; pandoc file.docx -t plain --wrap=none -o file.txt
    python src\ingest\parse_law.py data\interim\nd238.txt "238/2026/NĐ-CP" data\processed\nd238.jsonl dieu --amending
    # (chỉ khi buộc phải dùng bản scan: ocr_normalize.py + parse_law.py ... --lenient)
    python -m pytest -q tests

## Quyết định thiết kế
- Chunk mức điểm, ghép câu dẫn của khoản và lời dẫn của Điều (mức phạt nằm ở câu dẫn, điểm đứng riêng không đủ nghĩa).
- Văn bản sửa đổi chunk mức Điều (`dieu`): bên trong có đoạn trích dẫn khoản/điểm của văn bản bị sửa.
- Parser strict cho text sạch (kiểm tra số khoản/chữ điểm liên tiếp); `--lenient` chỉ cho OCR.
- data/ được gitignore; chỉ commit manifest.json (sha256), amendments.csv, eval/questions.jsonl.

## Hiệu lực theo thời gian (đọc từ chính văn bản)
- Luật 36: hiệu lực 2025-01-01; khoản 3 Điều 10 ban đầu 2026-01-01, Luật 118/2025 sửa thành 2026-07-01.
- Luật 118/2025: 2026-07-01 (riêng điểm a khoản 20 Điều 7: 2026-01-01); thông qua 2025-12-10.
- NĐ 168: ban hành 2024-12-26, hiệu lực 2025-01-01; điểm m khoản 3 Điều 6, điểm e khoản 4 Điều 26, điểm b khoản 1 Điều 27: 2026-01-01; điểm b khoản 1 Điều 32: theo pháp luật bảo vệ môi trường về kiểm định khí thải xe mô tô, xe gắn máy (Điều 53 khoản 2).
- NĐ 238: 2026-08-15; điều khoản chuyển tiếp: áp dụng NĐ có hiệu lực tại thời điểm thực hiện hành vi; quy định thiết bị ghi hình người lái xe: 2028-01-01, khoang chở khách: 2029-01-01.

## Eval v0.3 (`eval/questions.jsonl`, 76 câu, trạng thái `reviewed`)
- Sinh từ `eval/make_questions.py` (sửa câu hỏi ở đó rồi chạy lại). `python -m src.eval.check_questions` kiểm tra: mọi `gold_refs` tồn tại trong corpus,
  mọi chuỗi trong `facts` xuất hiện trong văn bản gold, id duy nhất.
- Loại câu: lookup 6, multi_provision 14 (hành vi + trừ điểm/tước GPLX nằm ở khoản khác), rule_lookup 9, temporal 18 (có `as_of`),
  cross_document 3, negative_inference 2, ambiguous 2, từ chối/ngoài phạm vi/tiền đề sai 5.
- Chia `dev` (46) / `test` (30) theo thành phần liên thông: các câu dùng chung chunk gold (hoặc là biến thể của nhau) luôn nằm cùng một tập, nên không chunk gold nào nằm ở cả dev lẫn test. Ngoại lệ có báo cáo: các điểm của khoản trừ điểm (Điều 6 khoản 16, Điều 7 khoản 13) là bảng tra cứu dùng chung của mọi câu multi_provision. Tìm kiếm cục bộ với seed cố định để tỷ lệ test ~40% và đều theo loại câu. `python -m src.eval.check_questions` in danh sách chunk dùng chung và báo lỗi nếu có rò rỉ ngoài danh sách đó. Chỉnh tham số trên dev; test chỉ chạy để báo cáo cuối.
- Chấm điểm: `src/eval/metrics.py`: hit@k, recall@k, MRR (mức chunk và mức Điều), facts_coverage, tỷ lệ từ chối đúng (heuristic).
  Hệ thống phải nhận `as_of` cùng câu hỏi vì nhiều câu có đáp án khác nhau trước/sau 15/08/2026.
- 14 câu `colloquial` (C01–C14) do người dùng viết (không dấu, viết tắt, tiếng lóng, kể tình huống, câu mồi ngoài phạm vi); mỗi câu có `noise` (loại nhiễu), `intent_type`, `variant_of` (nếu diễn đạt lại câu có sẵn) và `distractor_refs` (chunk 'mồi' cho câu từ chối). `src.eval.metrics.distractor_hits` đo tỷ lệ chunk mồi lọt top-k.
- Các câu có `note` (N01, N02, T01, T02, T09, T21, O03, C01, C02, C04, C05, C06, C07, C09, C10, C12) chứa suy luận từ sự vắng mặt, từ cấu trúc hoặc giả định: duyệt tay trước khi tin.
- Hai loại kiểm tra chuỗi: `anchors` (nguyên văn, phải có trong văn bản gold) và `facts` (phía câu trả lời, có cách viết thay thế như '800.000' ~ '800 nghìn', '01 tháng 7 năm 2026' ~ '01/07/2026'; câu trả lời mẫu phải thoả chính facts của nó). gold có `diem: "*"` nghĩa là bất kỳ điểm nào của khoản đó.
- Kiểm tra tự động chỉ bảo đảm số liệu trong đáp án có trong gold, không bảo đảm lập luận pháp lý đúng. Bạn phải duyệt từng câu.

## Baseline truy xuất (v0, chưa chọn phương pháp)
Cấu hình tập trung: `configs/baseline.yaml` (tokenizer, k1/b, model + prefix dense, RRF, top_k, danh sách Điều được index).
Index lúc build và truy vấn lúc chạy đọc cùng một cấu hình: đổi tokenizer/model/prefix ở một nơi thì cả hai phía đổi theo, không lệch.

    $env:PYTHONUTF8 = "1"
    pip install pyyaml numpy                          # BM25
    pip install sentence-transformers pyvi            # dense (CPU) và tách từ tiếng Việt, tuỳ chọn
    python -m src.eval.run --retriever bm25 --split dev
    python -m src.eval.run --retriever dense --split dev     # lần đầu tải model từ HuggingFace, vector lưu ở artifacts/
    python -m src.eval.run --retriever hybrid --split dev

- Mặc định chỉ chạy tập `dev`; `--split test` bị khoá, cần `--allow-test` và chỉ dùng khi báo cáo cuối.
- Mỗi lần chạy ghi `runs/<thời gian>_<retriever>_<split>.json`: cấu hình, sha256 của file eval và corpus, metric (mức chunk và mức Điều, theo loại câu),
  hạng tốt nhất của gold, độ trễ, kích thước index, top-10 từng câu. `eval_status` ghi rõ số liệu còn tạm thời cho tới khi eval được duyệt.
- Chỉ mục vector lưu kèm metadata (model, prefix, sha256 corpus) và bị từ chối khi không khớp cấu hình hiện tại.
- Giới hạn đã biết của baseline: chưa lọc theo hiệu lực (`as_of` được nhận nhưng bỏ qua; đã có lớp `--temporal`, xem mục dưới); chưa xử lý truy vấn gõ không dấu (`strip_accents` có sẵn nhưng chưa đánh giá).
- Quy ước chống tự lừa mình: chưa chỉnh k1/b, chunking hay trọng số hybrid trên dev trước khi eval được duyệt; mọi thay đổi eval commit thành phiên bản mới kèm lý do.

## Truy xuất theo thời điểm (`src/retrieval/amendments.py`)
Đồ thị dựng từ `data/amendments.csv`: cạnh từ chunk sửa đổi (NĐ 238, Luật 118) tới chunk gốc bị sửa (NĐ 168, Luật 36), kèm ngày hiệu lực của từng dòng.

    python -m src.retrieval.amendments --as-of 2026-03-01 [--chunk "36/2024/QH15|88|2|None"] [--out artifacts/amendment_graph.json]
    python -m src.eval.run --retriever bm25 --split dev --temporal     # bọc bất kỳ retriever nào bằng TemporalRetriever

- Với `as_of`: chunk sửa đổi chưa hiệu lực bị loại (hiệu lực tính từ chính ngày đó); chunk gốc bị tác động được gắn `status` + `amended_by`; chunk sửa đổi đã hiệu lực được kéo lên ngay trước chunk gốc bị thay. `as_of=None` giữ nguyên hành vi baseline.
- `status` của chunk gốc: `superseded` (bị thay), `repealed`, `modified` (sửa một phần, biết đúng điểm/khoản), `maybe_modified` (chỉ biết cấp Điều: các dòng 19.x của NĐ 238), `in_force`. Đích bổ sung mới (khoản 1a, điểm e(mới)) không có chunk gốc nên ghi trong đồ thị với `status=added`.
- Mặc định `superseded: flag` (giữ chunk gốc kèm cờ, vì nhiều câu eval cần cả bản gốc lẫn bản sửa, vd T04/T05/T09); `drop` bỏ chunk gốc bị thay/bãi bỏ. Chỉnh trong mục `temporal:` của `configs/baseline.yaml`.
- Chunk của văn bản sửa đổi không có dòng nào trong CSV (NĐ 238 Điều 20, 21; Luật 118 Điều 11) là chunk "meta" (hiệu lực, chuyển tiếp): luôn được trả về.
- Mốc áp dụng muộn nằm ở cột `ap_dung_tu` của CSV, dạng `2028-01-01 @ nhãn | 2029-01-01 @ nhãn` (NĐ 238 Điều 7.1, 8.2, 9.1, 11.1, 18; Luật 118 Điều 7.6, 7.20.b). Cột `hieu_luc_tu` luôn là ngày văn bản sửa đổi có hiệu lực (Điều 18 NĐ 238: 2026-08-15; khoản 3, 4 Điều 53 mới thêm có hiệu lực từ đó, còn việc áp dụng điểm l/n... mới từ 2028/2029). Chunk sửa đổi trả về mang `applies_from: [{from, ap_dung}]` để bước trả lời nói rõ "đã có hiệu lực nhưng áp dụng từ ...". Ngày lạ còn nằm trong `ghi_chu` mà chưa có trong `ap_dung_tu` sẽ hiện ở `deferred_in_note` (hiện không còn). Định dạng cũ (nhiều ngày trong `hieu_luc_tu`) vẫn đọc được.
- Hiệu lực của chính chunk gốc: `data/original_effective.csv` (doc, dieu, khoan, diem, hieu_luc_tu, nguon_chunk, ghi_chu) cộng ngày hiệu lực của văn bản gốc trong manifest. Chunk chưa hiệu lực tại `as_of` có `status=not_yet_effective`, `effective_from`, `explained_by` (chunk giải thích, vd 168 Điều 53 khoản 2; được kéo kèm). `not_yet_effective: drop` trong config để bỏ hẳn. Điểm b khoản 1 Điều 32 NĐ 168 không có ngày cụ thể nên được ghi lại nhưng không dùng để lọc. Khoản 3 Điều 10 Luật 36: 2026-07-01 (Luật 118 sửa mốc 2026-01-01 trong Điều 88 khoản 2).
- Điều chỉ có một chunk (vd Điều 55 NĐ 168) được coi là biết chính xác chunk bị tác động nên `modified`, không phải `maybe_modified`.
- So sánh `pull_amendments` (BM25, dev, 40 câu có gold, mức chunk; `runs/20261125-051203_bm25+temporal_dev.json` là pull=false, `runs/20261125-051229_bm25+temporal_dev.json` là pull=true): baseline hit@5 0.775 / MRR 0.512; pull=false 0.775 / 0.518; pull=true 0.875 / 0.615. Phần lớn lợi ích đến từ việc kéo chunk sửa đổi (T07, T08, T09, T20 lên hạng 1), không phải từ riêng bộ lọc. Chi phí: chunk `238|19` vào top-5 của 1/46 câu và top-10 của 4/46 câu; một câu (C01) tụt hạng gold từ 3 xuống 4. Chưa chạy dense/hybrid (máy không có sentence-transformers) và chưa chạy tập test.
- Mốc áp dụng muộn theo TỪNG vị trí: cột `ap_dung_tu_vi_tri` của `data/amendments.csv`, dạng `2028-01-01 @ 168/2024/NĐ-CP|20|5|l; 2029-01-01 @ 168/2024/NĐ-CP|20|5|n` (doc|điều|khoản|điểm). Bộ chấm dùng cột này để chỉ báo lỗi khi câu trả lời trích đúng vị trí bị hoãn (điểm m cùng khoản 5 Điều 20 không bị tính là hoãn). Cột `ap_dung_tu` (nhãn tự do) vẫn dùng để đưa vào prompt. Cả hai cột do người duyệt kiểm lại với Điều 18 NĐ 238 và Điều 88 khoản 2a Luật 36.

## Lớp sinh câu trả lời (`src/generation/`) và bộ chấm (`src/eval/generation.py`)
Luồng: truy xuất (`--temporal`) → prompt có `status` / `applies_from` / `as_of` → LLM trả JSON `{answer, citations, refused, caveats}` → chấm.

    $env:GEMINI_API_KEY = "..."                                   # key đi qua header x-goog-api-key, không nằm trong URL
    python -m src.generation.run --retriever hybrid --temporal --split dev --dry-run --limit 3   # xem prompt, không gọi API
    python -m src.generation.run --retriever hybrid --temporal --split dev                       # chạy thật (ghi từng câu ra .jsonl)
    python -m src.generation.run ... --resume runs/<file>.jsonl                                  # gọi lại các câu lỗi / cắt cụt / rỗng
    python -m src.generation.run ... --no-temporal | --no-status-flags | --superseded-context full   # ablation
    python -m src.eval.generation --split dev --oracle                                           # kiểm tra bộ chấm bằng đáp án mẫu
    python -m src.eval.generation --split dev --predictions runs/<file>.json [--include-invalid]

- **Kết quả không hợp lệ do hạ tầng** (lỗi API, `MAX_TOKENS`, bị chặn, rỗng, chưa chạy) bị LOẠI khỏi mẫu số và liệt kê ở `validity`, không bị tính như mô hình trả lời sai. `json_ok_rate` (mô hình có tuân JSON không) vẫn tính là chất lượng mô hình. Chỉ cache phản hồi hoàn chỉnh (`STOP` + JSON hợp lệ); khoá cache gồm `max_tokens` và `base_url`.
- **Số hiệu văn bản** trong `citations` được chuẩn hoá (`168/2024/ND-CP`, `NĐ 168/2024`, `Nghị định số 168`, rỗng...), văn bản lạ giữ nguyên và bị tính là trích sai.
- **Lỗi thời gian** (`temporal_errors`), kiểm tra trong ĐÚNG CÂU chứa trích dẫn (trích dẫn có cấu trúc được định vị trong văn xuôi): `future_amendment_cited`, `superseded_cited_as_current` / `repealed_cited_as_current`, `not_yet_effective_cited`, `not_yet_applicable_cited` (đúng vị trí bị hoãn), `future_amount_used` (số tiền chỉ có trong bản sửa chưa hiệu lực, so theo đúng điều khoản được trích). Một ngày chỉ được coi là "thừa nhận tương lai" khi SAU `as_of`. `warnings` (không tính vào tỷ lệ lỗi): trích chunk sửa đổi có mốc áp dụng muộn mà không nhắc mốc.
- **Trích dẫn**: khoản phủ các điểm bên dưới; trích bản sửa đổi đang hiệu lực phủ cả gold gốc mà nó thay; trích bản gốc chỉ phủ gold sửa đổi khi nhắc văn bản sửa đổi ngay trong cùng câu.
- **Chính sách ngữ cảnh** `compact`: chỉ rút gọn chunk gốc bị thay khi văn bản THAY THẾ THẬT (`replaced_by`, cạnh superseded/repealed) có trong ngữ cảnh; nguồn chỉ đổi cụm từ (vd `238|19`) không đủ.
- Kiểm chứng bộ chấm (dữ liệu thật, mutation test; `tests/test_generation_eval.py`): đáp án mẫu dev chunk-F1 0.94; bắt 126/126 trích dẫn chunk gốc đã bị thay và 51/51 chunk sửa đổi chưa hiệu lực, cả ở đường văn xuôi lẫn đường `citations` có cấu trúc (kể cả câu gây nhiễu, số hiệu không dấu); bắt 24/24 số tiền của bản sửa chưa hiệu lực; báo nhầm 3/126 trên câu đúng, cả 3 là vị trí thật sự bị hoãn mà câu không nêu mốc.
- **Chưa kiểm chứng:** chưa có lần chạy sinh thật nào với Gemini (hành vi `thinkingBudget`, `finishReason`, `usageMetadata` của API thật cần xác minh bằng một lần gọi thử; `thinkingBudget=0` không dùng được với dòng 2.5 Pro nên code đặt tối thiểu 128, cũng cần xác minh). Tập test đã dùng cho retrieval nên với lớp sinh chỉ là kiểm tra phụ, báo kèm khoảng tin cậy (mẫu 29 câu).

## So sánh hệ thống có khoảng tin cậy (`src/eval/compare.py`)
Với mẫu nhỏ (dev 40 câu có gold, test 29 câu), chênh lệch vài điểm phần trăm chỉ là vài câu. Công cụ so sánh các lần chạy **ghép cặp theo từng câu**
và in: trung bình + khoảng tin cậy của từng hệ thống, hiệu Δ = B − A kèm khoảng tin cậy, thắng/hòa/thua, p-value, MDE80 (hiệu nhỏ nhất cỡ mẫu này phát hiện được), nhãn kết luận.

    python -m src.eval.compare --latest hybrid "hybrid+temporal" --split dev --by-type --out reports/so_sanh.md --json reports/so_sanh.json --csv reports/so_sanh.csv
    python -m src.eval.compare hybrid=runs/A.json "hybrid+temporal=runs/B.json" --primary chunk.mrr
    python -m src.eval.compare "sinh_A=runs/g1.json,runs/g2.json" sinh_B=runs/g3.json --kind generation      # nhiều lần chạy một hệ thống: lấy trung bình theo câu
    python -m src.eval.compare a.json b.json c.json --all-pairs --metrics chunk.mrr,dieu.mrr,chunk.hit@5

- **Chọn trước metric chính** (`--primary`, mặc định `dieu.mrr` cho truy xuất, `cite.f1.dieu` cho sinh): dùng p gốc. Các metric phụ được hiệu chỉnh Holm trong từng cặp. Nhãn: `tốt hơn` / `kém hơn` chỉ khi p đã hiệu chỉnh < α; `xu hướng ...` khi CI của Δ loại 0 nhưng chưa qua kiểm định; còn lại `chưa phân biệt được` (không có nghĩa hai hệ thống giống nhau).
- **Phương pháp:** CI Wilson (metric nhị phân) hoặc bootstrap percentile mở rộng của Hesterberg (liên tục); CI của Δ là bootstrap ghép cặp; p là McNemar chính xác (nhị phân) hoặc hoán vị đổi dấu ghép cặp (liên tục, chính xác khi ≤ 18 cặp khác 0). Seed cố định nên lặp lại được.
- **Đã kiểm chứng bằng mô phỏng** (1000 lần/ô, `tests/test_compare.py` có phiên bản rút gọn): khớp `scipy` về Wilson, McNemar, Holm; sai lầm loại I 3.7–3.8% (< 5%); độ phủ của CI 95% là 94–97% với n = 12/29/40, trừ hiệu MRR lệch phải ở n = 12 (~90%). Percentile bootstrap thuần chỉ phủ 87–94% ở các cỡ mẫu này, vì vậy công cụ dùng bản mở rộng. Nhóm theo loại câu hỏi thường có n < 10: CI rất rộng và chỉ mang tính thăm dò (`⚠ n nhỏ`).
- **Kiểm tra toàn vẹn:** số tính lại được đối chiếu với số tổng hợp trong file run (truy xuất); cảnh báo khi `questions_sha256` / `corpus_sha256` lệch hoặc thiếu, khác split, run `--dry-run`, hay eval ở trạng thái draft. Run sinh nay ghi `questions_sha256` và `corpus_sha256`. Câu lỗi hạ tầng (lỗi API, cắt cụt, rỗng) bị loại khỏi cặp, không bị tính là sai.
- **Đa so sánh giữa các cặp** (`--all-pairs`): p của metric chính không hiệu chỉnh giữa các cặp; xem là thăm dò hoặc dùng ngưỡng Bonferroni (công cụ in sẵn).
- `reports/` chứa báo cáo mẫu cho các run hiện có (`so_sanh_<split>_<retriever>_temporal.*`). Tập test đã dùng cho truy xuất: coi là kiểm tra phụ, không chỉnh tham số theo báo cáo test.

