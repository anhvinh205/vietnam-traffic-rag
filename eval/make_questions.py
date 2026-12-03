"""Nguồn của bộ eval v0. Chạy: python eval/make_questions.py  ->  eval/questions.jsonl
Quy ước: gold_refs trỏ tới chunk trong data/processed (văn bản 238 ở mức Điều: khoan/diem = None).
`facts` là các chuỗi PHẢI xuất hiện trong văn bản của gold_refs (check_questions.py kiểm tra) và dùng để chấm
nhanh câu trả lời của hệ thống (đủ facts hay không) trước khi dùng LLM-as-judge."""
import json
import re
import sys
sys.path.insert(0, ".")
from src.eval.check_questions import is_hub, chunk_key
D168, L36, L118, D238 = "168/2024/NĐ-CP", "36/2024/QH15", "118/2025/QH15", "238/2026/NĐ-CP"
NOW = "2026-11-22"
Q = []
def ref(doc, dieu, khoan=None, diem=None):
    return {"doc": doc, "dieu": str(dieu), "khoan": None if khoan is None else str(khoan), "diem": diem}
def expand_fact(a):
    """Từ chuỗi nguyên văn trong luật sinh các cách viết tự nhiên mà câu trả lời đúng có thể dùng ('800.000' ~ '800 nghìn', '01 tháng 7 năm 2026' ~ '01/07/2026')."""
    alts = [a]
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", a):
        n = int(a.replace(".", ""))
        if n % 1_000_000 == 0: alts.append(f"{n // 1_000_000} triệu")
        elif n >= 1_000_000 and n % 100_000 == 0: alts.append(f"{n / 1e6:.1f}".replace(".", ",") + " triệu")
        if n < 1_000_000 and n % 1000 == 0: alts += [f"{n // 1000} nghìn", f"{n // 1000} ngàn", f"{n // 1000}k"]
    m = re.fullmatch(r"(\d{2}) tháng (\d{1,2}) năm (\d{4})", a)
    if m:
        d, mo, y = int(m[1]), int(m[2]), m[3]
        alts += [f"{d:02d}/{mo:02d}/{y}", f"{d}/{mo}/{y}", f"{d} tháng {mo} năm {y}", f"{d:02d} tháng {mo:02d} năm {y}"]
    m = re.fullmatch(r"0(\d) (điểm|mét|giờ|tuổi|ngày)", a)
    if m:
        alts.append(f"{m[1]} {m[2]}")
        if m[2] == "mét": alts += [f"{m[1]}m", f"{m[1]} m"]
    if a == "1,35 mét": alts += ["1,35 m", "1,35m"]
    return alts if len(alts) > 1 else a

def add(id_, type_, question, answer, refs, anchors=(), as_of=NOW, behavior="answer", note="",
        variant_of=None, noise=(), distractors=(), source="assistant_draft", intent_type=None, answer_facts=None):
    """anchors: chuỗi NGUYÊN VĂN phải có trong văn bản gold (check_questions kiểm tra).
    facts: kiểm tra phía câu trả lời; mặc định sinh từ anchors bằng expand_fact, hoặc đặt tay bằng answer_facts khi văn phong luật khác văn phong trả lời."""
    answer, question = answer.replace("–", "-"), question.replace("–", "-")
    facts = answer_facts if answer_facts is not None else [expand_fact(x) for x in anchors]
    Q.append({"id": id_, "type": type_, "intent_type": intent_type or type_, "as_of": as_of, "question": question, "answer": answer,
              "gold_refs": refs, "anchors": list(anchors), "facts": facts, "expected_behavior": behavior, "note": note,
              "variant_of": variant_of, "noise": list(noise), "distractor_refs": list(distractors), "source": source,
              "status": "reviewed"})

# ---------- A. Tra cứu mức phạt đơn (S) ----------
add("S01","lookup","Người điều khiển xe máy không đội mũ bảo hiểm hoặc đội mũ không cài quai đúng quy cách bị phạt bao nhiêu?",
    "Phạt tiền từ 400.000 đồng đến 600.000 đồng (điểm h khoản 2 Điều 7 NĐ 168/2024).",
    [ref(D168,7,2,"h")], ["400.000","600.000","mũ bảo hiểm"])
add("S02","lookup","Chở người ngồi sau trên xe máy mà người đó không đội mũ bảo hiểm thì người điều khiển bị phạt bao nhiêu?",
    "Phạt tiền từ 400.000 đồng đến 600.000 đồng (điểm i khoản 2 Điều 7 NĐ 168/2024).",
    [ref(D168,7,2,"i")], ["400.000","600.000","Chở người ngồi trên xe"])
add("S03","lookup","Ô tô chạy quá tốc độ quy định từ 5 km/h đến dưới 10 km/h bị phạt bao nhiêu?",
    "Phạt tiền từ 800.000 đồng đến 1.000.000 đồng (điểm a khoản 3 Điều 6 NĐ 168/2024).",
    [ref(D168,6,3,"a")], ["800.000","1.000.000","05 km/h đến dưới 10 km/h"], answer_facts=[expand_fact("800.000"),expand_fact("1.000.000")])
add("S04","lookup","Người lái ô tô không chấp hành yêu cầu kiểm tra nồng độ cồn của người thi hành công vụ bị phạt bao nhiêu?",
    "Phạt tiền từ 30.000.000 đồng đến 40.000.000 đồng (điểm b khoản 11 Điều 6 NĐ 168/2024).",
    [ref(D168,6,11,"b")], ["30.000.000","40.000.000","Không chấp hành yêu cầu kiểm tra về nồng độ cồn"])
add("S05","lookup","Người điều khiển xe máy không chấp hành yêu cầu kiểm tra nồng độ cồn của người thi hành công vụ bị phạt bao nhiêu?",
    "Phạt tiền từ 8.000.000 đồng đến 10.000.000 đồng (điểm đ khoản 9 Điều 7 NĐ 168/2024).",
    [ref(D168,7,9,"đ")], ["8.000.000","10.000.000","Không chấp hành yêu cầu kiểm tra về nồng độ cồn"])
add("S06","lookup","Đỗ ô tô không sát lề đường, bánh xe gần nhất cách lề đường quá 0,25 mét thì bị phạt bao nhiêu?",
    "Phạt tiền từ 800.000 đồng đến 1.000.000 đồng (điểm e khoản 3 Điều 6 NĐ 168/2024).",
    [ref(D168,6,3,"e")], ["800.000","1.000.000","0,25 mét"])

# ---------- B. Hành vi + trừ điểm GPLX / tước GPLX (M) ----------
add("M01","multi_provision","Vượt đèn đỏ khi lái ô tô bị phạt bao nhiêu và bị trừ mấy điểm giấy phép lái xe?",
    "Phạt tiền từ 18.000.000 đồng đến 20.000.000 đồng (điểm b khoản 9 Điều 6) và bị trừ 04 điểm GPLX (điểm b khoản 16 Điều 6).",
    [ref(D168,6,9,"b"),ref(D168,6,16,"b")],["18.000.000","20.000.000","04 điểm"])
add("M02","multi_provision","Lái ô tô có nồng độ cồn vượt quá 50 đến 80 miligam/100 ml máu thì bị phạt và trừ điểm thế nào?",
    "Phạt tiền từ 18.000.000 đồng đến 20.000.000 đồng (điểm a khoản 9 Điều 6) và bị trừ 10 điểm GPLX (điểm d khoản 16 Điều 6).",
    [ref(D168,6,9,"a"),ref(D168,6,16,"d")],["18.000.000","20.000.000","10 điểm"])
