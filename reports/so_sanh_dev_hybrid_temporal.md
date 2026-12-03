# So sánh hệ thống (truy xuất)

- split: dev
- bộ câu hỏi: eval/questions.jsonl (sha256 2ab1c3d6f34f…)
- hệ thống: hybrid [1 lần chạy: 20261124-232758_hybrid_dev.json]; hybrid+temporal [1 lần chạy: 20261125-124641-047_hybrid+temporal_dev.json]
- số câu có kết quả: hybrid=40, hybrid+temporal=40

## 1. Từng hệ thống (trung bình theo câu, khoảng tin cậy 95%)

| Metric | hybrid (n) | hybrid+temporal (n) |
|---|---|---|
| chunk hit@1 | 0.450 [0.307; 0.602] (40) | 0.625 [0.470; 0.758] (40) |
| chunk hit@3 | 0.700 [0.546; 0.819] (40) | 0.750 [0.598; 0.858] (40) |
| chunk hit@5 | 0.850 [0.709; 0.929] (40) | 0.875 [0.739; 0.945] (40) |
| chunk hit@10 | 0.950 [0.835; 0.986] (40) | 0.975 [0.871; 0.996] (40) |
| chunk recall@5 | 0.604 [0.485; 0.721] (40) | 0.629 [0.515; 0.743] (40) |
| chunk MRR | 0.614 [0.493; 0.733] (40) | 0.718 [0.596; 0.834] (40) |
| Điều hit@1 | 0.500 [0.352; 0.648] (40) | 0.650 [0.495; 0.779] (40) |
| Điều hit@5 | 0.950 [0.835; 0.986] (40) | 0.975 [0.871; 0.996] (40) |
| Điều recall@5 | 0.818 [0.717; 0.908] (40) | 0.851 [0.763; 0.929] (40) |
| Điều MRR | 0.680 [0.572; 0.787] (40) | 0.760 [0.649; 0.863] (40) |

`↓` = càng thấp càng tốt. CI: Wilson (metric nhị phân) hoặc bootstrap percentile mở rộng (liên tục); CI của Δ luôn là bootstrap percentile mở rộng ghép cặp.

## 2. hybrid+temporal so với hybrid  (Δ = hybrid+temporal − hybrid, khoảng tin cậy 95%)

| Metric | hybrid | hybrid+temporal | Δ | CI của Δ | thắng/hòa/thua | n cặp | p | p (Holm) | MDE80 | Kết luận |
|---|---|---|---|---|---|---|---|---|---|---|
| chunk hit@1 | 0.450 | 0.625 | +0.175 | [0.064; 0.300] | 7/33/0 | 40 | 0.016 | 0.125 | 0.17 | xu hướng tốt hơn |
| chunk hit@3 | 0.700 | 0.750 | +0.050 | [0.000; 0.125] | 2/38/0 | 40 | 0.500 | 1.000 | 0.10 | chưa phân biệt được |
| chunk hit@5 | 0.850 | 0.875 | +0.025 | [0.000; 0.075] | 1/39/0 | 40 | 1.000 | 1.000 | 0.07 | chưa phân biệt được |
| chunk hit@10 | 0.950 | 0.975 | +0.025 | [0.000; 0.075] | 1/39/0 | 40 | 1.000 | 1.000 | 0.07 | chưa phân biệt được |
| chunk recall@5 | 0.604 | 0.629 | +0.025 | [0.000; 0.062] | 3/37/0 | 40 | 0.250 | 1.000 | 0.04 | chưa phân biệt được |
| chunk MRR | 0.614 | 0.718 | +0.104 | [0.037; 0.184] | 11/28/1 | 40 | 0.006 | 0.053 | 0.10 | xu hướng tốt hơn |
| Điều hit@1 | 0.500 | 0.650 | +0.150 | [0.050; 0.275] | 6/34/0 | 40 | 0.031 | 0.219 | 0.16 | xu hướng tốt hơn |
| Điều hit@5 | 0.950 | 0.975 | +0.025 | [0.000; 0.075] | 1/39/0 | 40 | 1.000 | 1.000 | 0.07 | chưa phân biệt được |
| Điều recall@5 | 0.817 | 0.851 | +0.033 | [0.000; 0.075] | 3/37/0 | 40 | 0.250 | 1.000 | 0.05 | chưa phân biệt được |
| ★ Điều MRR | 0.680 | 0.760 | +0.080 | [0.018; 0.154] | 8/31/1 | 40 | 0.020 | 0.020* | 0.09 | tốt hơn |

Tóm tắt (10 metric): tốt hơn 1 · xu hướng tốt hơn 3 · chưa phân biệt được 6 · xu hướng kém hơn 0 · kém hơn 0.
`thắng/hòa/thua` tính theo hướng có lợi cho hybrid+temporal (với metric `↓`, giảm là thắng). `★` = metric chính (p gốc, không hiệu chỉnh); với metric phụ, cột p (Holm) đã hiệu chỉnh đa so sánh; `*` = p cuối cùng < 0.05. `xu hướng` = CI của Δ loại 0 nhưng chưa qua kiểm định.

## Cách đọc

- Nếu CI của Δ chứa 0, dữ liệu hiện tại **chưa đủ** để nói hai hệ thống khác nhau; đó không phải bằng chứng chúng giống nhau.
- `MDE80`: hiệu nhỏ nhất mà cỡ mẫu và độ biến thiên hiện tại phát hiện được với power 80% (xấp xỉ chuẩn). Δ nhỏ hơn MDE80 rất khó khẳng định.
- Nhiều metric được xét cùng lúc nên một vài kết quả có p < 0.05 chỉ do ngẫu nhiên; dùng cột p (Holm) và chọn trước metric chính.
- Bootstrap 10000 lần lấy mẫu lại theo câu hỏi, seed 0 (kết quả lặp lại được).
