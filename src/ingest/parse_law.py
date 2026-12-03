import re
import json
import sys
from pathlib import Path

RE_DIEU  = re.compile(r"^Điều\s+(\d+[a-zđ]?)\.\s*(.+)$")
RE_KHOAN = re.compile(r"^(\d+)\.\s+(.+)$")
RE_DIEM  = re.compile(r"^([a-zđ])\)\s+(.+)$")
RE_DIEM_L = re.compile(r"^([a-zđ¡19l|I])\)\s*(.+)$")          # chế độ lenient: chịu lỗi OCR
RE_KHOAN_LEAD = re.compile(r"^(Phạt tiền|Phạt cảnh cáo|Hình thức xử phạt|Ngoài việc|Biện pháp khắc phục|Trường hợp)")
RE_HEAD  = re.compile(r"^(Chương|Mục)\s+([IVXLC]+|\d+)\b")
RE_END   = re.compile(r"^(CHỦ TỊCH QUỐC HỘI|TM\. CHÍNH PHỦ|KT\. THỦ TƯỚNG|Nơi nhận:|Luật này được Quốc hội)")
DIEM_SEQ = list("abcdđeghiklmnopqrstuvxy")  # chữ cái điểm trong văn bản pháp luật VN (bỏ f, j, w, z)

def _next_diem(prev):
    if prev is None:
        return "a"
    return DIEM_SEQ[DIEM_SEQ.index(prev) + 1] if prev in DIEM_SEQ[:-1] else None

def _diem_key(ch, expected, lenient):
    """Trả về ký hiệu điểm chuẩn nếu `ch` khớp expected (có sửa lỗi OCR khi lenient), ngược lại None."""
    if ch == expected:
        return ch
    if not lenient:
        return None
    if expected == "đ" and ch == "d":
        return "đ"
    if expected == "i" and ch in "¡1l|I":
        return "i"
    if expected == "l" and ch in "1|I":
        return "l"
    if expected == "q" and ch in "g9":
        return "q"
    return None

def parse(lines, lenient=False, amending=False):
    """lenient=True dùng cho văn bản OCR: chấp nhận bỏ sót tối đa 2 khoản liên tiếp (khi dòng bắt đầu bằng
    'Phạt tiền/Hình thức xử phạt/...'), sửa nhầm d/đ, i/¡/1, l/1 ở ký hiệu điểm."""
    dieus, d, k, p = [], None, None, None
    closed, title_open = False, False
    last_top = 0                      # amending=True: văn bản sửa đổi, chỉ nhận Điều 1,2,3... liên tiếp (bỏ tiêu đề Điều nằm trong đoạn trích dẫn)
    previous = ""
    quoted = False
    for raw in lines:
        s = raw.strip()
        if not s:
            continue
        in_quote = quoted
        if amending:
            for char in s:
                if char == "“":
                    quoted = True
                elif char == "”":
                    quoted = False
        after_intro = previous.endswith(":")
        previous = s
        if not in_quote and (RE_HEAD.match(s) or RE_END.match(s)):
            closed = True
            continue
        m = RE_DIEU.match(s)
        if m and amending and (in_quote or after_intro or not m[1].isdigit() or int(m[1]) != last_top + 1):
            m = None
        if m:
            last_top = int(re.sub(r"\D", "", m[1]))
            d = {"so": m[1], "tieu_de": m[2], "pre": [], "khoan": []}
            dieus.append(d); k = p = None
            closed, title_open = False, True
            continue
        if closed or d is None:
            continue
        mk = RE_KHOAN.match(s)
        if mk:
            n, last = int(mk[1]), (int(k["so"]) if k else 0)
            ok = n == last + 1 or (lenient and last < n <= last + 3 and RE_KHOAN_LEAD.match(mk[2]))
            if ok:
                k = {"so": mk[1], "lead": [mk[2]], "diem": []}
                d["khoan"].append(k); p = None; title_open = False
                continue
        if k is not None:
            md = (RE_DIEM_L if lenient else RE_DIEM).match(s)
            if md:
                exp = _next_diem(p["ky"] if p else None)
                key = _diem_key(md[1], exp, lenient) if exp else None
                if key is None and lenient and exp:           # bỏ sót đúng 1 điểm
                    exp2 = _next_diem(exp)
                    key = _diem_key(md[1], exp2, lenient) if exp2 else None
                if key is not None:
                    p = {"ky": key, "text": [md[2]]}
                    k["diem"].append(p); title_open = False
                    continue
        if title_open and s[0].islower():
            d["tieu_de"] += " " + s
            continue
        title_open = False
        (p["text"] if p else k["lead"] if k else d["pre"]).append(s)
    return dieus

def to_chunks(dieus, doc_id, level="diem"):
    out = []
    def rec(d, kh, dm, text):
        out.append({"doc_id": doc_id, "dieu": d["so"], "khoan": kh, "diem": dm,
                    "breadcrumb": f"{doc_id} > Điều {d['so']}. {d['tieu_de']}",
                    "text": " ".join(text)})
    for d in dieus:
        pre = [" ".join(d["pre"])] if d["pre"] else []
        if level == "dieu" or not d["khoan"]:
            body = pre + [x for k in d["khoan"]
                          for x in ([k["so"] + "."] + k["lead"]
                                    + [y for q in k["diem"] for y in [q["ky"] + ")"] + q["text"]])]
            rec(d, None, None, body); continue
        for k in d["khoan"]:
            lead = " ".join(k["lead"])
            if not k["diem"]:
                rec(d, k["so"], None, pre + [lead])
            else:
                for q in k["diem"]:       # ghép câu dẫn của Điều/khoản vào từng điểm
                    rec(d, k["so"], q["ky"], pre + [lead, q["ky"] + ")", *q["text"]])
    return out

def validate(dieus, chunks):
    nums = [int(re.sub(r"\D", "", d["so"])) for d in dieus]
    gaps = sorted(set(range(1, max(nums) + 1)) - set(nums)) if nums else []
    L = [len(c["text"]) for c in chunks]
    return {"so_dieu": len(dieus), "dieu_thieu": gaps, "so_chunk": len(chunks),
            "chunk_ngan(<25)": sum(l < 25 for l in L), "chunk_dai(>2500)": sum(l > 2500 for l in L),
            "chunk_con_ten_chuong": sum(bool(re.search(r"\bChương [IVX]+\b", c["text"])) for c in chunks)}

if __name__ == "__main__":
    src, doc_id, out = sys.argv[1:4]
    level = sys.argv[4] if len(sys.argv) > 4 and not sys.argv[4].startswith("--") else "diem"
    ds = parse(Path(src).read_text(encoding="utf-8").splitlines(), lenient="--lenient" in sys.argv, amending="--amending" in sys.argv)
    cs = to_chunks(ds, doc_id, level)
    print(validate(ds, cs), file=sys.stderr)
    with open(out, "w", encoding="utf-8") as f:
        for c in cs:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
