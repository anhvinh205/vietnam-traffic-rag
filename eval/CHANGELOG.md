# Changelog của bộ eval

## v0.3.1 (2026-11-24): Hoàn tất duyệt toàn bộ 76 câu hỏi
- Chuyển trạng thái toàn bộ 76 câu hỏi từ `draft_unreviewed` sang `reviewed`.
- Đã xác nhận mọi gold_refs, anchors, facts và không rò rỉ split dev/test. Bộ eval sẵn sàng dùng làm golden dataset để đánh giá và so sánh các phương pháp truy xuất.

## v0.3 (2026-11-24): sửa theo bản duyệt (đã kiểm từng nhận định với văn bản)
Sai thật của bản trước:
- **T18**: điểm đ khoản 1 Điều 50 NĐ 168 gốc đã có quy tắc "không trừ điểm khi GPLX đang trong thời hạn bị tước"; NĐ 238 (Điều 17) chỉ thêm ", giấy phép lái xe quốc tế". Bản cũ ghi sai "bổ sung bởi NĐ 238". Nay T18 hỏi mốc 01/03/2026 với gold NĐ 168 gốc; **T19** (mới) hỏi GPLX quốc tế sau 15/08/2026, gold NĐ 238 Điều 17.
- **T17**: giới hạn 04 giờ liên tục đã có ở bản gốc (cùng 10 giờ/ngày, 48 giờ/tuần), nên câu cũ không đo được thay đổi. Nay T17 (trước 01/07/2026: 10 giờ/ngày, 48 giờ/tuần, 04 giờ liên tục), **T20** (sau: dẫn chiếu Bộ luật Lao động, không còn số giờ ngày/tuần), **T21** (ngoại lệ bất khả kháng).
- **C10**: bản cũ nói thiết bị giám sát hành trình "hiệu lực từ 15/08/2026"; thực tế điểm c khoản 5 Điều 21 NĐ 168 gốc đã phạt từ 01/01/2025 (NĐ 238 chỉ mở rộng thêm xe đầu kéo, xe vận tải nội bộ). Bỏ phần đó khỏi facts và gold (câu chỉ hỏi camera quay tài xế); chỉ còn một câu nhắc đó là thiết bị khác.
- **C09**: độ tuổi lái xe nằm ở Điều 59 khoản 1 (a: 16 tuổi chỉ xe gắn máy; b: từ 18 tuổi cấp GPLX hạng A1 trở lên); Điều 56 khoản 1 điểm a thực ra nói về giấy tờ mang theo. Thay gold.
- **R06**: gold thiếu điểm d, đ, e; **N02/C04**: thiếu điểm b, c, d của khoản 16 Điều 6; **H03**: thiếu phần xe máy (Điều 7 khoản 6, 8, 9).
- **T06, T07, T08, C12**: thẩm quyền ở Điều 42/43/44 là của cá nhân, tổ chức gấp 02 lần (Điều 45 khoản 2): thêm "đối với cá nhân" vào câu hỏi và gold Điều 45 khoản 2. **C12** thêm giới hạn theo danh mục hành vi ở khoản 4 Điều 41.
- **C01**: bỏ gold ô tô kinh doanh vận tải (câu hỏi về xe máy). **C05**: bỏ gold Luật 118 Điều 7 khoản 3. **T12**: câu hỏi nêu rõ "kinh doanh vận tải hành khách", "không kể chỗ của người lái xe".
Lỗi kỹ thuật:
- Tách `facts` thành `anchors` (nguyên văn, phải có trong gold) và `facts` (phía câu trả lời, có cách viết thay thế; câu trả lời mẫu phải thoả chính facts của nó). 11 facts cũ bất công đã được sửa.
- Chia split theo thành phần liên thông trên chunk gold chung (trước đây chỉ gom theo `variant_of`, còn nhiều chunk nằm ở cả dev và test: D168 Đ6 k3 m, Luật 118/Luật 36 Điều 88 khoản 2, NĐ 238 Điều 42...). Hub được liệt kê tường minh: các điểm khoản 16 Điều 6 và khoản 13 Điều 7 (bảng tra cứu trừ điểm). Metrics hỗ trợ gold `diem: "*"`.
- Đổi dấu gạch ngang en-dash thành "-"; bỏ biến `U` không dùng.
Cần lưu ý: vì split đổi, mọi file run cũ (đã chạy trên split cũ) không còn so sánh được với eval hiện tại.

