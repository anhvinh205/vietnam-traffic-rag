# So sánh hệ thống (truy xuất)

- split: test
- bộ câu hỏi: eval/questions.jsonl (sha256 2ab1c3d6f34f…)
- hệ thống: hybrid [1 lần chạy: 20261125-125120-704_hybrid_test.json]; hybrid+temporal [1 lần chạy: 20261125-125154-229_hybrid+temporal_test.json]
- số câu có kết quả: hybrid=29, hybrid+temporal=29
- ⚠ Tập test đã được dùng cho truy xuất: coi là kiểm tra phụ, không chỉnh tham số theo kết quả này.

## 1. Từng hệ thống (trung bình theo câu, khoảng tin cậy 95%)

| Metric | hybrid (n) | hybrid+temporal (n) |
|---|---|---|
| chunk hit@1 | 0.448 [0.284; 0.625] (29) | 0.483 [0.314; 0.656] (29) |
| chunk hit@3 | 0.793 [0.616; 0.902] (29) | 0.862 [0.694; 0.945] (29) |
| chunk hit@5 | 0.862 [0.694; 0.945] (29) | 0.931 [0.780; 0.981] (29) |
| chunk hit@10 | 0.897 [0.736; 0.964] (29) | 0.966 [0.828; 0.994] (29) |
| chunk recall@5 | 0.580 [0.440; 0.716] (29) | 0.657 [0.532; 0.784] (29) |
| chunk MRR | 0.623 [0.481; 0.760] (29) | 0.672 [0.543; 0.799] (29) |
| Điều hit@1 | 0.483 [0.314; 0.656] (29) | 0.517 [0.344; 0.686] (29) |
| Điều hit@5 | 0.897 [0.736; 0.964] (29) | 0.966 [0.828; 0.994] (29) |
| Điều recall@5 | 0.816 [0.684; 0.931] (29) | 0.868 [0.759; 0.954] (29) |
| Điều MRR | 0.656 [0.516; 0.789] (29) | 0.705 [0.580; 0.828] (29) |

`↓` = càng thấp càng tốt. CI: Wilson (metric nhị phân) hoặc bootstrap percentile mở rộng (liên tục); CI của Δ luôn là bootstrap percentile mở rộng ghép cặp.

## 2. hybrid+temporal so với hybrid  (Δ = hybrid+temporal − hybrid, khoảng tin cậy 95%)

| Metric | hybrid | hybrid+temporal | Δ | CI của Δ | thắng/hòa/thua | n cặp | p | p (Holm) | MDE80 | Kết luận |
|---|---|---|---|---|---|---|---|---|---|---|
| chunk hit@1 | 0.448 | 0.483 | +0.034 | [0.000; 0.103] | 1/28/0 | 29 | 1.000 | 1.000 | 0.10 | chưa phân biệt được |
| chunk hit@3 | 0.793 | 0.862 | +0.069 | [-0.069; 0.207] | 3/25/1 | 29 | 0.625 | 1.000 | 0.19 | chưa phân biệt được |
| chunk hit@5 | 0.862 | 0.931 | +0.069 | [0.000; 0.172] | 2/27/0 | 29 | 0.500 | 1.000 | 0.13 | chưa phân biệt được |
| chunk hit@10 | 0.897 | 0.966 | +0.069 | [0.000; 0.172] | 2/27/0 | 29 | 0.500 | 1.000 | 0.13 | chưa phân biệt được |
| chunk recall@5 | 0.580 | 0.657 | +0.078 | [0.000; 0.190] | 3/26/0 | 29 | 0.250 | 1.000 | 0.14 | chưa phân biệt được |
| chunk MRR | 0.623 | 0.672 | +0.049 | [-0.003; 0.133] | 4/24/1 | 29 | 0.250 | 1.000 | 0.10 | chưa phân biệt được |
| Điều hit@1 | 0.483 | 0.517 | +0.034 | [0.000; 0.138] | 1/28/0 | 29 | 1.000 | 1.000 | 0.10 | chưa phân biệt được |
| Điều hit@5 | 0.897 | 0.966 | +0.069 | [0.000; 0.172] | 2/27/0 | 29 | 0.500 | 1.000 | 0.13 | chưa phân biệt được |
| Điều recall@5 | 0.816 | 0.868 | +0.052 | [-0.034; 0.172] | 2/26/1 | 29 | 0.500 | 1.000 | 0.14 | chưa phân biệt được |
| ★ Điều MRR | 0.656 | 0.705 | +0.049 | [-0.003; 0.133] | 4/24/1 | 29 | 0.250 | 0.250 | 0.10 | chưa phân biệt được |

Tóm tắt (10 metric): tốt hơn 0 · xu hướng tốt hơn 0 · chưa phân biệt được 10 · xu hướng kém hơn 0 · kém hơn 0.
`thắng/hòa/thua` tính theo hướng có lợi cho hybrid+temporal (với metric `↓`, giảm là thắng). `★` = metric chính (p gốc, không hiệu chỉnh); với metric phụ, cột p (Holm) đã hiệu chỉnh đa so sánh; `*` = p cuối cùng < 0.05. `xu hướng` = CI của Δ loại 0 nhưng chưa qua kiểm định.

## Cách đọc

- Nếu CI của Δ chứa 0, dữ liệu hiện tại **chưa đủ** để nói hai hệ thống khác nhau; đó không phải bằng chứng chúng giống nhau.
- `MDE80`: hiệu nhỏ nhất mà cỡ mẫu và độ biến thiên hiện tại phát hiện được với power 80% (xấp xỉ chuẩn). Δ nhỏ hơn MDE80 rất khó khẳng định.
- Nhiều metric được xét cùng lúc nên một vài kết quả có p < 0.05 chỉ do ngẫu nhiên; dùng cột p (Holm) và chọn trước metric chính.
- Bootstrap 10000 lần lấy mẫu lại theo câu hỏi, seed 0 (kết quả lặp lại được).