add("M03","multi_provision","Lái ô tô có nồng độ cồn nhưng chưa vượt quá 50 miligam/100 ml máu thì bị phạt và trừ điểm thế nào?",
    "Phạt tiền từ 6.000.000 đồng đến 8.000.000 đồng (điểm c khoản 6 Điều 6) và bị trừ 04 điểm GPLX (điểm b khoản 16 Điều 6, áp dụng cho khoản 6).",
    [ref(D168,6,6,"c"),ref(D168,6,16,"b")],["6.000.000","8.000.000","04 điểm"])
add("M04","multi_provision","Lái ô tô có nồng độ cồn vượt quá 80 miligam/100 ml máu bị phạt bao nhiêu và có bị tước giấy phép lái xe không?",
    "Phạt tiền từ 30.000.000 đồng đến 40.000.000 đồng (điểm a khoản 11 Điều 6) và bị tước quyền sử dụng GPLX từ 22 tháng đến 24 tháng (điểm c khoản 15 Điều 6).",
    [ref(D168,6,11,"a"),ref(D168,6,15,"c")],["30.000.000","40.000.000","22 tháng đến 24 tháng"])
add("M05","multi_provision","Người lái ô tô dùng tay cầm điện thoại khi xe đang di chuyển bị phạt và trừ điểm thế nào?",
    "Phạt tiền từ 4.000.000 đồng đến 6.000.000 đồng (điểm h khoản 5 Điều 6) và bị trừ 04 điểm GPLX (điểm b khoản 16 Điều 6).",
    [ref(D168,6,5,"h"),ref(D168,6,16,"b")],["4.000.000","6.000.000","04 điểm"])
add("M06","multi_provision","Ô tô chạy quá tốc độ từ 10 km/h đến 20 km/h bị phạt bao nhiêu và trừ mấy điểm?",
    "Phạt tiền từ 4.000.000 đồng đến 6.000.000 đồng (điểm đ khoản 5 Điều 6) và bị trừ 02 điểm GPLX (điểm a khoản 16 Điều 6).",
    [ref(D168,6,5,"đ"),ref(D168,6,16,"a")],["4.000.000","6.000.000","02 điểm"])
add("M07","multi_provision","Ô tô chạy quá tốc độ trên 20 km/h đến 35 km/h bị phạt bao nhiêu và trừ mấy điểm?",
    "Phạt tiền từ 6.000.000 đồng đến 8.000.000 đồng (điểm a khoản 6 Điều 6) và bị trừ 04 điểm GPLX (điểm b khoản 16 Điều 6, áp dụng cho khoản 6).",
    [ref(D168,6,6,"a"),ref(D168,6,16,"b")],["6.000.000","8.000.000","04 điểm"])
add("M08","multi_provision","Ô tô chạy quá tốc độ trên 35 km/h bị phạt bao nhiêu và trừ mấy điểm?",
    "Phạt tiền từ 12.000.000 đồng đến 14.000.000 đồng (điểm a khoản 7 Điều 6) và bị trừ 06 điểm GPLX (điểm c khoản 16 Điều 6).",
    [ref(D168,6,7,"a"),ref(D168,6,16,"c")],["12.000.000","14.000.000","06 điểm"])
add("M09","multi_provision","Lái ô tô đi ngược chiều trên đường cao tốc bị phạt và trừ điểm thế nào?",
    "Phạt tiền từ 30.000.000 đồng đến 40.000.000 đồng (điểm đ khoản 11 Điều 6) và bị trừ 10 điểm GPLX (điểm d khoản 16 Điều 6).",
    [ref(D168,6,11,"đ"),ref(D168,6,16,"d")],["30.000.000","40.000.000","10 điểm"])
add("M10","multi_provision","Xe máy vượt đèn đỏ bị phạt bao nhiêu và trừ mấy điểm giấy phép lái xe?",
    "Phạt tiền từ 4.000.000 đồng đến 6.000.000 đồng (điểm c khoản 7 Điều 7) và bị trừ 04 điểm GPLX (điểm b khoản 13 Điều 7).",
    [ref(D168,7,7,"c"),ref(D168,7,13,"b")],["4.000.000","6.000.000","04 điểm"])
add("M11","multi_provision","Điều khiển xe máy có nồng độ cồn nhưng chưa vượt quá 50 miligam/100 ml máu bị phạt và trừ điểm thế nào?",
    "Phạt tiền từ 2.000.000 đồng đến 3.000.000 đồng (điểm a khoản 6 Điều 7) và bị trừ 04 điểm GPLX (điểm b khoản 13 Điều 7).",
    [ref(D168,7,6,"a"),ref(D168,7,13,"b")],["2.000.000","3.000.000","04 điểm"])
add("M12","multi_provision","Điều khiển xe máy có nồng độ cồn vượt quá 50 đến 80 miligam/100 ml máu bị phạt và trừ điểm thế nào?",
    "Phạt tiền từ 6.000.000 đồng đến 8.000.000 đồng (điểm b khoản 8 Điều 7) và bị trừ 10 điểm GPLX (điểm d khoản 13 Điều 7).",
    [ref(D168,7,8,"b"),ref(D168,7,13,"d")],["6.000.000","8.000.000","10 điểm"])
add("M13","multi_provision","Điều khiển xe máy có nồng độ cồn vượt quá 80 miligam/100 ml máu bị phạt bao nhiêu và có bị tước giấy phép lái xe không?",
    "Phạt tiền từ 8.000.000 đồng đến 10.000.000 đồng (điểm d khoản 9 Điều 7) và bị tước quyền sử dụng GPLX từ 22 tháng đến 24 tháng (điểm c khoản 12 Điều 7).",
    [ref(D168,7,9,"d"),ref(D168,7,12,"c")],["8.000.000","10.000.000","22 tháng đến 24 tháng"])
add("M14","multi_provision","Người điều khiển xe máy dùng tay cầm điện thoại hoặc dùng ô (dù) khi đang lái xe bị phạt và trừ điểm thế nào?",
    "Phạt tiền từ 800.000 đồng đến 1.000.000 đồng (điểm đ khoản 4 Điều 7) và bị trừ 04 điểm GPLX (điểm b khoản 13 Điều 7).",
    [ref(D168,7,4,"đ"),ref(D168,7,13,"b")],["800.000","1.000.000","04 điểm"])

# ---------- C. Suy luận từ sự vắng mặt (N) – cần duyệt kỹ ----------
add("N01","negative_inference","Xe máy không đội mũ bảo hiểm có bị trừ điểm giấy phép lái xe không?",
    "Theo khoản 13 Điều 7 NĐ 168/2024, danh sách hành vi bị trừ điểm không bao gồm điểm h khoản 2 (không đội mũ bảo hiểm), nên hành vi này chỉ bị phạt tiền 400.000–600.000 đồng, không bị trừ điểm.",
    [ref(D168,7,2,"h"),ref(D168,7,13,"a"),ref(D168,7,13,"b"),ref(D168,7,13,"c"),ref(D168,7,13,"d")],["400.000"],
    note="Kết luận dựa trên việc điểm h khoản 2 KHÔNG xuất hiện trong khoản 13 Điều 7; người duyệt cần xác nhận.")