## v0.2 (2026-11-23): thêm 14 câu đời thường (C01–C14) do người dùng viết
- Đối chiếu từng "Đích" với corpus trước khi nhập; đáp án viết lại theo văn bản. Hai chỗ khác với ghi chú gốc:
  - **C01** ("quên đem bằng"): NĐ 168 chỉ có mức phạt riêng cho *không mang theo* GPLX với xe kinh doanh vận tải (Điều 18 khoản 2 điểm d: xe mô tô 200.000–300.000;
    khoản 3 điểm a: ô tô 300.000–400.000). Với xe máy không kinh doanh vận tải không thấy điều khoản riêng; Điều 48 khoản 3 quy định biên bản, tạm giữ phương tiện và
    việc không xử phạt nếu xuất trình trong thời hạn hẹn. Câu "giữ xe" được trả lời từ Điều 48 khoản 3 điểm a.
  - **C09** (học sinh 17 tuổi, xe 110cc): bổ sung tạm giữ phương tiện (Điều 48 khoản 1 điểm i nhắc điểm a khoản 4 Điều 18) và phạt chủ xe 8.000.000–10.000.000 đồng
    nếu giao xe/để cho người không đủ điều kiện (Điều 32 khoản 10); căn cứ độ tuổi lái xe ở Luật 36 Điều 56 khoản 1.
  - **C10** (camera quay tài xế): ngoài mốc 01/01/2028, đáp án phân biệt với thiết bị giám sát hành trình (đã bắt buộc, Điều 35 khoản 2 sau sửa).
- C13, C14 (nội dung giống chủ đề nhưng ngoài phạm vi): đã xác nhận corpus không có giá/nơi mua bảo hiểm và không có hướng dẫn nộp phạt trực tuyến
  (Điều 47 khoản 12 chỉ nói về việc *gửi quyết định xử phạt* qua cổng dịch vụ công); hai chunk này ghi vào `distractor_refs`.
- Schema thêm: `intent_type`, `variant_of`, `noise`, `distractor_refs`, `source`. Câu biến thể (C02→N01, C03→M01, C04→N02, C05/C06→T02, C07→T13, C08→T15, C10→T11, C11→T10)
  kế thừa split của câu gốc; validator báo lỗi nếu lệch.

## v0.1.1 (2026-11-23): làm rõ ghi chú O03
- Người duyệt chỉ ra Luật 118 còn có Điều 8 (sửa Luật Đường bộ). Giữ nguyên phạm vi v1 (corpus chưa có Luật 35/2024) nhưng nêu rõ giả định trong ghi chú O03,
  `configs/baseline.yaml` và README. Câu hỏi, đáp án, gold không đổi.

## v0.1 (2026-11-22): sửa căn cứ T05, bổ sung gold cho T04
- **T05**: ghi chú cũ lập luận "Luật 118 được thông qua trước 01/01/2026 nên mốc 01/07/2026 là mốc áp dụng". Lập luận này sai về pháp lý:
  ngày thông qua không quyết định hiệu lực. Căn cứ đúng: khoản 1 Điều 11 Luật 118/2025 cho cả luật có hiệu lực từ 01/07/2026, nhưng khoản 2 Điều 11
  cho điểm a khoản 20 Điều 7 (phần sửa Điều 88 khoản 2 Luật 36/2024, dời mốc khoản 3 Điều 10 từ 01/01/2026 sang 01/07/2026) hiệu lực sớm từ 01/01/2026.
  Nhờ đó việc dời mốc có hiệu lực trước khi mốc cũ đến. Đáp án (chưa có hiệu lực ngày 01/03/2026) không đổi; thay đổi: lập luận, gold_refs
  (thêm Điều 11 khoản 1, khoản 2 Luật 118 và Điều 88 khoản 2 gốc của Luật 36) và facts. Bỏ ghi chú "người duyệt cần xác nhận".
- **T04**: cùng cơ chế; thêm gold_ref Điều 88 khoản 2 gốc của Luật 36 và nêu rõ mốc cũ 01/01/2026 được sửa thành 01/07/2026.
- Phát hiện bởi người duyệt, kiểm chứng lại với văn bản (Luật 118 Điều 7 khoản 20 điểm a, Điều 11 khoản 1, 2; Luật 36 Điều 88 khoản 2).

## v0 (2026-11-22): bản nháp đầu, 59 câu
