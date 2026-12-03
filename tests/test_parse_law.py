from src.ingest.parse_law import parse, to_chunks, validate

SAMPLE = """Chương II
QUY TẮC MẪU
Điều 6. Xử phạt người điều khiển xe ô tô vi phạm (VĂN BẢN MẪU TỰ VIẾT)
1. Phạt tiền từ 100.000 đồng đến 200.000 đồng đối với người điều khiển xe thực hiện một
trong các hành vi vi phạm sau đây:
a) Hành vi mẫu thứ nhất;
b) Hành vi mẫu thứ hai, có nội dung
dài nên bị ngắt dòng;
c) Hành vi mẫu thứ ba.
2. Phạt tiền từ 300.000 đồng đến 400.000 đồng đối với một trong các hành vi sau đây:
a) Hành vi X;
b) Hành vi Y;
c) Hành vi Z;
d) Hành vi D;
đ) Hành vi Đ;
e) Hành vi E.
Điều 7. Điều chỉ có một đoạn dài tên bị ngắt
dòng như thế này
Nội dung đoạn đơn không có khoản.
Điều 8. Điều có lời dẫn
Khi gặp tình huống thì phải làm theo quy định sau đây:
1. Khoản thứ nhất.
2. Khoản thứ hai.
Chương III
PHƯƠNG TIỆN
Điều 9. Điều sau chương
1. Nội dung.
"""

def chunks(level="diem"):
    return to_chunks(parse(SAMPLE.splitlines()), "MAU/2024/NĐ-CP", level)

def test_dieu_count_and_order():
    ds = parse(SAMPLE.splitlines())
    assert [d["so"] for d in ds] == ["6", "7", "8", "9"]

def test_diem_chunk_has_khoan_lead_and_wrapped_line_joined():
    c = [x for x in chunks() if (x["dieu"], x["khoan"], x["diem"]) == ("6", "1", "b")][0]
    assert "Phạt tiền từ 100.000 đồng đến 200.000 đồng" in c["text"]      # câu dẫn của khoản
    assert "có nội dung dài nên bị ngắt dòng" in c["text"]               # dòng bị ngắt đã nối

def test_vietnamese_diem_sequence_includes_d_stroke():
    keys = [x["diem"] for x in chunks() if x["dieu"] == "6" and x["khoan"] == "2"]
    assert keys == ["a", "b", "c", "d", "đ", "e"]

def test_wrapped_title_is_joined():
    ds = parse(SAMPLE.splitlines())
    assert ds[1]["tieu_de"].endswith("như thế này")

def test_preamble_kept_in_khoan_chunks():
    c = [x for x in chunks() if (x["dieu"], x["khoan"]) == ("8", "1")][0]
    assert c["text"].startswith("Khi gặp tình huống")

def test_chapter_heading_not_leaked_into_previous_dieu():
    assert not any("PHƯƠNG TIỆN" in x["text"] or "Chương III" in x["text"] for x in chunks())

def test_dieu_level_mode_keeps_one_chunk_per_dieu():
    assert len(chunks("dieu")) == 4

def test_validate_reports_gap():
    ds = parse(SAMPLE.splitlines())
    v = validate(ds, to_chunks(ds, "X"))
    assert v["dieu_thieu"] == [1, 2, 3, 4, 5]     # mẫu bắt đầu từ Điều 6


AMENDING = """Điều 1. Sửa đổi, bổ sung một số điều của Luật A
1. Sửa đổi, bổ sung khoản 3 Điều 10 như sau:
“3. Nội dung mới của khoản.”.
2. Sửa đổi, bổ sung Điều 11 như sau:
Điều 11. Tiêu đề nằm trong đoạn trích dẫn
1. Nội dung trích dẫn.
Điều 2. Sửa đổi, bổ sung một số điều của Luật B
1. Nội dung.
"""

def test_amending_mode_ignores_quoted_headings():
    ds = parse(AMENDING.splitlines(), amending=True)
    assert [d["so"] for d in ds] == ["1", "2"]

def test_default_mode_would_split_on_quoted_heading():
    ds = parse(AMENDING.splitlines())
    assert [d["so"] for d in ds] == ["1", "11", "2"]


def test_embedded_next_article_does_not_consume_the_real_heading():
    lines = ["Điều 1. Văn bản sửa đổi", "1. Sửa Điều 2 như sau:", "Điều 2. Nội dung trích",
             "1. Phần trích.", "Điều 2. Tiêu đề thật", "1. Nội dung thật."]
    assert [d["tieu_de"] for d in parse(lines, amending=True)] == ["Văn bản sửa đổi", "Tiêu đề thật"]