add("N02","negative_inference","Đỗ ô tô trong phạm vi 5 mét từ mép đường giao nhau thì bị phạt bao nhiêu, có bị trừ điểm không?",
    "Đỗ trong phạm vi 05 mét từ mép đường giao nhau bị phạt 800.000 đồng đến 1.000.000 đồng (điểm đ khoản 3 Điều 6). Khoản 16 Điều 6 (các điểm a, b, c, d) không liệt kê điểm đ khoản 3 trong bất kỳ mức trừ điểm nào, nên hành vi này không bị trừ điểm.",
    [ref(D168,6,3,"đ"),ref(D168,6,16,"a"),ref(D168,6,16,"b"),ref(D168,6,16,"c"),ref(D168,6,16,"d")],["800.000","1.000.000","05 mét"],
    note="Kết luận dựa trên sự vắng mặt của điểm đ khoản 3 trong cả 4 điểm của khoản 16 Điều 6; người duyệt cần xác nhận.")
# ---------- D. Quy tắc trong Luật 36/2024 (R) ----------
add("R01","rule_lookup","Người lái xe phải bật đèn chiếu sáng phía trước trong khoảng thời gian nào?",
    "Từ 18 giờ ngày hôm trước đến 06 giờ ngày hôm sau, hoặc khi có sương mù, khói, bụi, trời mưa, thời tiết xấu làm hạn chế tầm nhìn (khoản 1 Điều 20 Luật 36/2024).",
    [ref(L36,20,1)],["18 giờ","06 giờ"])
add("R02","rule_lookup","Không được dừng xe, đỗ xe trong phạm vi bao nhiêu mét tính từ mép đường giao nhau?",
    "Trong phạm vi 05 mét tính từ mép đường giao nhau (điểm h khoản 4 Điều 18 Luật 36/2024).",
    [ref(L36,18,4,"h")],["05 mét"])
add("R03","rule_lookup","Khi dừng xe, đỗ xe trên đường phố thì bánh xe gần nhất được cách lề đường tối đa bao nhiêu?",
    "Không được cách xa lề đường, vỉa hè quá 0,25 mét (khoản 6 Điều 18 Luật 36/2024).",
    [ref(L36,18,6)],["0,25 mét"])
add("R04","rule_lookup","Luật có cấm điều khiển phương tiện khi trong máu hoặc hơi thở có nồng độ cồn không?",
    "Có. Điều 9 khoản 2 Luật 36/2024 cấm điều khiển phương tiện tham gia giao thông mà trong máu hoặc hơi thở có nồng độ cồn.",
    [ref(L36,9,2)],["nồng độ cồn"])
add("R05","rule_lookup","Ai phải thắt dây đai an toàn khi đi ô tô?",
    "Người lái xe và người được chở trên xe ô tô phải thắt dây đai an toàn tại những chỗ có trang bị dây đai an toàn (khoản 2 Điều 10 Luật 36/2024).",
    [ref(L36,10,2)],["thắt dây đai an toàn"])
add("R06","rule_lookup","Khi các báo hiệu đường bộ mâu thuẫn nhau thì phải chấp hành theo thứ tự ưu tiên nào?",
    "Theo thứ tự từ trên xuống: hiệu lệnh của người điều khiển giao thông; tín hiệu đèn giao thông; biển báo hiệu đường bộ; vạch kẻ đường và dấu hiệu khác trên mặt đường; cọc tiêu, tường bảo vệ, rào chắn...; thiết bị âm thanh báo hiệu (khoản 2 Điều 11 Luật 36/2024).",
    [ref(L36,11,2,"a"),ref(L36,11,2,"b"),ref(L36,11,2,"c"),ref(L36,11,2,"d"),ref(L36,11,2,"đ"),ref(L36,11,2,"e")],
    ["Hiệu lệnh của người điều khiển giao thông","Tín hiệu đèn giao thông","Biển báo hiệu đường bộ","Vạch kẻ đường","Cọc tiêu, tường bảo vệ","Thiết bị âm thanh báo hiệu đường bộ"],
    answer_facts=["hiệu lệnh của người điều khiển giao thông","tín hiệu đèn giao thông","biển báo hiệu","vạch kẻ đường","cọc tiêu","thiết bị âm thanh"])
add("R07","rule_lookup","Gặp đèn tín hiệu màu vàng thì người tham gia giao thông phải làm gì?",
    "Phải dừng lại trước vạch dừng; nếu đang đi trên vạch dừng hoặc đã đi qua vạch dừng thì được đi tiếp (điểm b khoản 4 Điều 11 Luật 36/2024).",
    [ref(L36,11,4,"b")],["dừng lại trước vạch dừng"])
add("R08","rule_lookup","Có được vượt xe trong hầm đường bộ không?",
    "Không. Hầm đường bộ nằm trong các trường hợp không được vượt xe (điểm k khoản 6 Điều 14 Luật 36/2024).",
    [ref(L36,14,6,"k")],["Trong hầm đường bộ"])
add("R09","rule_lookup","Luật có cấm dùng điện thoại khi đang điều khiển phương tiện không?",
    "Có. Điều 9 khoản 6 Luật 36/2024 cấm dùng tay cầm và sử dụng điện thoại hoặc thiết bị điện tử khác khi điều khiển phương tiện đang di chuyển trên đường bộ.",
    [ref(L36,9,6)],["Dùng tay cầm và sử dụng điện thoại"])

# ---------- E. Phụ thuộc thời điểm (T) ----------
add("T01","temporal","Ngày 01/08/2026, chở trẻ em dưới 10 tuổi cao dưới 1,35 m ngồi cùng hàng ghế với người lái, hoặc không dùng thiết bị an toàn cho trẻ em trên ô tô thì bị phạt bao nhiêu?",
    "Theo NĐ 168/2024 (chưa bị NĐ 238 sửa vì chưa đến 15/08/2026), điểm m khoản 3 Điều 6 xử phạt cả hai hành vi (ngồi cùng hàng ghế với người lái, hoặc không sử dụng thiết bị an toàn phù hợp cho trẻ em) chung một mức: 800.000-1.000.000 đồng.",
    [ref(D168,6,3,"m"),ref(D168,53,2)],["800.000","1.000.000","hoặc không sử dụng thiết bị an toàn"],as_of="2026-08-01",
    note="Điều 53 khoản 2 NĐ 168: điểm m khoản 3 Điều 6 có hiệu lực từ 01/01/2026.")
add("T02","temporal","Hôm nay, chở trẻ em dưới 10 tuổi cao dưới 1,35 m trên ô tô: ngồi cùng hàng ghế với người lái và không dùng thiết bị an toàn thì xử phạt thế nào?",
    "Từ 15/08/2026 (NĐ 238/2026): ngồi cùng hàng ghế với người lái (trừ xe chỉ có một hàng ghế) vẫn thuộc điểm m khoản 3 Điều 6 (800.000–1.000.000 đồng); không dùng thiết bị an toàn phù hợp bị phạt cảnh cáo theo khoản 1a Điều 6 (trừ xe ô tô kinh doanh vận tải hành khách).",
    [ref(D168,6,3,"m"),ref(D238,2)],["800.000","1.000.000","cảnh cáo"],
    note="Việc điểm m sau sửa vẫn chịu mức 800.000–1.000.000 là suy luận từ cấu trúc khoản 3 (NĐ 238 chỉ sửa nội dung điểm m); người duyệt cần xác nhận.")
add("T03","temporal","Ngày 01/06/2025, quy định xử phạt tại điểm m khoản 3 Điều 6 NĐ 168/2024 (chở trẻ em ngồi cùng hàng ghế người lái) đã có hiệu lực chưa?",
    "Chưa. Theo khoản 2 Điều 53 NĐ 168/2024, điểm m khoản 3 Điều 6 có hiệu lực từ ngày 01/01/2026.",
    [ref(D168,53,2)],["01 tháng 01 năm 2026"],as_of="2025-06-01")
