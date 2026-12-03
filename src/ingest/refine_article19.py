"""Bóc tách vị trí sửa đổi của Điều 19 NĐ 238 (17 dòng 19.1-19.17 trong data/amendments.csv).

Điều 19 liệt kê từng vị trí ngay trong văn bản ("... tại điểm a khoản 2, điểm g khoản 5 Điều 6; điểm e khoản 1 Điều 7"),
nên không cần đoán: script đọc văn bản, phần trong ngoặc kép (cụm từ bị đổi) được bỏ ra trước khi đọc vị trí.
Kết quả ghi lại vào cột `dieu` theo cùng quy ước đã dùng ở 118 Điều 7.21: "6 k2 đ.a; 6 k5 đ.g; 7 k1 đ.e; 55".

Kiểm tra chéo trước khi ghi: (1) tập Điều suy ra phải trùng tập Điều đang có trong CSV, (2) hành động trong CSV phải khớp động từ
của văn bản (Bổ sung / Thay thế / Bỏ / Bãi bỏ), (3) mỗi vị trí phải tồn tại trong NĐ 168 gốc. Có sai lệch thì không ghi.
Chạy (mặc định chỉ in báo cáo): python -m src.ingest.refine_article19 [--write]"""
import argparse
import csv
import json
import re
import unicodedata

TOK = re.compile(r"điểm\s+(?P<d>[a-zđ]\d*)\b|khoản\s+(?P<k>\d+[a-z]?)\b|Điều\s+(?P<e>\d+[a-z]?)\b")
VERB = [("Bổ sung cụm từ", "bo_sung_cum_tu"), ("Thay thế cụm từ", "thay_the_cum_tu"), ("Bỏ cụm từ", "bo_cum_tu"), ("Bãi bỏ", "bai_bo")]
N = lambda s: unicodedata.normalize("NFC", s or "")


def split_items(text):
    starts = [(m.start(1), int(m.group(1))) for m in re.finditer(r"(?:^|\s)(\d{1,2})\.\s+(?=Bổ sung|Thay thế|Bỏ|Bãi bỏ)", text)]
    items = {}
    for i, (pos, n) in enumerate(starts):
        items[n] = text[pos: starts[i + 1][0] if i + 1 < len(starts) else len(text)].strip()
    return items


def parse_locations(item):
    """-> list[(dieu, khoan|None, diem|None)] theo thứ tự xuất hiện, không trùng."""
    if item.count('"') % 2:
        raise ValueError("ngoặc kép lẻ")
    s = re.sub(r'"[^"]*"', '""', item)
    segs = re.split(r"\btại\b", s)[1:] or [s]
    out = []
    for seg in segs:
        pend, pdiem = [], []
        for m in TOK.finditer(seg):
            if m["d"]:
                pdiem.append(m["d"])
            elif m["k"]:
                pend += [(m["k"], d) for d in pdiem] if pdiem else [(m["k"], None)]
                pdiem = []
            else:
                pend += [(None, d) for d in pdiem]
                out += [(m["e"], k, d) for k, d in pend] if pend else [(m["e"], None, None)]
                pend, pdiem = [], []
    return list(dict.fromkeys(out))


def token(t):
    d, k, p = t
    return d + (f" k{k}" if k else "") + (f" đ.{p}" if p else "")


def run(csv_path="data/amendments.csv", p238="data/processed/238-2026-nd-cp.jsonl", p168="data/processed/168-2024-nd-cp.jsonl", write=False):
    text = next(json.loads(l)["text"] for l in open(p238, encoding="utf-8") if json.loads(l)["dieu"] == "19")
    exist = set()
    for l in open(p168, encoding="utf-8"):
        r = json.loads(l)
        exist |= {(r["dieu"], None, None), (r["dieu"], r["khoan"], None), (r["dieu"], r["khoan"], r["diem"])}
    items = split_items(N(text))
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f); fields = rd.fieldnames; rows = list(rd)
    problems, report = [], []
    for row in rows:
        if not (row["van_ban_sua"].startswith("238") and row["dieu_sua"].startswith("19.")):
            continue
        n = int(row["dieu_sua"].split(".")[1]); item = items.get(n)
        if item is None:
            problems.append((row["dieu_sua"], "không thấy khoản tương ứng trong Điều 19")); continue
        try:
            locs = parse_locations(item)
        except ValueError as e:
            problems.append((row["dieu_sua"], str(e))); continue
        verb = next(a for v, a in VERB if item[len(str(n)) + 2:].startswith(v))
        if verb != row["hanh_dong"]:
            problems.append((row["dieu_sua"], f"hành động CSV {row['hanh_dong']} khác văn bản {verb}"))
        old = {x.split()[0] for x in re.split(r"[;,]", row["dieu"]) if x.strip()}
        new = {t[0] for t in locs}
        if old != new:
            problems.append((row["dieu_sua"], f"tập Điều lệch: CSV {sorted(old)} / văn bản {sorted(new)}"))
        for t in locs:
            if t not in exist:
                problems.append((row["dieu_sua"], f"vị trí không có trong NĐ 168 gốc: {token(t)}"))
        report.append((row["dieu_sua"], row["dieu"], "; ".join(token(t) for t in locs)))
        row["dieu"] = "; ".join(token(t) for t in locs)
    for r in report:
        print(f"19.{r[0].split('.')[1]:>2}: {r[2]}")
    print(f"\n{len(report)} dòng bóc tách, {len(problems)} vấn đề")
    for p in problems:
        print("  CẦN XEM:", p)
    if write and not problems:
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fields, lineterminator="\r\n"); w.writeheader(); w.writerows(rows)
        print("đã ghi", csv_path)
    elif write:
        print("KHÔNG ghi vì còn vấn đề")
    return report, problems


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--write", action="store_true")
    run(write=ap.parse_args().write)
