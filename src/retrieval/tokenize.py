import re
import unicodedata

_TOKEN = re.compile(r"\d+(?:[.,]\d+)+|\w+", re.UNICODE)   # số tiền như 18.000.000 giữ nguyên một token

def _strip_accents(s):
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d")

def tokenize(text, mode="syllable", strip_accents=False):
    """NFC trước (văn bản Word và người dùng có thể gõ NFC hoặc NFD: cùng chữ nhưng khác chuỗi byte -> BM25 trượt âm thầm),
    chữ thường, số '05' và '5' được coi là một ('05 mét' trong luật, người dùng gõ '5 mét')."""
    text = unicodedata.normalize("NFC", text).lower()
    if strip_accents:
        text = _strip_accents(text)
    if mode == "pyvi":
        from pyvi import ViTokenizer          # tách từ ghép tiếng Việt, nối bằng '_'
        text = ViTokenizer.tokenize(text)
    return [str(int(t)) if t.isdecimal() else t for t in _TOKEN.findall(text)]