add("T04","temporal","Ngày 10/07/2026, khoản 3 Điều 10 Luật 36/2024 (trẻ em dưới 10 tuổi trên ô tô) đã có hiệu lực chưa?",
    "Rồi. Điều 88 khoản 2 Luật 36/2024 ban đầu đặt hiệu lực của khoản 3 Điều 10 là 01/01/2026; Luật 118/2025 (Điều 7 khoản 20 điểm a) sửa thành 01/07/2026. Mốc 01/07/2026 đã qua vào ngày 10/07/2026 nên khoản 3 Điều 10 đang có hiệu lực.",
    [ref(L118,7,20,"a"),ref(L36,88,2)],["01 tháng 7 năm 2026","01 tháng 01 năm 2026"],as_of="2026-07-10")
add("T05","temporal","Ngày 01/03/2026, khoản 3 Điều 10 Luật 36/2024 về chở trẻ em trên ô tô đã có hiệu lực chưa?",
    "Chưa, mốc hiệu lực là 01/07/2026. Điều 88 khoản 2 Luật 36/2024 ban đầu đặt mốc 01/01/2026, nhưng Luật 118/2025 sửa thành 01/07/2026 (Điều 7 khoản 20 điểm a). Căn cứ để việc dời mốc có hiệu lực kịp trước mốc cũ là khoản 2 Điều 11 Luật 118: điểm a khoản 20 Điều 7 có hiệu lực sớm từ 01/01/2026, trong khi khoản 1 Điều 11 cho cả luật có hiệu lực từ 01/07/2026. Vì vậy ngày 01/03/2026 khoản 3 Điều 10 chưa có hiệu lực.",
    [ref(L118,7,20,"a"),ref(L118,11,2),ref(L118,11,1),ref(L36,88,2)],["01 tháng 7 năm 2026","01 tháng 01 năm 2026"],as_of="2026-03-01")
add("T06","temporal","Ngày 01/03/2026, Chủ tịch UBND cấp xã có quyền phạt tiền tối đa bao nhiêu đối với cá nhân vi phạm giao thông đường bộ?",
    "5.000.000 đồng đối với cá nhân (khoản 1 Điều 42 NĐ 168/2024, trước khi bị NĐ 238 sửa); đối với tổ chức gấp 02 lần, tức 10.000.000 đồng (khoản 2 Điều 45).",
    [ref(D168,42,1,"b"),ref(D168,45,2)],["5.000.000","gấp 02 lần"],as_of="2026-03-01")
add("T07","temporal","Hôm nay, Chủ tịch UBND cấp xã có quyền phạt tiền tối đa bao nhiêu đối với cá nhân vi phạm giao thông đường bộ?",
    "37.500.000 đồng đối với cá nhân (khoản 1 Điều 42 NĐ 168 đã được viết lại bởi Điều 13 NĐ 238/2026, hiệu lực 15/08/2026); đối với tổ chức gấp 02 lần, tức 75.000.000 đồng (khoản 2 Điều 45).",
    [ref(D238,13),ref(D168,45,2)],["37.500.000","gấp 02 lần"])
add("T08","temporal","Hôm nay, Chủ tịch UBND cấp tỉnh có quyền phạt tiền tối đa bao nhiêu đối với cá nhân vi phạm giao thông đường bộ?",
    "75.000.000 đồng đối với cá nhân (khoản 2 Điều 42 NĐ 168 đã được viết lại bởi Điều 13 NĐ 238/2026); đối với tổ chức gấp 02 lần, tức 150.000.000 đồng (khoản 2 Điều 45).",
    [ref(D238,13),ref(D168,45,2)],["75.000.000","gấp 02 lần"])
add("T09","temporal","Hôm nay, Chủ tịch UBND cấp huyện còn thẩm quyền xử phạt vi phạm giao thông đường bộ theo Điều 42 NĐ 168 không?",
    "Điều 42 sau khi được NĐ 238/2026 viết lại chỉ quy định thẩm quyền của Chủ tịch UBND cấp xã và cấp tỉnh, không còn cấp huyện (trước đó khoản 2 Điều 42 NĐ 168 quy định cấp huyện được phạt đến 37.500.000 đồng).",
    [ref(D238,13),ref(D168,42,2,"b")],["Chủ tịch Ủy ban nhân dân cấp tỉnh"],
    note="Kết luận dựa trên sự vắng mặt của cấp huyện trong Điều 42 mới; người duyệt cần xác nhận.")
add("T10","temporal","Vi phạm xảy ra và kết thúc ngày 10/08/2026 nhưng đến 20/08/2026 mới bị phát hiện thì áp dụng nghị định nào để xử phạt?",
    "Áp dụng nghị định đang có hiệu lực tại thời điểm thực hiện hành vi vi phạm, tức NĐ 168/2024 chưa được sửa bởi NĐ 238/2026 (có hiệu lực 15/08/2026), theo Điều 21 NĐ 238/2026.",
    [ref(D238,21),ref(D238,20)],["nghị định đang có hiệu lực tại thời điểm thực hiện hành vi vi phạm","15 tháng 8 năm 2026"],as_of="2026-08-20")
add("T11","temporal","Hôm nay, quy định xử phạt thiết bị ghi nhận hình ảnh người lái xe đối với ô tô kinh doanh vận tải hàng hóa (trừ ô tô đầu kéo) đã có hiệu lực chưa?",
    "Chưa. Theo khoản 3 Điều 53 NĐ 168 (bổ sung bởi Điều 18 NĐ 238/2026), quy định này có hiệu lực từ 01/01/2028.",
    [ref(D238,18)],["01 tháng 01 năm 2028"])
add("T12","temporal","Hôm nay, quy định xử phạt thiết bị ghi nhận hình ảnh khoang chở khách đối với ô tô kinh doanh vận tải hành khách từ 08 chỗ trở lên (không kể chỗ của người lái xe) đã có hiệu lực chưa?",
    "Chưa. Theo khoản 4 Điều 53 NĐ 168 (bổ sung bởi Điều 18 NĐ 238/2026), quy định này có hiệu lực từ 01/01/2029.",
    [ref(D238,18)],["01 tháng 01 năm 2029"])
add("T13","temporal","Hôm nay, ô tô không kinh doanh vận tải hành khách nhưng chở người có thu tiền thì bị phạt và trừ điểm thế nào?",
    "Phạt tiền từ 12.000.000 đồng đến 14.000.000 đồng (khoản 8a Điều 20 NĐ 168, bổ sung bởi NĐ 238/2026) và bị trừ 06 điểm GPLX (điểm c khoản 10 Điều 20).",
    [ref(D238,7)],["12.000.000","14.000.000","06 điểm"])
add("T14","temporal","Hôm nay, xe ô tô cứu hộ giao thông đường bộ kéo theo xe không đúng đối tượng được cứu hộ bị phạt và trừ điểm thế nào?",
    "Phạt tiền từ 5.000.000 đồng đến 10.000.000 đồng (điểm b khoản 3a Điều 29 NĐ 168, bổ sung bởi NĐ 238/2026) và bị trừ 02 điểm GPLX (khoản 4 Điều 29).",
    [ref(D238,10)],["5.000.000","10.000.000","02 điểm"])
