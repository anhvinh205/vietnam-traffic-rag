"""Chuẩn hoá lỗi OCR hay gặp trước khi parse (chỉ sửa CẤU TRÚC, không sửa nội dung):
- ký tự rác ở đầu dòng ('|', '..', '-.' ...)
- tiêu đề 'Điều' bị đọc thành 'Diều/Biều/Điêu'
- số trang đứng riêng ('20 |')"""
import re
import sys
from pathlib import Path

JUNK = r"[\s|!¡.,:;„ˆ‚_·•\-–—~`´'ˇ¨]"
STRAY = r"(?:[lI]\s+)?"                       # chữ l/I đứng lẻ do OCR đọc nhầm nét gạch
HEAD_FIX = re.compile(r"^" + JUNK + "*" + STRAY + r"(?:Đ|D|B|Ð)i[eêềếể]u\s*(\d+[a-zđ]?)\s*\.\s*", re.I)
LEAD_JUNK = re.compile(r"^" + JUNK + "*" + STRAY + r"(?=(\d+\.\s|[a-zđ¡1l|I]\)))")
ONE_FIX = re.compile(r"^(?:Ì|Í|Î|ì|í|¡|l|I|!)\.\s+(?=[A-ZÀ-Ỹ])")     # '1.' bị đọc thành 'Ì.' / 'l.'
COMMA_FIX = re.compile(r"^(\d{1,2})\s*,\s+(?=[A-ZÀ-Ỹ])")             # '5, Đối với' -> '5. Đối với'
PAGE_NO = re.compile(r"^\s*\d{1,3}\s*[|!l]?\s*$")
SIGN = re.compile(r"^\s*(Người ký|Email|Cơ quan|Thời gian ký)\b.*$|^.*Cơ quan phát hành:.*$")
PAGE_MARK = re.compile(r"^=====PAGE \d+=====$")

def normalize(lines):
    out = []
    for ln in lines:
        ln = ln.rstrip()
        if not ln.strip() or PAGE_NO.match(ln) or SIGN.match(ln) or PAGE_MARK.match(ln):
            continue
        ln = HEAD_FIX.sub(lambda m: f"Điều {m[1]}. ", ln)
        ln = LEAD_JUNK.sub("", ln)
        ln = ONE_FIX.sub("1. ", ln)
        ln = COMMA_FIX.sub(lambda m: m[1] + ". ", ln)
        ln = ln.replace(" |", "").replace("| ", "")
        out.append(ln.strip())
    return out

if __name__ == "__main__":
    out, *ins = sys.argv[1:]
    lines = []
    for p in ins:
        lines += Path(p).read_text(encoding="utf-8").splitlines()
    res = normalize(lines)
    Path(out).write_text("\n".join(res), encoding="utf-8")
    print(f"{len(res)} dòng -> {out}")
