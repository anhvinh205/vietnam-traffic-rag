# So sánh hệ thống (truy xuất)

- split: dev
- bộ câu hỏi: eval/questions.jsonl (sha256 2ab1c3d6f34f…)
- hệ thống: bm25 [1 lần chạy: 20261125-051203_bm25_dev.json]; bm25+temporal [1 lần chạy: 20261125-051229_bm25+temporal_dev.json]
- số câu có kết quả: bm25=40, bm25+temporal=40

## 1. Từng hệ thống (trung bình theo câu, khoảng tin cậy 95%)

| Metric | bm25 (n) | bm25+temporal (n) |
|---|---|---|
| chunk hit@1 | 0.300 [0.181; 0.454] (40) | 0.425 [0.285; 0.578] (40) |
| chunk hit@3 | 0.675 [0.520; 0.799] (40) | 0.775 [0.625; 0.877] (40) |
| chunk hit@5 | 0.775 [0.625; 0.877] (40) | 0.875 [0.739; 0.945] (40) |
| chunk hit@10 | 0.900 [0.769; 0.960] (40) | 0.925 [0.801; 0.974] (40) |
| chunk recall@5 | 0.569 [0.443; 0.695] (40) | 0.639 [0.518; 0.757] (40) |
| chunk MRR | 0.512 [0.399; 0.626] (40) | 0.615 [0.499; 0.730] (40) |
| Điều hit@1 | 0.350 [0.221; 0.505] (40) | 0.450 [0.307; 0.602] (40) |
| Điều hit@5 | 0.875 [0.739; 0.945] (40) | 0.925 [0.801; 0.974] (40) |
| Điều recall@5 | 0.771 [0.650; 0.875] (40) | 0.829 [0.723; 0.925] (40) |
| Điều MRR | 0.567 [0.458; 0.681] (40) | 0.652 [0.544; 0.761] (40) |

`↓` = càng thấp càng tốt. CI: Wilson (metric nhị phân) hoặc bootstrap percentile mở rộng (liên tục); CI của Δ luôn là bootstrap percentile mở rộng ghép cặp.

## 2. bm25+temporal so với bm25  (Δ = bm25+temporal − bm25, khoảng tin cậy 95%)

| Metric | bm25 | bm25+temporal | Δ | CI của Δ | thắng/hòa/thua | n cặp | p | p (Holm) | MDE80 | Kết luận |
|---|---|---|---|---|---|---|---|---|---|---|
| chunk hit@1 | 0.300 | 0.425 | +0.125 | [0.025; 0.250] | 5/35/0 | 40 | 0.062 | 0.500 | 0.15 | xu hướng tốt hơn |
| chunk hit@3 | 0.675 | 0.775 | +0.100 | [-0.025; 0.225] | 5/34/1 | 40 | 0.219 | 0.750 | 0.17 | chưa phân biệt được |
| chunk hit@5 | 0.775 | 0.875 | +0.100 | [0.025; 0.200] | 4/36/0 | 40 | 0.125 | 0.750 | 0.13 | xu hướng tốt hơn |
| chunk hit@10 | 0.900 | 0.925 | +0.025 | [0.000; 0.075] | 1/39/0 | 40 | 1.000 | 1.000 | 0.07 | chưa phân biệt được |
| chunk recall@5 | 0.569 | 0.639 | +0.071 | [0.013; 0.146] | 5/35/0 | 40 | 0.062 | 0.500 | 0.09 | xu hướng tốt hơn |
| chunk MRR | 0.512 | 0.615 | +0.103 | [0.030; 0.195] | 7/31/2 | 40 | 0.016 | 0.141 | 0.12 | xu hướng tốt hơn |
| Điều hit@1 | 0.350 | 0.450 | +0.100 | [0.025; 0.200] | 4/36/0 | 40 | 0.125 | 0.750 | 0.13 | xu hướng tốt hơn |
| Điều hit@5 | 0.875 | 0.925 | +0.050 | [0.000; 0.125] | 2/38/0 | 40 | 0.500 | 1.000 | 0.10 | chưa phân biệt được |
| Điều recall@5 | 0.771 | 0.829 | +0.058 | [0.008; 0.129] | 4/36/0 | 40 | 0.125 | 0.750 | 0.09 | xu hướng tốt hơn |
| ★ Điều MRR | 0.567 | 0.652 | +0.085 | [0.020; 0.168] | 6/32/2 | 40 | 0.031 | 0.031* | 0.10 | tốt hơn |

Tóm tắt (10 metric): tốt hơn 1 · xu hướng tốt hơn 6 · chưa phân biệt được 3 · xu hướng kém hơn 0 · kém hơn 0.
`thắng/hòa/thua` tính theo hướng có lợi cho bm25+temporal (với metric `↓`, giảm là thắng). `★` = metric chính (p gốc, không hiệu chỉnh); với metric phụ, cột p (Holm) đã hiệu chỉnh đa so sánh; `*` = p cuối cùng < 0.05. `xu hướng` = CI của Δ loại 0 nhưng chưa qua kiểm định.

## Cách đọc

- Nếu CI của Δ chứa 0, dữ liệu hiện tại **chưa đủ** để nói hai hệ thống khác nhau; đó không phải bằng chứng chúng giống nhau.
- `MDE80`: hiệu nhỏ nhất mà cỡ mẫu và độ biến thiên hiện tại phát hiện được với power 80% (xấp xỉ chuẩn). Δ nhỏ hơn MDE80 rất khó khẳng định.
- Nhiều metric được xét cùng lúc nên một vài kết quả có p < 0.05 chỉ do ngẫu nhiên; dùng cột p (Holm) và chọn trước metric chính.
- Bootstrap 10000 lần lấy mẫu lại theo câu hỏi, seed 0 (kết quả lặp lại được).