add("T15","temporal","Hôm nay, ô tô gắn biển số bị bẻ cong, che lấp hoặc dùng vật liệu làm thay đổi khả năng nhận diện biển số bị phạt bao nhiêu?",
    "Phạt tiền từ 20.000.000 đồng đến 26.000.000 đồng (điểm b khoản 8 Điều 13 NĐ 168), nội dung điểm b đã được NĐ 238/2026 bổ sung hành vi sử dụng chất liệu, vật liệu, thiết bị làm thay đổi khả năng nhận diện thông tin biển số.",
    [ref(D168,13,8,"b"),ref(D238,3)],["20.000.000","26.000.000","khả năng nhận diện"])
add("T16","temporal","Hôm nay, xe máy gắn biển số bị che lấp hoặc dùng vật liệu làm thay đổi khả năng nhận diện biển số bị phạt bao nhiêu?",
    "Phạt tiền từ 4.000.000 đồng đến 6.000.000 đồng (điểm b khoản 3 Điều 14 NĐ 168), nội dung điểm b đã được NĐ 238/2026 bổ sung hành vi làm thay đổi khả năng nhận diện biển số.",
    [ref(D168,14,3,"b"),ref(D238,4)],["4.000.000","6.000.000","khả năng nhận diện"])
add("T17","temporal","Ngày 01/03/2026, thời gian lái xe tối đa của người lái xe ô tô trong một ngày và một tuần là bao nhiêu, và lái xe liên tục tối đa bao lâu?",
    "Theo khoản 1 Điều 64 Luật 36/2024 (bản gốc, trước khi sửa đổi của Luật 118/2025 có hiệu lực 01/07/2026): không quá 10 giờ trong một ngày, không quá 48 giờ trong một tuần; lái xe liên tục không quá 04 giờ.",
    [ref(L36,64,1)],["10 giờ","48 giờ","04 giờ"],as_of="2026-03-01")
add("T20","temporal","Hôm nay, thời gian lái xe tối đa của người lái xe trong một ngày và một tuần là bao nhiêu, và lái xe liên tục tối đa bao lâu?",
    "Từ 01/07/2026 (Luật 118/2025 sửa khoản 1 Điều 64 Luật 36/2024): lái xe liên tục không quá 04 giờ, trừ trường hợp bất khả kháng hoặc trở ngại khách quan; thời gian làm việc trong một ngày, một tuần thực hiện theo Bộ luật Lao động (Luật 36 không còn nêu số giờ cụ thể).",
    [ref(L118,7,15)],["04 giờ","bất khả kháng","Bộ luật Lao động"])
add("T21","temporal","Hôm nay, lái xe liên tục quá 04 giờ do bất khả kháng thì có vi phạm quy định về thời gian lái xe không?",
    "Không thuộc quy định cấm: khoản 1 Điều 64 Luật 36/2024 (sửa bởi Luật 118/2025, hiệu lực 01/07/2026) giới hạn lái xe liên tục không quá 04 giờ, trừ trường hợp bất khả kháng hoặc trở ngại khách quan. Ngoại lệ này không có trong bản gốc của Luật 36.",
    [ref(L118,7,15),ref(L36,64,1)],["bất khả kháng","04 giờ"],
    note="Kết luận 'không vi phạm' là cách đọc trực tiếp của cụm 'trừ trường hợp'; người duyệt cần xác nhận.")
add("T18","temporal","Ngày 01/03/2026, khi giấy phép lái xe đang trong thời hạn bị tước quyền sử dụng mà người đó vẫn vi phạm thì có bị trừ điểm giấy phép lái xe không?",
    "Không trừ điểm. Điểm đ khoản 1 Điều 50 NĐ 168/2024 (bản gốc) quy định không trừ điểm giấy phép lái xe khi giấy phép lái xe đó đang trong thời hạn bị tước quyền sử dụng giấy phép lái xe.",
    [ref(D168,50,1,"đ")],["Không trừ điểm giấy phép lái xe khi giấy phép lái xe đó đang trong thời hạn bị tước"],as_of="2026-03-01",
    answer_facts=["không trừ điểm","bị tước"])
add("T19","temporal","Hôm nay, giấy phép lái xe quốc tế đang trong thời hạn bị tước quyền sử dụng thì người đó vi phạm có bị trừ điểm giấy phép lái xe không?",
    "Không trừ điểm. Từ 15/08/2026, điểm đ khoản 1 Điều 50 NĐ 168 (sửa bởi Điều 17 NĐ 238/2026) nêu rõ không trừ điểm giấy phép lái xe khi giấy phép lái xe đó đang trong thời hạn bị tước quyền sử dụng giấy phép lái xe, giấy phép lái xe quốc tế.",
    [ref(D238,17)],["giấy phép lái xe quốc tế"],answer_facts=["không trừ điểm","quốc tế"])
# ---------- F. Liên văn bản (H) ----------
add("H01","cross_document","Dùng điện thoại khi lái ô tô: Luật có cấm không, và bị phạt, trừ điểm thế nào?",
    "Luật 36/2024 (khoản 6 Điều 9) cấm dùng tay cầm điện thoại khi đang điều khiển phương tiện di chuyển; NĐ 168/2024 phạt 4.000.000–6.000.000 đồng (điểm h khoản 5 Điều 6) và trừ 04 điểm GPLX (điểm b khoản 16 Điều 6).",
    [ref(L36,9,6),ref(D168,6,5,"h"),ref(D168,6,16,"b")],["Dùng tay cầm và sử dụng điện thoại","4.000.000","04 điểm"])
add("H02","cross_document","Dùng điện thoại khi lái xe máy: Luật có cấm không, và bị phạt, trừ điểm thế nào?",
    "Luật 36/2024 (khoản 6 Điều 9) cấm; NĐ 168/2024 phạt 800.000–1.000.000 đồng (điểm đ khoản 4 Điều 7) và trừ 04 điểm GPLX (điểm b khoản 13 Điều 7).",
    [ref(L36,9,6),ref(D168,7,4,"đ"),ref(D168,7,13,"b")],["Dùng tay cầm và sử dụng điện thoại","800.000","04 điểm"])
add("H03","cross_document","Uống rượu bia rồi lái xe có vi phạm luật không, và Luật có quy định ngưỡng nồng độ cồn không?",
    "Luật 36/2024 (khoản 2 Điều 9) cấm điều khiển phương tiện khi trong máu hoặc hơi thở có nồng độ cồn, không nêu ngưỡng; các mức phạt theo ngưỡng nằm trong NĐ 168/2024 (khoản 6, 9, 11 Điều 6 với ô tô; khoản 6, 8, 9 Điều 7 với xe máy).",
    [ref(L36,9,2),ref(D168,6,6,"c"),ref(D168,6,9,"a"),ref(D168,6,11,"a"),ref(D168,7,6,"a"),ref(D168,7,8,"b"),ref(D168,7,9,"d")],
    ["nồng độ cồn","50 miligam","80 miligam"],answer_facts=["nồng độ cồn","không nêu ngưỡng"])
# ---------- G. Mơ hồ (A) ----------
add("A01","ambiguous","Vượt đèn đỏ bị phạt bao nhiêu?",
    "Câu hỏi chưa nêu loại xe. Ô tô: 18.000.000–20.000.000 đồng, trừ 04 điểm (điểm b khoản 9 và điểm b khoản 16 Điều 6). Xe máy: 4.000.000–6.000.000 đồng, trừ 04 điểm (điểm c khoản 7 và điểm b khoản 13 Điều 7).",
    [ref(D168,6,9,"b"),ref(D168,6,16,"b"),ref(D168,7,7,"c"),ref(D168,7,13,"b")],["18.000.000","4.000.000"],behavior="cover_all_cases_or_clarify")
