# So sánh hệ thống (truy xuất)

- split: test
- bộ câu hỏi: eval/questions.jsonl (sha256 2ab1c3d6f34f…)
- hệ thống: dense [1 lần chạy: 20261125-125009-073_dense_test.json]; dense+temporal [1 lần chạy: 20261125-125050-517_dense+temporal_test.json]
- số câu có kết quả: dense=29, dense+temporal=29
- ⚠ Tập test đã được dùng cho truy xuất: coi là kiểm tra phụ, không chỉnh tham số theo kết quả này.

## 1. Từng hệ thống (trung bình theo câu, khoảng tin cậy 95%)

| Metric | dense (n) | dense+temporal (n) |
|---|---|---|
| chunk hit@1 | 0.414 [0.255; 0.593] (29) | 0.483 [0.314; 0.656] (29) |
| chunk hit@3 | 0.655 [0.473; 0.801] (29) | 0.759 [0.579; 0.878] (29) |
| chunk hit@5 | 0.759 [0.579; 0.878] (29) | 0.828 [0.655; 0.924] (29) |
| chunk hit@10 | 0.828 [0.655; 0.924] (29) | 0.897 [0.736; 0.964] (29) |
| chunk recall@5 | 0.537 [0.388; 0.687] (29) | 0.661 [0.511; 0.805] (29) |
| chunk MRR | 0.557 [0.402; 0.709] (29) | 0.629 [0.483; 0.775] (29) |
| Điều hit@1 | 0.414 [0.255; 0.593] (29) | 0.483 [0.314; 0.656] (29) |
| Điều hit@5 | 0.793 [0.616; 0.902] (29) | 0.862 [0.694; 0.945] (29) |
| Điều recall@5 | 0.678 [0.517; 0.828] (29) | 0.799 [0.655; 0.925] (29) |
| Điều MRR | 0.563 [0.413; 0.714] (29) | 0.635 [0.491; 0.776] (29) |

`↓` = càng thấp càng tốt. CI: Wilson (metric nhị phân) hoặc bootstrap percentile mở rộng (liên tục); CI của Δ luôn là bootstrap percentile mở rộng ghép cặp.

## 2. dense+temporal so với dense  (Δ = dense+temporal − dense, khoảng tin cậy 95%)

| Metric | dense | dense+temporal | Δ | CI của Δ | thắng/hòa/thua | n cặp | p | p (Holm) | MDE80 | Kết luận |
|---|---|---|---|---|---|---|---|---|---|---|
| chunk hit@1 | 0.414 | 0.483 | +0.069 | [0.000; 0.172] | 2/27/0 | 29 | 0.500 | 1.000 | 0.13 | chưa phân biệt được |
| chunk hit@3 | 0.655 | 0.759 | +0.103 | [0.000; 0.241] | 3/26/0 | 29 | 0.250 | 1.000 | 0.16 | chưa phân biệt được |
| chunk hit@5 | 0.759 | 0.828 | +0.069 | [0.000; 0.172] | 2/27/0 | 29 | 0.500 | 1.000 | 0.13 | chưa phân biệt được |
| chunk hit@10 | 0.828 | 0.897 | +0.069 | [0.000; 0.172] | 2/27/0 | 29 | 0.500 | 1.000 | 0.13 | chưa phân biệt được |
| chunk recall@5 | 0.537 | 0.661 | +0.124 | [0.029; 0.241] | 6/23/0 | 29 | 0.031 | 0.281 | 0.15 | xu hướng tốt hơn |
| chunk MRR | 0.557 | 0.629 | +0.072 | [0.003; 0.170] | 5/21/3 | 29 | 0.062 | 0.500 | 0.11 | xu hướng tốt hơn |
| Điều hit@1 | 0.414 | 0.483 | +0.069 | [0.000; 0.172] | 2/27/0 | 29 | 0.500 | 1.000 | 0.13 | chưa phân biệt được |
| Điều hit@5 | 0.793 | 0.862 | +0.069 | [0.000; 0.172] | 2/27/0 | 29 | 0.500 | 1.000 | 0.13 | chưa phân biệt được |
| Điều recall@5 | 0.678 | 0.799 | +0.121 | [0.017; 0.241] | 5/24/0 | 29 | 0.062 | 0.500 | 0.15 | xu hướng tốt hơn |
| ★ Điều MRR | 0.563 | 0.635 | +0.072 | [0.004; 0.163] | 5/22/2 | 29 | 0.062 | 0.062 | 0.11 | xu hướng tốt hơn |

Tóm tắt (10 metric): tốt hơn 0 · xu hướng tốt hơn 4 · chưa phân biệt được 6 · xu hướng kém hơn 0 · kém hơn 0.
`thắng/hòa/thua` tính theo hướng có lợi cho dense+temporal (với metric `↓`, giảm là thắng). `★` = metric chính (p gốc, không hiệu chỉnh); với metric phụ, cột p (Holm) đã hiệu chỉnh đa so sánh; `*` = p cuối cùng < 0.05. `xu hướng` = CI của Δ loại 0 nhưng chưa qua kiểm định.

## Cách đọc

- Nếu CI của Δ chứa 0, dữ liệu hiện tại **chưa đủ** để nói hai hệ thống khác nhau; đó không phải bằng chứng chúng giống nhau.
- `MDE80`: hiệu nhỏ nhất mà cỡ mẫu và độ biến thiên hiện tại phát hiện được với power 80% (xấp xỉ chuẩn). Δ nhỏ hơn MDE80 rất khó khẳng định.
- Nhiều metric được xét cùng lúc nên một vài kết quả có p < 0.05 chỉ do ngẫu nhiên; dùng cột p (Holm) và chọn trước metric chính.
- Bootstrap 10000 lần lấy mẫu lại theo câu hỏi, seed 0 (kết quả lặp lại được).
