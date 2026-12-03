# So sánh hệ thống (truy xuất)

- split: dev
- bộ câu hỏi: eval/questions.jsonl (sha256 2ab1c3d6f34f…)
- hệ thống: bm25+temporal [1 lần chạy: 20261125-051229_bm25+temporal_dev.json]; dense+temporal [1 lần chạy: 20261125-124722-906_dense+temporal_dev.json]; hybrid+temporal [1 lần chạy: 20261125-124641-047_hybrid+temporal_dev.json]
- số câu có kết quả: bm25+temporal=40, dense+temporal=40, hybrid+temporal=40

## 1. Từng hệ thống (trung bình theo câu, khoảng tin cậy 95%)

| Metric | bm25+temporal (n) | dense+temporal (n) | hybrid+temporal (n) |
|---|---|---|---|
| chunk MRR | 0.615 [0.499; 0.730] (40) | 0.677 [0.550; 0.797] (40) | 0.718 [0.596; 0.834] (40) |
| Điều MRR | 0.652 [0.544; 0.761] (40) | 0.767 [0.658; 0.869] (40) | 0.760 [0.649; 0.863] (40) |
| chunk hit@5 | 0.875 [0.739; 0.945] (40) | 0.825 [0.681; 0.913] (40) | 0.875 [0.739; 0.945] (40) |

`↓` = càng thấp càng tốt. CI: Wilson (metric nhị phân) hoặc bootstrap percentile mở rộng (liên tục); CI của Δ luôn là bootstrap percentile mở rộng ghép cặp.

## 2. dense+temporal so với bm25+temporal  (Δ = dense+temporal − bm25+temporal, khoảng tin cậy 95%)

| Metric | bm25+temporal | dense+temporal | Δ | CI của Δ | thắng/hòa/thua | n cặp | p | p (Holm) | MDE80 | Kết luận |
|---|---|---|---|---|---|---|---|---|---|---|
| chunk MRR | 0.615 | 0.677 | +0.062 | [-0.018; 0.147] | 11/19/10 | 40 | 0.138 | 0.276 | 0.11 | chưa phân biệt được |
| ★ Điều MRR | 0.652 | 0.767 | +0.115 | [0.016; 0.221] | 13/19/8 | 40 | 0.029 | 0.029* | 0.14 | tốt hơn |
| chunk hit@5 | 0.875 | 0.825 | -0.050 | [-0.200; 0.100] | 4/30/6 | 40 | 0.754 | 0.754 | 0.22 | chưa phân biệt được |

Tóm tắt (3 metric): tốt hơn 1 · xu hướng tốt hơn 0 · chưa phân biệt được 2 · xu hướng kém hơn 0 · kém hơn 0.
`thắng/hòa/thua` tính theo hướng có lợi cho dense+temporal (với metric `↓`, giảm là thắng). `★` = metric chính (p gốc, không hiệu chỉnh); với metric phụ, cột p (Holm) đã hiệu chỉnh đa so sánh; `*` = p cuối cùng < 0.05. `xu hướng` = CI của Δ loại 0 nhưng chưa qua kiểm định.

## 3. hybrid+temporal so với bm25+temporal  (Δ = hybrid+temporal − bm25+temporal, khoảng tin cậy 95%)

| Metric | bm25+temporal | hybrid+temporal | Δ | CI của Δ | thắng/hòa/thua | n cặp | p | p (Holm) | MDE80 | Kết luận |
|---|---|---|---|---|---|---|---|---|---|---|
| chunk MRR | 0.615 | 0.718 | +0.103 | [0.032; 0.183] | 15/19/6 | 40 | 0.007 | 0.014* | 0.10 | tốt hơn |
| ★ Điều MRR | 0.652 | 0.760 | +0.108 | [0.037; 0.186] | 13/21/6 | 40 | 0.005 | 0.005* | 0.10 | tốt hơn |
| chunk hit@5 | 0.875 | 0.875 | +0.000 | [-0.125; 0.125] | 3/34/3 | 40 | 1.000 | 1.000 | 0.17 | chưa phân biệt được |

Tóm tắt (3 metric): tốt hơn 2 · xu hướng tốt hơn 0 · chưa phân biệt được 1 · xu hướng kém hơn 0 · kém hơn 0.
`thắng/hòa/thua` tính theo hướng có lợi cho hybrid+temporal (với metric `↓`, giảm là thắng). `★` = metric chính (p gốc, không hiệu chỉnh); với metric phụ, cột p (Holm) đã hiệu chỉnh đa so sánh; `*` = p cuối cùng < 0.05. `xu hướng` = CI của Δ loại 0 nhưng chưa qua kiểm định.

## 4. hybrid+temporal so với dense+temporal  (Δ = hybrid+temporal − dense+temporal, khoảng tin cậy 95%)

| Metric | dense+temporal | hybrid+temporal | Δ | CI của Δ | thắng/hòa/thua | n cặp | p | p (Holm) | MDE80 | Kết luận |
|---|---|---|---|---|---|---|---|---|---|---|
| chunk MRR | 0.677 | 0.718 | +0.042 | [-0.031; 0.127] | 9/24/7 | 40 | 0.310 | 0.619 | 0.11 | chưa phân biệt được |
| ★ Điều MRR | 0.767 | 0.760 | -0.006 | [-0.081; 0.070] | 5/28/7 | 40 | 0.865 | 0.865 | 0.10 | chưa phân biệt được |
| chunk hit@5 | 0.825 | 0.875 | +0.050 | [-0.075; 0.175] | 4/34/2 | 40 | 0.688 | 0.688 | 0.17 | chưa phân biệt được |

Tóm tắt (3 metric): tốt hơn 0 · xu hướng tốt hơn 0 · chưa phân biệt được 3 · xu hướng kém hơn 0 · kém hơn 0.
`thắng/hòa/thua` tính theo hướng có lợi cho hybrid+temporal (với metric `↓`, giảm là thắng). `★` = metric chính (p gốc, không hiệu chỉnh); với metric phụ, cột p (Holm) đã hiệu chỉnh đa so sánh; `*` = p cuối cùng < 0.05. `xu hướng` = CI của Δ loại 0 nhưng chưa qua kiểm định.

## Cách đọc

- Nếu CI của Δ chứa 0, dữ liệu hiện tại **chưa đủ** để nói hai hệ thống khác nhau; đó không phải bằng chứng chúng giống nhau.
- `MDE80`: hiệu nhỏ nhất mà cỡ mẫu và độ biến thiên hiện tại phát hiện được với power 80% (xấp xỉ chuẩn). Δ nhỏ hơn MDE80 rất khó khẳng định.
- Nhiều metric được xét cùng lúc nên một vài kết quả có p < 0.05 chỉ do ngẫu nhiên; dùng cột p (Holm) và chọn trước metric chính.
- Bootstrap 10000 lần lấy mẫu lại theo câu hỏi, seed 0 (kết quả lặp lại được).
- Có 3 cặp so sánh: p của metric chính KHÔNG được hiệu chỉnh giữa các cặp. Coi các cặp là thăm dò, hoặc dùng ngưỡng Bonferroni α/3 = 0.0167.