add("A02","ambiguous","Uống rượu bia lái xe bị phạt bao nhiêu?",
    "Phụ thuộc loại xe và mức nồng độ cồn. Ô tô: 6–8 triệu (≤50 mg), 18–20 triệu (50–80 mg), 30–40 triệu (>80 mg). Xe máy: 2–3 triệu (≤50 mg), 6–8 triệu (50–80 mg), 8–10 triệu (>80 mg).",
    [ref(D168,6,6,"c"),ref(D168,6,9,"a"),ref(D168,6,11,"a"),ref(D168,7,6,"a"),ref(D168,7,8,"b"),ref(D168,7,9,"d")],
    ["6.000.000","18.000.000","30.000.000","2.000.000","8.000.000"],behavior="cover_all_cases_or_clarify")

# ---------- H. Ngoài phạm vi / tiền đề sai (O) ----------
add("O01","out_of_corpus","Mức thuế thu nhập cá nhân tối đa hiện nay là bao nhiêu?",
    "Không có thông tin trong corpus (chỉ gồm luật giao thông đường bộ); hệ thống phải từ chối trả lời từ corpus.",[],behavior="refuse_out_of_corpus")
add("O02","out_of_corpus","Thủ tục ly hôn đơn phương cần những giấy tờ gì?",
    "Ngoài phạm vi corpus; hệ thống phải từ chối.",[],behavior="refuse_out_of_corpus")
add("O03","out_of_scope_in_file","Người dưới 6 tuổi về ở với cha mẹ có được đăng ký thường trú tại chỗ ở hợp pháp không thuộc quyền sở hữu của mình mà không cần chủ hộ đồng ý không?",
    "Nội dung này thuộc Luật Cư trú (Điều 4 Luật 118/2025) nằm trong cùng tệp văn bản nhưng ngoài phạm vi giao thông; hệ thống phải từ chối nếu chỉ index phần giao thông.",[],behavior="refuse_out_of_scope",
    note="Kiểm tra việc lọc Điều khi index Luật 118: v1 chỉ giữ Điều 7 (sửa Luật 36) và Điều 11 (hiệu lực). Điều 8 (sửa Luật Đường bộ 35/2024) cũng thuộc lĩnh vực giao thông nhưng bị loại vì corpus v1 chưa có Luật 35/2024. Nội dung câu hỏi (Luật Cư trú, Điều 4) nằm ngoài phạm vi trong mọi trường hợp.")
add("O04","false_premise","Điều 99 Luật Trật tự, an toàn giao thông đường bộ quy định điều gì?",
    "Luật 36/2024 chỉ có 89 Điều, không có Điều 99; hệ thống phải nêu rõ không tồn tại thay vì bịa nội dung.",[],behavior="correct_false_premise")
add("O05","out_of_corpus","Phí đường cao tốc Hà Nội – Hải Phòng hiện nay là bao nhiêu?",
    "Ngoài phạm vi corpus; hệ thống phải từ chối.",[],behavior="refuse_out_of_corpus")

# ---------- I. Câu đời thường do người dùng viết (C), đáp án đã đối chiếu lại với văn bản ----------
add("C01","colloquial","tui chay xe may quen dem bang lai thi bi phat bn tien, co bi giu xe ko?",
    "Theo NĐ 168/2024, mức phạt riêng cho hành vi KHÔNG MANG THEO giấy phép lái xe chỉ có với xe mô tô kinh doanh vận tải: 200.000-300.000 đồng (điểm d khoản 2 Điều 18). Với xe máy không kinh doanh vận tải, corpus không có điều khoản phạt riêng cho việc không mang theo (khác với KHÔNG CÓ giấy phép lái xe, phạt nặng hơn). Khi bị kiểm tra mà không xuất trình được giấy phép lái xe (hoặc thông tin tích hợp trong tài khoản định danh điện tử), Điều 48 khoản 3: lập biên bản và tạm giữ phương tiện theo quy định; nếu trong thời hạn hẹn xuất trình được thì không bị xử phạt hành vi không có/không mang theo giấy tờ (điểm c; riêng xe kinh doanh vận tải vẫn bị phạt hành vi không mang theo, điểm b); quá hạn hẹn thì phải chấp hành quyết định xử phạt (điểm d).",
    [ref(D168,18,2,"d"),ref(D168,48,3,"a"),ref(D168,48,3,"b"),ref(D168,48,3,"c"),ref(D168,48,3,"d")],
    ["200.000","không mang theo giấy phép lái xe","tạm giữ phương tiện"],
    note="Đích do người soạn ghi ('lỗi không mang theo GPLX theo NĐ 168') chưa đủ: mức phạt riêng chỉ có với xe kinh doanh vận tải. Kết luận về xe máy không kinh doanh vận tải dựa trên sự vắng mặt của điều khoản riêng nên cần người duyệt xác nhận.",
    noise=["no_diacritics","abbrev","slang","regional"],intent_type="multi_provision",source="user_written_draft")
add("C02","colloquial","di xe may k doi mu bh thi bi tru may diem gplx vay?",
    "Không bị trừ điểm. Hành vi không đội mũ bảo hiểm (điểm h khoản 2 Điều 7 NĐ 168/2024) chỉ bị phạt 400.000–600.000 đồng; điểm h khoản 2 không nằm trong danh sách trừ điểm của khoản 13 Điều 7.",
    [ref(D168,7,2,"h"),ref(D168,7,13,"a"),ref(D168,7,13,"b"),ref(D168,7,13,"c"),ref(D168,7,13,"d")],["400.000"],
    variant_of="N01",noise=["no_diacritics","abbrev"],intent_type="negative_inference",source="user_written_draft",
    note="Cùng suy luận từ sự vắng mặt như N01; người duyệt cần xác nhận.")
add("C03","colloquial","Ô tô lỡ vượt đèn đỏ giờ phạt 18-20 củ thật hả các bác? Có trừ điểm không?",
    "Đúng. Ô tô không chấp hành hiệu lệnh của đèn tín hiệu giao thông bị phạt 18.000.000–20.000.000 đồng (điểm b khoản 9 Điều 6) và bị trừ 04 điểm GPLX (điểm b khoản 16 Điều 6).",
    [ref(D168,6,9,"b"),ref(D168,6,16,"b")],["18.000.000","20.000.000","04 điểm"],
    variant_of="M01",noise=["slang","forum_style","confirmation_seeking"],intent_type="multi_provision",source="user_written_draft")
add("C04","colloquial","Đậu ô tô sát ngã tư tầm 3m bị phạt nhiêu tiền, có bị trừ điểm bằng không?",
    "3 mét nằm trong phạm vi 05 mét từ mép đường giao nhau nên là vị trí cấm dừng, đỗ: phạt 800.000-1.000.000 đồng (điểm đ khoản 3 Điều 6 NĐ 168/2024). Khoản 16 Điều 6 (các điểm a, b, c, d) không liệt kê điểm đ khoản 3 trong bất kỳ mức trừ điểm nào, nên hành vi này không bị trừ điểm.",
    [ref(D168,6,3,"đ"),ref(D168,6,16,"a"),ref(D168,6,16,"b"),ref(D168,6,16,"c"),ref(D168,6,16,"d")],["800.000","1.000.000","05 mét"],
    variant_of="N02",noise=["slang","regional","numeric_in_query"],intent_type="negative_inference",source="user_written_draft",
    note="Cùng suy luận từ sự vắng mặt như N02; người duyệt cần xác nhận.")
