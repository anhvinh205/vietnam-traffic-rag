"""Kiểm tra data/amendments.csv: mỗi mục tiêu bị sửa (điều/khoản/điểm) phải tồn tại trong văn bản gốc đã parse,
trừ các mục được đánh dấu là MỚI (bổ sung). Bắt lỗi chép sai số điều/khoản khi lập bảng sửa đổi.
Chạy: python -m src.ingest.check_amendments 168/2024/NĐ-CP=data/processed/168-2024-nd-cp.jsonl 36/2024/QH15=data/processed/36-2024-qh15.jsonl"""
import csv
import json
import re
import sys

def load_index(path):
    s = set()
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        s.add((r["dieu"], None, None))
        if r["khoan"]: s.add((r["dieu"], r["khoan"], None))
        if r["diem"]: s.add((r["dieu"], r["khoan"], r["diem"]))
    return s

def check(csv_path, idx):
    issues, checked = [], 0
    for row in csv.DictReader(open(csv_path, encoding="utf-8-sig")):
        tgt, d = row["van_ban_bi_sua"], row["dieu"]
        if tgt not in idx or not re.fullmatch(r"\d+[a-z]?", d):
            continue
        S = idx[tgt]
        ks = [k.strip() for k in re.split(r"[;,]", row["khoan"]) if k.strip()]
        ps = [p.strip() for p in re.split(r"[;,]", row["diem"]) if p.strip()]
        who = (row["van_ban_sua"], row["dieu_sua"])
        if (d, None, None) not in S:
            issues.append((*who, f"Điều {d} không có trong văn bản gốc")); continue
        for k in ks:
            is_new = bool(re.search(r"\d+a$", k)) or (row["hanh_dong"] == "bo_sung" and not ps) or ("bổ sung khoản" in row["ghi_chu"] and k in row["ghi_chu"])
            checked += 1
            if (d, k, None) not in S and not is_new:
                issues.append((*who, f"khoản {k} Điều {d} không thấy trong gốc"))
            if len(ks) == 1:
                for p in ps:
                    p0 = re.sub(r"\s*\(mới\)|\s*\(khoản.*\)", "", p).strip()
                    if not p0 or " " in p0: continue
                    checked += 1
                    exists, new = (d, k, p0) in S, "(mới)" in p
                    if new and exists: issues.append((*who, f"điểm {p0} khoản {k} Điều {d} đánh dấu MỚI nhưng đã tồn tại"))
                    if not new and not exists: issues.append((*who, f"điểm {p0} khoản {k} Điều {d} không thấy trong gốc"))
    return checked, issues

if __name__ == "__main__":
    idx = {a.split("=")[0]: load_index(a.split("=")[1]) for a in sys.argv[1:]}
    n, bad = check("data/amendments.csv", idx)
    print(f"đã kiểm tra {n} mục tiêu, cần xem lại {len(bad)}")
    for b in bad: print("  ", b)
