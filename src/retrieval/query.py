import re
import unicodedata

def normalize_slang(text: str) -> str:
    """Chuẩn hoá tiếng lóng, đơn vị tiền tệ, viết tắt thông dụng trên mạng."""
    # Tiền tệ: củ -> triệu, lít/xị -> trăm nghìn, k -> nghìn
    t = re.sub(r"(\d+(?:[.,]\d+)?)\s*-\s*(\d+(?:[.,]\d+)?)\s*củ\b", r"\1 đến \2 triệu đồng", text, flags=re.IGNORECASE)
    t = re.sub(r"(\d+(?:[.,]\d+)?)\s*củ\b", r"\1 triệu đồng", t, flags=re.IGNORECASE)
    t = re.sub(r"(\d+(?:[.,]\d+)?)\s*xị\b", r"\1 trăm nghìn đồng", t, flags=re.IGNORECASE)
    t = re.sub(r"(\b(?:phạt|giá|mất|hết|tốn)\s+)(\d+(?:[.,]\d+)?)\s*lít\b(?!\s*(?:khí|máu|xăng|dầu|nước|cồn))",
               r"\1\2 trăm nghìn đồng", t, flags=re.IGNORECASE)
    t = re.sub(r"(\d+(?:[.,]\d+)?)\s*k\b", r"\1 nghìn đồng", t, flags=re.IGNORECASE)

    # Đại từ & từ viết tắt
    t = re.sub(r"\b(?:tui|tớ)\b", "người điều khiển", t, flags=re.IGNORECASE)
    t = re.sub(r"\b((?:điểm|diem)\s+k)\b|\b(?:ko|k)\b", lambda m: m[1] or "không", t, flags=re.IGNORECASE)
    t = re.sub(r"\bbn\b", "bao nhiêu", t, flags=re.IGNORECASE)
    t = re.sub(r"\bmng\b", "mọi người", t, flags=re.IGNORECASE)
    t = re.sub(r"\bgplx\b", "giấy phép lái xe", t, flags=re.IGNORECASE)
    t = re.sub(r"\b(?:oto|xe hoi|xe hơi)\b", "ô tô", t, flags=re.IGNORECASE)
    t = re.sub(r"\b(?:bằng lái|bằng xe)\b", "giấy phép lái xe", t, flags=re.IGNORECASE)
    return t

def expand_query(text: str) -> str:
    """Mở rộng câu hỏi từ khẩu ngữ/dân gian sang thuật ngữ pháp lý chính xác."""
    text = unicodedata.normalize("NFC", text)
    t = normalize_slang(text)
    tl = t.lower()
    expansions = []

    # 1. Đèn tín hiệu
    if any(k in tl for k in ("vượt đèn", "vuot den", "đèn đỏ", "den do", "đèn vàng")):
        expansions.append("không chấp hành hiệu lệnh của đèn tín hiệu giao thông")

    # 2. Giấy phép lái xe & tạm giữ
    if any(k in tl for k in ("quen dem bang", "quên đem bằng", "quên mang bằng", "không mang bằng", "k mang bang")):
        expansions.append("không mang theo giấy phép lái xe tạm giữ phương tiện")
    elif any(k in tl for k in ("giu xe", "giữ xe")):
        expansions.append("tạm giữ phương tiện")

    # 3. Phương tiện (hỗ trợ không dấu)
    if "chay xe may" in tl or "chạy xe máy" in tl or "xe may" in tl:
        expansions.append("xe mô tô xe máy")

    # 4. Tốc độ
    if "bắn tốc độ" in tl or "quá tốc độ" in tl or "chay qua toc do" in tl:
        expansions.append("chạy quá tốc độ quy định")

    # 5. Nồng độ cồn
    if any(k in tl for k in ("thổi cồn", "thoi con", "bắn cồn", "nồng độ cồn", "nong do con")):
        expansions.append("nồng độ cồn trong máu hoặc hơi thở")

    # 6. Biển số
    if any(k in tl for k in ("che biển", "che bien", "dán biển", "bẻ cong biển")):
        expansions.append("thay đổi khả năng nhận diện thông tin biển số")

    # 7. Dừng đỗ
    if "đậu xe" in tl or "dau xe" in tl:
        expansions.append("dừng xe đỗ xe")

    if expansions:
        t = t + " " + " ".join(expansions)
    return t
