# So sánh hệ thống (truy xuất)

- split: test
- bộ câu hỏi: eval/questions.jsonl (sha256 2ab1c3d6f34f…)
- hệ thống: bm25 [1 lần chạy: 20261125-124924-356_bm25_test.json]; bm25+temporal [1 lần chạy: 20261125-124927-027_bm25+temporal_test.json]
- số câu có kết quả: bm25=29, bm25+temporal=29
- ⚠ Tập test đã được dùng cho truy xuất: coi là kiểm tra phụ, không chỉnh tham số theo kết quả này.

## 1. Từng hệ thống (trung bình theo câu, khoảng tin cậy 95%)

| Metric | bm25 (n) | bm25+temporal (n) |
|---|---|---|
| chunk hit@1 | 0.448 [0.284; 0.625] (29) | 0.448 [0.284; 0.625] (29) |
| chunk hit@3 | 0.793 [0.616; 0.902] (29) | 0.897 [0.736; 0.964] (29) |
| chunk hit@5 | 0.897 [0.736; 0.964] (29) | 0.897 [0.736; 0.964] (29) |
| chunk hit@10 | 0.897 [0.736; 0.964] (29) | 0.897 [0.736; 0.964] (29) |
| chunk recall@5 | 0.652 [0.521; 0.782] (29) | 0.652 [0.515; 0.777] (29) |
| chunk MRR | 0.631 [0.490; 0.768] (29) | 0.641 [0.506; 0.770] (29) |
| Điều hit@1 | 0.517 [0.344; 0.686] (29) | 0.552 [0.375; 0.716] (29) |
| Điều hit@5 | 0.897 [0.736; 0.964] (29) | 0.931 [0.780; 0.981] (29) |
| Điều recall@5 | 0.868 [0.730; 0.971] (29) | 0.885 [0.764; 0.983] (29) |
| Điều MRR | 0.684 [0.546; 0.816] (29) | 0.716 [0.582; 0.843] (29) |

`↓` = càng thấp càng tốt. CI: Wilson (metric nhị phân) hoặc bootstrap percentile mở rộng (liên tục); CI của Δ luôn là bootstrap percentile mở rộng ghép cặp.

## 2. bm25+temporal so với bm25  (Δ = bm25+temporal − bm25, khoảng tin cậy 95%)

| Metric | bm25 | bm25+temporal | Δ | CI của Δ | thắng/hòa/thua | n cặp | p | p (Holm) | MDE80 | Kết luận |
|---|---|---|---|---|---|---|---|---|---|---|
| chunk hit@1 | 0.448 | 0.448 | +0.000 | [0.000; 0.000] | 0/29/0 | 29 | 1.000 | 1.000 | 0.00 | chưa phân biệt được |
| chunk hit@3 | 0.793 | 0.897 | +0.103 | [0.000; 0.241] | 3/26/0 | 29 | 0.250 | 1.000 | 0.16 | chưa phân biệt được |
| chunk hit@5 | 0.897 | 0.897 | +0.000 | [0.000; 0.000] | 0/29/0 | 29 | 1.000 | 1.000 | 0.00 | chưa phân biệt được |
| chunk hit@10 | 0.897 | 0.897 | +0.000 | [0.000; 0.000] | 0/29/0 | 29 | 1.000 | 1.000 | 0.00 | chưa phân biệt được |
| chunk recall@5 | 0.652 | 0.652 | +0.000 | [0.000; 0.000] | 0/29/0 | 29 | 1.000 | 1.000 | 0.00 | chưa phân biệt được |
| chunk MRR | 0.631 | 0.641 | +0.010 | [-0.013; 0.039] | 3/24/2 | 29 | 0.625 | 1.000 | 0.04 | chưa phân biệt được |
| Điều hit@1 | 0.517 | 0.552 | +0.034 | [0.000; 0.138] | 1/28/0 | 29 | 1.000 | 1.000 | 0.10 | chưa phân biệt được |
| Điều hit@5 | 0.897 | 0.931 | +0.034 | [0.000; 0.103] | 1/28/0 | 29 | 1.000 | 1.000 | 0.10 | chưa phân biệt được |
| Điều recall@5 | 0.868 | 0.885 | +0.017 | [0.000; 0.052] | 1/28/0 | 29 | 1.000 | 1.000 | 0.05 | chưa phân biệt được |
| ★ Điều MRR | 0.684 | 0.716 | +0.032 | [-0.007; 0.083] | 4/23/2 | 29 | 0.188 | 0.188 | 0.06 | chưa phân biệt được |

Tóm tắt (10 metric): tốt hơn 0 · xu hướng tốt hơn 0 · chưa phân biệt được 10 · xu hướng kém hơn 0 · kém hơn 0.
`thắng/hòa/thua` tính theo hướng có lợi cho bm25+temporal (với metric `↓`, giảm là thắng). `★` = metric chính (p gốc, không hiệu chỉnh); với metric phụ, cột p (Holm) đã hiệu chỉnh đa so sánh; `*` = p cuối cùng < 0.05. `xu hướng` = CI của Δ loại 0 nhưng chưa qua kiểm định.

## Cách đọc

- Nếu CI của Δ chứa 0, dữ liệu hiện tại **chưa đủ** để nói hai hệ thống khác nhau; đó không phải bằng chứng chúng giống nhau.
- `MDE80`: hiệu nhỏ nhất mà cỡ mẫu và độ biến thiên hiện tại phát hiện được với power 80% (xấp xỉ chuẩn). Δ nhỏ hơn MDE80 rất khó khẳng định.
- Nhiều metric được xét cùng lúc nên một vài kết quả có p < 0.05 chỉ do ngẫu nhiên; dùng cột p (Holm) và chọn trước metric chính.
- Bootstrap 10000 lần lấy mẫu lại theo câu hỏi, seed 0 (kết quả lặp lại được).
