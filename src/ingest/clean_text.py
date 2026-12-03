"""Làm sạch văn bản đã extract: bỏ header/footer Công báo, dấu chữ ký số, số trang.
NOISE là cấu hình theo từng nguồn; chỉnh theo văn bản thật của bạn."""
import re
import sys
from pathlib import Path

NOISE = [re.compile(p) for p in (
    r"^\s*(\d+\s+)?CÔNG BÁO/Số .*$",
    r"^\s*(Người ký|Email|Cơ quan|Thời gian ký):.*$",
    r"^\s*\d{1,3}\s*$",                                   # số trang đứng riêng một dòng
    r"^\s*\((Xem tiếp|Tiếp theo) Công báo.*\)\s*$",
    r"^\s*VĂN BẢN QUY PHẠM PHÁP LUẬT\s*$",
    r"^\s*CHỦ TỊCH NƯỚC - QUỐC HỘI\s*$",
    r"^\s*Luật số \d+/\d{4}/QH\d+ ngày .*$",
    r"^\s*Trật tự, an toàn giao thông đường bộ\s*$",      # dòng tên luật lặp ở đầu mỗi số Công báo
)]

def clean(lines):
    out = []
    for ln in lines:
        ln = ln.replace("\f", "").strip()
        if ln and not any(p.match(ln) for p in NOISE):
            out.append(ln)
    return out

if __name__ == "__main__":
    # python clean_text.py out.txt in1.txt [in2.txt ...]   (nhiều file = nhiều số Công báo của cùng một văn bản)
    out, *ins = sys.argv[1:]
    lines = []
    for p in ins:
        lines += clean(Path(p).read_text(encoding="utf-8").splitlines())
    Path(out).write_text("\n".join(lines), encoding="utf-8")
    print(f"{len(lines)} dòng -> {out}")
