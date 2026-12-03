from src.retrieval.query import normalize_slang, expand_query

def test_normalize_slang_money():
    assert "18 đến 20 triệu đồng" in normalize_slang("phạt 18-20 củ")
    assert "5 triệu đồng" in normalize_slang("phạt 5 củ")
    assert "500 nghìn đồng" in normalize_slang("500k")

def test_normalize_slang_words():
    res = normalize_slang("tui di oto quen dem gplx thi bi phat bn")
    assert "người điều khiển" in res
    assert "ô tô" in res
    assert "giấy phép lái xe" in res
    assert "bao nhiêu" in res

def test_expand_traffic_light():
    res = expand_query("ô tô vượt đèn đỏ phạt bao nhiêu")
    assert "không chấp hành hiệu lệnh của đèn tín hiệu giao thông" in res

def test_expand_unaccented_license():
    res = expand_query("tui chay xe may quen dem bang lai co bi giu xe ko")
    assert "không mang theo giấy phép lái xe" in res
    assert "tạm giữ phương tiện" in res
    assert "xe mô tô xe máy" in res


def test_legal_point_and_breath_alcohol_units():
    from src.retrieval.tokenize import tokenize
    assert expand_query("điểm  k khoản 7 Điều 26") == "điểm  k khoản 7 Điều 26"
    assert "1 lít khí thở" in expand_query("0,25 miligam/1 lít khí thở")
    assert tokenize("① ² 05") == ["①", "²", "5"]