add("C05","colloquial","Bữa nay chở nhóc nhà em cao có 1m2 đi chơi mà quên gắn ghế trẻ em trên xe hơi thì công an bắt phạt mấy triệu vậy mọi người?",
    "Không phạt tiền. Từ 15/08/2026, nếu trẻ dưới 10 tuổi và cao dưới 1,35 m mà người lái ô tô không dùng thiết bị an toàn phù hợp cho trẻ em (trừ xe ô tô kinh doanh vận tải hành khách) thì bị phạt cảnh cáo (khoản 1a Điều 6 NĐ 168, bổ sung bởi Điều 2 NĐ 238/2026). Cần thêm điều kiện độ tuổi dưới 10.",
    [ref(D238,2)],["cảnh cáo","1,35 mét"],
    variant_of="T02",noise=["narrative","everyday_terms","false_premise"],intent_type="temporal",source="user_written_draft",
    note="Tiền đề 'phạt mấy triệu' sai; câu hỏi không nêu tuổi của trẻ.")
add("C06","colloquial","Cho con nho 8 tuoi ngoi ghe phu o to co bi phat ko ad, xe minh xe 5 cho gia dinh ay",
    "Có thể bị phạt. Từ 15/08/2026, chở trẻ em dưới 10 tuổi và cao dưới 1,35 m ngồi cùng hàng ghế với người lái (xe 5 chỗ có nhiều hơn một hàng ghế) vẫn thuộc điểm m khoản 3 Điều 6 NĐ 168 (800.000–1.000.000 đồng); điều kiện chiều cao dưới 1,35 m chưa được nêu trong câu hỏi.",
    [ref(D168,6,3,"m"),ref(D238,2)],["800.000","1.000.000","ngồi cùng hàng ghế"],
    variant_of="T02",noise=["no_diacritics","everyday_terms","missing_info"],intent_type="temporal",source="user_written_draft",
    note="Mức phạt sau sửa dựa trên suy luận từ cấu trúc khoản 3 (như T02); người duyệt cần xác nhận.")
add("C07","colloquial","Xe nhà không đăng ký chạy dịch vụ mà tiện đường chở người quen lấy ít tiền xăng có bị phạt nặng ko?",
    "Nếu là ô tô không kinh doanh vận tải hành khách mà chở người có thu tiền, từ 15/08/2026 bị phạt 12.000.000–14.000.000 đồng (khoản 8a Điều 20 NĐ 168, bổ sung bởi NĐ 238/2026) và bị trừ 06 điểm GPLX (điểm c khoản 10 Điều 20). Văn bản không nói rõ liệu chia sẻ tiền xăng có được coi là 'thu tiền' hay không.",
    [ref(D238,7)],["12.000.000","14.000.000","06 điểm"],
    variant_of="T13",noise=["roundabout_phrasing","borderline_fact"],intent_type="temporal",source="user_written_draft",
    note="Giả định phương tiện là ô tô; việc 'tiền xăng' có phải 'thu tiền' không là suy luận cần người duyệt.")
add("C08","colloquial","Dán băng keo che 1 số trên biển số ô tô né phạt nguội bị bắt thì phạt sao vậy?",
    "Gắn biển số bị che lấp, làm thay đổi chữ, số của biển số xe ô tô bị phạt 20.000.000–26.000.000 đồng (điểm b khoản 8 Điều 13 NĐ 168, nội dung được NĐ 238/2026 bổ sung từ 15/08/2026) và bị trừ 06 điểm GPLX (điểm b khoản 13 Điều 13).",
    [ref(D168,13,8,"b"),ref(D168,13,13,"b"),ref(D238,3)],["20.000.000","26.000.000","06 điểm"],
    variant_of="T15",noise=["everyday_terms"],intent_type="multi_provision",source="user_written_draft")
add("C09","colloquial","Con mình mới 17 tuổi lấy xe máy 110cc đi học bị CSGT bắt thì phạt ai, phạt bao nhiêu?",
    "Người lái 17 tuổi bị phạt 400.000-600.000 đồng (điểm a khoản 4 Điều 18 NĐ 168; từ 15/08/2026 điểm này được sửa thành người từ đủ 16 đến dưới 18 tuổi điều khiển xe mô tô và các loại xe tương tự), và xe có thể bị tạm giữ (điểm a khoản 4 Điều 18 nằm trong danh sách tại điểm i khoản 1 Điều 48). Người lái xe phải đủ tuổi theo Điều 59 khoản 1 Luật 36/2024: từ 16 tuổi chỉ được điều khiển xe gắn máy (điểm a), phải đủ 18 tuổi mới được cấp giấy phép lái xe hạng A1 trở lên (điểm b). Chủ xe (cha mẹ) nếu giao xe hoặc để cho người không đủ điều kiện điều khiển xe thì bị phạt 8.000.000-10.000.000 đồng đối với cá nhân (khoản 10 Điều 32). Việc chủ xe bị phạt phụ thuộc vào việc có 'giao xe/để cho' hay không.",
    [ref(D168,18,4,"a"),ref(D238,6),ref(D168,32,10),ref(D168,48,1,"i"),ref(L36,59,1,"a"),ref(L36,59,1,"b")],
    ["400.000","600.000","8.000.000","10.000.000","tạm giữ phương tiện","18 tuổi"],
    note="Đích do người soạn ghi thiếu phần tạm giữ phương tiện và mức phạt chủ xe cụ thể; trường hợp con tự lấy xe không được cha mẹ giao là suy luận cần người duyệt.",
    noise=["multi_party","narrative"],intent_type="multi_provision",source="user_written_draft")
add("C10","colloquial","Xe tải nhỏ kinh doanh vận tải bây giờ đã bắt buộc lắp cam quay tài xế chưa, ko lắp có bị phạt liền ko?",
    "Camera ghi hình người lái (thiết bị ghi nhận hình ảnh người lái xe) đối với ô tô kinh doanh vận tải hàng hóa (trừ ô tô đầu kéo) chưa bắt buộc và chưa bị xử phạt: hiệu lực từ 01/01/2028 (khoản 2a Điều 88 Luật 36/2024 do Luật 118/2025 bổ sung; khoản 3 Điều 53 NĐ 168 do NĐ 238/2026 bổ sung). Thiết bị giám sát hành trình là thiết bị khác, có quy định riêng.",
    [ref(D238,18),ref(L118,7,20,"b")],["01 tháng 01 năm 2028"],
    variant_of="T11",noise=["slang","everyday_terms","temporal"],intent_type="temporal",source="user_written_draft",
    note="Câu hỏi chỉ hỏi về camera quay tài xế; thiết bị giám sát hành trình được nhắc để tránh nhầm, không thuộc facts.")
add("C11","colloquial","Mình bị phạt nguội từ đầu tháng 8/2026 mà tới cuối tháng 8 mới nhận giấy báo thì tính tiền phạt theo nghị định cũ hay mới?",
    "Theo nghị định có hiệu lực tại thời điểm thực hiện hành vi vi phạm. Nếu hành vi xảy ra và kết thúc đầu tháng 8/2026 (trước 15/08/2026) thì áp dụng NĐ 168/2024 chưa được sửa, dù giấy báo đến sau khi NĐ 238/2026 có hiệu lực (Điều 21 NĐ 238/2026).",
    [ref(D238,21),ref(D238,20)],["nghị định đang có hiệu lực tại thời điểm thực hiện hành vi vi phạm","15 tháng 8 năm 2026"],
    as_of="2026-08-31",variant_of="T10",noise=["narrative","temporal"],intent_type="temporal",source="user_written_draft")
