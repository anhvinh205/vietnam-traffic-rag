import hashlib
import json

def chunk_id(doc, dieu, khoan, diem):
    return f"{doc}|{dieu}|{khoan}|{diem}"

def load_corpus(cfg):
    """Đọc các file đã parse; lọc Điều theo include_dieu (vd Luật 118 chỉ lấy Điều 7, 11) để không index nội dung ngoài phạm vi giao thông."""
    use_bc = cfg["corpus"].get("include_breadcrumb", True)
    out = []
    for f in cfg["corpus"]["files"]:
        keep = set(f["include_dieu"]) if f.get("include_dieu") else None
        for line in open(f["path"], encoding="utf-8"):
            r = json.loads(line)
            if keep is not None and r["dieu"] not in keep:
                continue
            text = (r["breadcrumb"] + " " + r["text"]) if use_bc else r["text"]
            out.append({"id": chunk_id(f["doc"], r["dieu"], r["khoan"], r["diem"]), "doc": f["doc"],
                        "dieu": r["dieu"], "khoan": r["khoan"], "diem": r["diem"], "text": r["text"], "index_text": text,
                        "breadcrumb": r.get("breadcrumb")})        # chỉ để hiển thị; không nằm trong corpus_sha256
    return out

def corpus_sha256(corpus):
    h = hashlib.sha256()
    for c in corpus:
        h.update(c["id"].encode("utf-8")); h.update(c["index_text"].encode("utf-8"))
    return h.hexdigest()
