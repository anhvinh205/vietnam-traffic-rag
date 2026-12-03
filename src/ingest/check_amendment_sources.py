"""Đối chiếu data/amendments.csv với văn bản sửa đổi: dòng '238/2026/NĐ-CP, dieu_sua=2.1' phải nằm trong Điều 2
của NĐ 238 và Điều 2 đó phải nhắc tới Điều {dieu} của văn bản bị sửa; tương tự '118/2025/QH15, 7.N' (khoản N của Điều 7).
Chạy: python -m src.ingest.check_amendment_sources"""
import csv
import json
import re
from src.ingest.refine_article19 import split_items

def load(path):
    return [json.loads(l) for l in open(path, encoding="utf-8")]

def run(csv_path="data/amendments.csv", p238="data/processed/238-2026-nd-cp.jsonl", p118="data/processed/118-2025-qh15.jsonl"):
    n238 = {r["dieu"]: r for r in load(p238)}
    k118_any = {}
    for r in load(p118):
        if r["dieu"] == "7" and r["khoan"]:
            k118_any.setdefault(r["khoan"], []).append(r)
    ok = bad = 0; issues = []
    for row in csv.DictReader(open(csv_path, encoding="utf-8-sig")):
        src, ds, d = row["van_ban_sua"], row["dieu_sua"], row["dieu"]
        if not re.fullmatch(r"\d+[a-z]?", d):
            continue
        pat = re.compile(rf"Điều {d}\b")
        if src.startswith("238"):
            top = ds.split(".")[0]
            rec = n238.get(top)
            if rec and ds.startswith("19."):
                hit = bool(pat.search(split_items(rec["text"]).get(int(ds.split(".")[1]), "")))
            else:
                hit = bool(rec and (pat.search(rec["breadcrumb"]) or pat.search(rec["text"])))
        elif src.startswith("118") and ds.startswith("7."):
            kh = ds.split(".")[1]
            hit = any(pat.search(r["text"]) for r in k118_any.get(kh, [])
                      if len(ds.split(".")) < 3 or r["diem"] == ds.split(".")[2])
        else:
            continue
        ok += hit; bad += (not hit)
        if not hit: issues.append((src, ds, f"không thấy 'Điều {d}' trong điều/khoản sửa đổi tương ứng"))
    return ok, bad, issues

if __name__ == "__main__":
    ok, bad, issues = run()
    print(f"khớp {ok}, lệch {bad}")
    for i in issues: print("  ", i)
    raise SystemExit(int(bool(bad)))