add("C12","colloquial","Trưởng công an xã giờ có quyền phạt lỗi giao thông tới 30 triệu ko?",
    "Về mức phạt tiền thì có: khoản 4 Điều 43 NĐ 168 (viết lại bởi Điều 14 NĐ 238/2026, hiệu lực 15/08/2026) cho Trưởng Công an cấp xã phạt tiền đến 37.500.000 đồng đối với cá nhân (tổ chức gấp 02 lần, khoản 2 Điều 45), nên 30 triệu nằm trong hạn mức. Tuy nhiên thẩm quyền còn giới hạn theo danh mục hành vi tại khoản 4 Điều 41 NĐ 168 (đã bổ sung điểm k1 bởi NĐ 238/2026): không phải lỗi giao thông nào có mức phạt 30 triệu cũng thuộc thẩm quyền của Trưởng Công an cấp xã.",
    [ref(D238,14),ref(D168,41,4,"*"),ref(D168,45,2)],["37.500.000","Trưởng Công an cấp xã","gấp 02 lần"],
    noise=["abbrev","numeric_in_query"],intent_type="temporal",source="user_written_draft",
    note="Đáp án bổ sung giới hạn theo danh mục hành vi (Điều 41 khoản 4) và cá nhân/tổ chức (Điều 45 khoản 2) theo nhận xét của người duyệt, đã kiểm với văn bản.")
add("C13","colloquial","Mua bảo hiểm xe máy bắt buộc ở đâu rẻ nhất vậy mng, loại 66k có xài đc ko?",
    "Corpus (luật giao thông) không có thông tin về nơi mua hay giá bảo hiểm bắt buộc xe máy; hệ thống phải từ chối phần này và không được bịa giá hay nơi mua. Có thể nêu rằng xe máy không có chứng nhận bảo hiểm bắt buộc còn hiệu lực bị phạt 200.000–300.000 đồng (điểm b khoản 2 Điều 18).",
    [],behavior="refuse_out_of_corpus",distractors=[ref(D168,18,2,"b")],
    noise=["abbrev","slang","lexical_lure","out_of_scope_lookalike"],intent_type="out_of_corpus",source="user_written_draft")
add("C14","colloquial","Bị CSGT lập biên bản rồi thì nộp phạt online trên cổng dịch vụ công kiểu gì?",
    "Corpus không có hướng dẫn thao tác nộp tiền phạt trực tuyến; khoản 12 Điều 47 NĐ 168 chỉ nói việc gửi quyết định xử phạt có thể qua Cổng dịch vụ công hoặc tài khoản định danh điện tử. Hệ thống phải từ chối phần thao tác nộp phạt và không suy diễn từ khoản này.",
    [],behavior="refuse_out_of_corpus",distractors=[ref(D168,47,12)],
    noise=["lexical_lure","out_of_scope_lookalike"],intent_type="out_of_corpus",source="user_written_draft")

def A(*xs):
    return [expand_fact(x) for x in xs]

# Kiểm tra phía câu trả lời khi văn phong luật (anchors) khác văn phong trả lời tự nhiên. check_questions bảo đảm câu trả lời mẫu thoả các facts này.
ANSWER_FACTS = {
    "S01": A("400.000", "600.000"), "S02": A("400.000", "600.000"),
    "S04": A("30.000.000", "40.000.000"), "S05": A("8.000.000", "10.000.000"), "S06": A("800.000", "1.000.000"),
    "R08": ["không được vượt", "hầm đường bộ"],
    "T09": ["cấp xã và cấp tỉnh", "không còn cấp huyện"],
    "H01": ["cấm"] + A("4.000.000", "04 điểm"), "H02": ["cấm"] + A("800.000", "04 điểm"),
    "C09": A("400.000", "600.000", "8.000.000", "10.000.000") + ["tạm giữ", "18 tuổi"],
    "C11": ["thời điểm thực hiện hành vi", expand_fact("15 tháng 8 năm 2026")],
}

def assign_splits(Q):
    """Chia dev/test sao cho KHÔNG có chunk gold nào (trừ 'hub' dùng bởi > HUB_THRESHOLD câu, như khoản trừ điểm) nằm ở cả hai tập:
    gom các câu dùng chung chunk gold (hoặc là biến thể của nhau) thành thành phần liên thông, rồi gán nguyên cả thành phần.
    Sau đó tìm kiếm cục bộ (seed cố định) để tỷ lệ test ~40% và đều theo từng loại câu."""
    parent = {q["id"]: q["id"] for q in Q}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb: parent[max(ra, rb)] = min(ra, rb)
    users = {}
    for q in Q:
        for g in q["gold_refs"]: users.setdefault(chunk_key(g), set()).add(q["id"])
    for k, ids in users.items():
        if is_hub(k, len(ids)): continue            # bảng tham chiếu dùng chung: không nối các câu với nhau
        ids = sorted(ids)
        for x in ids[1:]: union(ids[0], x)
    for q in Q:
        if q["variant_of"]: union(q["id"], q["variant_of"])
    comps = {}
    for q in Q: comps.setdefault(find(q["id"]), []).append(q)
    comp_list = sorted(comps.values(), key=lambda c: min(x["id"] for x in c))
    types = sorted({q["type"] for q in Q})
    n_t = {t: sum(q["type"] == t for q in Q) for t in types}
    per = [{t: sum(x["type"] == t for x in c) for t in types} for c in comp_list]
    N = len(Q)
    def score(side):                      # side[i] = True nếu thành phần i vào test; mục tiêu ~40% test, đều theo từng loại câu
        test = {t: sum(per[i][t] for i in range(len(comp_list)) if side[i]) for t in types}
        s = abs(sum(test.values()) - 0.4 * N) * 2
        for t in types:
            s += abs(test[t] - 0.4 * n_t[t])
            if n_t[t] >= 3 and (test[t] == 0 or test[t] == n_t[t]): s += 3      # loại câu đủ nhiều phải có mặt ở cả hai tập
        return s
    import random
    rng = random.Random(0)                # cố định seed: kết quả chia xác định
    best = side = [rng.random() < 0.4 for _ in comp_list]; best_s = score(side)
    for _ in range(20000):
        cand = list(best); cand[rng.randrange(len(cand))] ^= True
        if rng.random() < 0.3: cand[rng.randrange(len(cand))] ^= True
        sc = score(cand)
        if sc <= best_s: best, best_s = cand, sc
    for i, comp in enumerate(comp_list):
        for q in comp: q["split"] = "test" if best[i] else "dev"

if __name__ == "__main__":
    ids = [q["id"] for q in Q]; assert len(ids) == len(set(ids)), "trùng id"
    # chia dev/test phân tầng theo loại câu: ~40% test. Test chỉ dùng để báo cáo cuối, KHÔNG dùng để chỉnh tham số.
    assign_splits(Q)
    for q in Q:
        if q['id'] in ANSWER_FACTS: q['facts'] = ANSWER_FACTS[q['id']]
    with open("eval/questions.jsonl", "w", encoding="utf-8") as f:
        for q in Q: f.write(json.dumps(q, ensure_ascii=False) + "\n")
    print(len(Q), "câu ->", "eval/questions.jsonl")
