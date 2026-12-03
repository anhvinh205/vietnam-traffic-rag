# So sánh hệ thống (truy xuất)

- split: dev
- bộ câu hỏi: eval/questions.jsonl (sha256 2ab1c3d6f34f…)
- hệ thống: dense [1 lần chạy: 20261124-230209_dense_dev.json]; dense+temporal [1 lần chạy: 20261125-124722-906_dense+temporal_dev.json]
- số câu có kết quả: dense=40, dense+temporal=40

## 1. Từng hệ thống (trung bình theo câu, khoảng tin cậy 95%)

| Metric | dense (n) | dense+temporal (n) |
|---|---|---|
| chunk hit@1 | 0.425 [0.285; 0.578] (40) | 0.575 [0.422; 0.715] (40) |
| chunk hit@3 | 0.625 [0.470; 0.758] (40) | 0.675 [0.520; 0.799] (40) |
| chunk hit@5 | 0.750 [0.598; 0.858] (40) | 0.825 [0.681; 0.913] (40) |
| chunk hit@10 | 0.875 [0.739; 0.945] (40) | 0.950 [0.835; 0.986] (40) |
| chunk recall@5 | 0.529 [0.400; 0.656] (40) | 0.571 [0.458; 0.688] (40) |
| chunk MRR | 0.570 [0.442; 0.694] (40) | 0.677 [0.550; 0.797] (40) |
| Điều hit@1 | 0.475 [0.329; 0.625] (40) | 0.650 [0.495; 0.779] (40) |
| Điều hit@5 | 0.900 [0.769; 0.960] (40) | 0.950 [0.835; 0.986] (40) |
| Điều recall@5 | 0.751 [0.637; 0.855] (40) | 0.814 [0.714; 0.902] (40) |
| Điều MRR | 0.647 [0.532; 0.763] (40) | 0.767 [0.658; 0.869] (40) |

`↓` = càng thấp càng tốt. CI: Wilson (metric nhị phân) hoặc bootstrap percentile mở rộng (liên tục); CI của Δ luôn là bootstrap percentile mở rộng ghép cặp.

## 2. dense+temporal so với dense  (Δ = dense+temporal − dense, khoảng tin cậy 95%)

| Metric | dense | dense+temporal | Δ | CI của Δ | thắng/hòa/thua | n cặp | p | p (Holm) | MDE80 | Kết luận |
|---|---|---|---|---|---|---|---|---|---|---|
| chunk hit@1 | 0.425 | 0.575 | +0.150 | [0.025; 0.300] | 7/32/1 | 40 | 0.070 | 0.492 | 0.19 | xu hướng tốt hơn |
| chunk hit@3 | 0.625 | 0.675 | +0.050 | [-0.075; 0.175] | 4/34/2 | 40 | 0.688 | 1.000 | 0.17 | chưa phân biệt được |
| chunk hit@5 | 0.750 | 0.825 | +0.075 | [-0.025; 0.200] | 4/35/1 | 40 | 0.375 | 1.000 | 0.15 | chưa phân biệt được |
| chunk hit@10 | 0.875 | 0.950 | +0.075 | [-0.025; 0.200] | 4/35/1 | 40 | 0.375 | 1.000 | 0.15 | chưa phân biệt được |
| chunk recall@5 | 0.529 | 0.571 | +0.043 | [-0.037; 0.113] | 7/32/1 | 40 | 0.305 | 1.000 | 0.10 | chưa phân biệt được |
| chunk MRR | 0.570 | 0.677 | +0.106 | [0.007; 0.209] | 13/23/4 | 40 | 0.035 | 0.280 | 0.14 | xu hướng tốt hơn |
| Điều hit@1 | 0.475 | 0.650 | +0.175 | [0.050; 0.300] | 7/33/0 | 40 | 0.016 | 0.141 | 0.17 | xu hướng tốt hơn |
| Điều hit@5 | 0.900 | 0.950 | +0.050 | [-0.050; 0.150] | 3/36/1 | 40 | 0.625 | 1.000 | 0.14 | chưa phân biệt được |
| Điều recall@5 | 0.751 | 0.814 | +0.063 | [-0.029; 0.160] | 6/33/1 | 40 | 0.219 | 1.000 | 0.13 | chưa phân biệt được |
| ★ Điều MRR | 0.647 | 0.767 | +0.119 | [0.047; 0.205] | 12/27/1 | 40 | 0.002 | 0.002* | 0.11 | tốt hơn |

Tóm tắt (10 metric): tốt hơn 1 · xu hướng tốt hơn 3 · chưa phân biệt được 6 · xu hướng kém hơn 0 · kém hơn 0.
`thắng/hòa/thua` tính theo hướng có lợi cho dense+temporal (với metric `↓`, giảm là thắng). `★` = metric chính (p gốc, không hiệu chỉnh); với metric phụ, cột p (Holm) đã hiệu chỉnh đa so sánh; `*` = p cuối cùng < 0.05. `xu hướng` = CI của Δ loại 0 nhưng chưa qua kiểm định.

## Cách đọc

- Nếu CI của Δ chứa 0, dữ liệu hiện tại **chưa đủ** để nói hai hệ thống khác nhau; đó không phải bằng chứng chúng giống nhau.
- `MDE80`: hiệu nhỏ nhất mà cỡ mẫu và độ biến thiên hiện tại phát hiện được với power 80% (xấp xỉ chuẩn). Δ nhỏ hơn MDE80 rất khó khẳng định.
- Nhiều metric được xét cùng lúc nên một vài kết quả có p < 0.05 chỉ do ngẫu nhiên; dùng cột p (Holm) và chọn trước metric chính.
- Bootstrap 10000 lần lấy mẫu lại theo câu hỏi, seed 0 (kết quả lặp lại được).
