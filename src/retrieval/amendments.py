"""Đồ thị sửa đổi (amendments.csv) và truy xuất theo thời điểm `as_of`.

Đồ thị: cạnh đi từ chunk SỬA ĐỔI (NĐ 238, Luật 118) tới chunk GỐC bị sửa (NĐ 168, Luật 36), kèm ngày hiệu lực.
Với một `as_of`:
  - chunk sửa đổi chỉ được trả về khi cạnh của nó đã có hiệu lực (hieu_luc_tu <= as_of);
  - chunk gốc bị một cạnh đã hiệu lực tác động được gắn trạng thái (superseded / repealed / modified / maybe_modified),
    kèm danh sách chunk sửa đổi (`amended_by`) và các chunk đó được kéo vào kết quả (nếu chưa có).

Trạng thái chunk gốc (mức chính xác của đích xem `precision`: point / clause / article):
  superseded      bị thay: sửa đổi, bổ sung đúng điểm / khoản / Điều đó
  repealed        bị bãi bỏ (đúng điểm / khoản)
  modified        sửa một phần: bổ sung vào điểm đã có, đổi cụm từ ở điểm/khoản đã biết, "đoạn hai"
  maybe_modified  chỉ biết cấp Điều và Điều có nhiều chunk (hiện không còn dòng nào sau khi bóc tách Điều 19 NĐ 238): CÓ THỂ chunk bị ảnh hưởng, không kéo chunk sửa đổi
Hiệu lực của CHÍNH chunk gốc (data/original_effective.csv + ngày hiệu lực văn bản gốc trong manifest): chunk chưa có hiệu lực tại as_of
có status `not_yet_effective` (kèm `effective_from` và chunk giải thích `explained_by`, vd 168 Điều 53 khoản 2).
Đích mới (bổ sung khoản 1a, điểm e(mới)...) không có chunk gốc nên không đánh dấu chunk nào; cạnh vẫn ghi trong đồ thị (status `added`).

Chunk của văn bản sửa đổi không có dòng nào trong amendments.csv (Điều hiệu lực, Điều chuyển tiếp: 238 Đ20-21, 118 Đ11) là
chunk "meta": luôn được phép trả về, vì chúng chính là nơi giải thích mốc thời gian.

Chạy thử: python -m src.retrieval.amendments --as-of 2026-03-01 [--chunk "168/2024/NĐ-CP|6|3|m"] [--out artifacts/amendment_graph.json]
"""
import argparse
import csv
import datetime
import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, asdict
from pathlib import Path

STATUS_RANK = {"maybe_modified": 0, "modified": 1, "superseded": 2, "repealed": 3}
PULL_STATUSES = {"superseded", "repealed", "modified"}
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_DIEU = re.compile(r"^(\d+[a-z]?)(?:\s+k(\d+[a-z]?))?(?:\s+đ\.([a-zđ]\d*))?$")
_DIEM = re.compile(r"^(?P<d>[a-zđ]\d*)\s*(?P<new>\(mới\))?\s*(?:\((?:khoản\s+(?P<k>\d+[a-z]?)|(?P<note>[^)]*))\))?$")


def _n(s):
    return unicodedata.normalize("NFC", s or "").strip()


def _split(s):
    return [t.strip() for t in re.split(r"[;,]", _n(s)) if t.strip()]


def to_date(s):
    if isinstance(s, datetime.datetime):
        return s.date()
    if s is None or isinstance(s, datetime.date):
        return s
    if not _DATE.fullmatch(str(s)):
        raise ValueError("Ngày phải có dạng YYYY-MM-DD.")
    return datetime.date.fromisoformat(str(s))


def valid_date(value):
    try:
        return to_date(value) is not None
    except ValueError:
        return False


@dataclass(frozen=True)
class Edge:
    id: str
    amending_doc: str
    amending_ref: str           # dieu_sua trong CSV, vd "7.20.a"
    amended_doc: str
    action: str
    status: str                 # superseded | repealed | modified | maybe_modified | added
    precision: str              # point | clause | article | new
    effective_from: datetime.date
    applies_from: tuple         # ((ngày, nhãn), ...) mốc ÁP DỤNG muộn hơn ngày hiệu lực: cột ap_dung_tu (hoặc nhiều ngày trong hieu_luc_tu)
    deferred_in_note: tuple     # ngày khác trong ghi_chu (chỉ để chú thích, KHÔNG dùng để lọc)
    source_ids: tuple           # chunk sửa đổi
    target_ids: tuple           # chunk gốc bị tác động (có trong corpus)
    new_targets: tuple          # đích mới (không có chunk gốc)
    applies_refs: tuple = ()    # ((ngày áp dụng, doc, dieu, khoan|None, diem|None), ...): mốc áp dụng muộn THEO TỪNG vị trí (cột ap_dung_tu_vi_tri)

    @property
    def pull(self):
        return self.status in PULL_STATUSES


def _parse_targets(row):
    """-> list[(dieu, khoan|None, diem|None, flags)]; flags: new (đánh dấu (mới)), note (vd 'đoạn hai')."""
    out = []
    dieu_tokens = _split(row["dieu"])
    if len(dieu_tokens) > 1 or any(" " in t for t in dieu_tokens):
        # dạng liệt kê: "6; 7; 8" hoặc "11 k13; 49 k1 đ.d" (118 Điều 7 khoản 21, 22)
        for t in dieu_tokens:
            m = _DIEU.match(t)
            if not m:
                out.append((t, None, None, {"bad": True}))
                continue
            out.append((m.group(1), m.group(2), m.group(3), {}))
        return out
    d = dieu_tokens[0]
    ks = _split(row["khoan"])
    ps = []
    for t in _split(row["diem"]):
        m = _DIEM.match(t)
        ps.append(m.groupdict() if m else {"d": t, "new": None, "k": None, "note": None, "bad": True})
    if not ps:
        return [(d, k, None, {}) for k in (ks or [None])]
    covered = set()
    for p in ps:
        k = p["k"] or (ks[0] if len(ks) == 1 else (ks[-1] if ks else None))   # diem không chỉ rõ khoản + nhiều khoản: gắn vào khoản cuối (đã đối chiếu 118 Đ7.8)
        covered.add(k)
        out.append((d, k, p["d"], {"new": bool(p["new"]), "note": p["note"], "bad": p.get("bad", False)}))
    out += [(d, k, None, {}) for k in ks if k not in covered]
    return out


def _status(action, precision, note):
    if action == "bai_bo":
        return "repealed" if precision != "article" else "maybe_modified"
    if action == "sua_doi_bo_sung":
        return "modified" if note else "superseded"
    if action == "bo_sung":
        return "modified"
    return "modified" if precision != "article" else "maybe_modified"      # thay/bỏ/bổ sung cụm từ


class AmendmentGraph:
    def __init__(self, edges, corpus, unresolved=(), meta_ids=(), orig_eff=None):
        self.edges = list(edges)
        self.orig_eff = orig_eff or {}          # id chunk gốc -> (ngày, (id chunk giải thích,), ghi chú)
        self.chunks = {c["id"]: c for c in corpus}
        self.unresolved = list(unresolved)
        self.meta_ids = set(meta_ids)
        self.by_target, self.by_source = defaultdict(list), defaultdict(list)
        self.deferred_refs = sorted({(e.effective_from, *r) for e in self.edges for r in e.applies_refs},
                                    key=lambda ref: (ref[0], *(part or "" for part in ref[1:])))   # (hiệu lực của bản sửa, ngày áp dụng, doc, dieu, khoan, diem)
        for e in self.edges:
            for t in e.target_ids:
                self.by_target[t].append(e)
            for s in e.source_ids:
                self.by_source[s].append(e)

    # ---------- dựng đồ thị ----------
    @classmethod
    def from_csv(cls, csv_path, corpus, manifest_path=None, original_effective_path=None):
        doc_eff = {}
        if manifest_path and Path(manifest_path).exists():
            for v in json.loads(Path(manifest_path).read_text(encoding="utf-8")).values():
                if v.get("ngay_hieu_luc"):
                    doc_eff[_n(v["so_hieu"])] = to_date(v["ngay_hieu_luc"])
        by_dieu, by_khoan, exact = defaultdict(list), defaultdict(list), {}
        for c in corpus:
            by_dieu[(c["doc"], c["dieu"])].append(c)
            by_khoan[(c["doc"], c["dieu"], c["khoan"])].append(c)
            exact[(c["doc"], c["dieu"], c["khoan"], c["diem"])] = c

        def resolve(doc, d, k, p):
            if p:
                c = exact.get((doc, d, k, p))
                return [c] if c else []
            if k:
                return by_khoan.get((doc, d, k), [])
            return by_dieu.get((doc, d), [])

        edges, unresolved = [], []
        for row in csv.DictReader(open(csv_path, encoding="utf-8-sig", newline="")):
            row = {k: _n(v) for k, v in row.items()}
            doc_s, doc_t, ref, action = row["van_ban_sua"], row["van_ban_bi_sua"], row["dieu_sua"], row["hanh_dong"]
            dates = [x.strip() for x in re.split(r"[;,|/]", row["hieu_luc_tu"])]
            if not dates or not all(valid_date(x) for x in dates):
                unresolved.append((doc_s, ref, "hieu_luc_tu không hợp lệ"))
                continue
            effective = to_date(dates[0]) if len(dates) == 1 else doc_eff.get(doc_s) or min(map(to_date, dates))
            applies = [(x, "") for x in dates] if len(dates) > 1 else []
            for part in (row.get("ap_dung_tu") or "").split("|"):       # "2028-01-01 @ nhãn | 2029-01-01 @ nhãn"
                if part.strip():
                    dt, _, label = part.partition("@")
                    if not valid_date(dt.strip()):
                        unresolved.append((doc_s, ref, f"ap_dung_tu không đọc được: {part.strip()[:40]}"))
                        continue
                    applies.append((dt.strip(), label.strip()))
            applies = tuple(sorted(set(applies)))
            refs = []
            for part in (row.get("ap_dung_tu_vi_tri") or "").split(";"):    # "2028-01-01 @ 168/2024/NĐ-CP|20|5|l; ..."
                if part.strip():
                    dt, _, loc = part.partition("@")
                    fields = loc.split("|")
                    f = [x.strip() or None for x in (fields + [""] * 4)[:4]]
                    if not valid_date(dt.strip()) or len(fields) > 4 or not f[0] or not f[1] or (f[3] and not f[2]):
                        unresolved.append((doc_s, ref, f"ap_dung_tu_vi_tri không đọc được: {part.strip()[:50]}"))
                        continue
                    refs.append((dt.strip(), f[0], f[1], f[2], f[3]))
            refs = tuple(refs)
            covered = {a[0] for a in applies}
            deferred = tuple(sorted({x for x in _DATE.findall(row["ghi_chu"]) if to_date(x) != effective and x not in covered}))

            # chunk sửa đổi
            parts = ref.split(".")
            cands = by_dieu.get((doc_s, parts[0]), [])
            if len(parts) > 1:
                if any(c["khoan"] is not None for c in cands):
                    cands = [c for c in cands if c["khoan"] == parts[1]]
                else:
                    marker = re.compile(rf"(?:^|\s){re.escape(parts[1])}\.\s")
                    cands = [c for c in cands if marker.search(c["text"])]
            if len(parts) > 2:
                cands = [c for c in cands if len(parts) == 3 and c["diem"] == parts[2]]
            sources = tuple(c["id"] for c in cands)
            if not sources:
                unresolved.append((doc_s, ref, "không tìm thấy chunk sửa đổi trong corpus"))

            # chunk gốc
            groups, new = defaultdict(list), []
            for d, k, p, fl in _parse_targets(row):
                precision = "point" if p else ("clause" if k else "article")
                found = resolve(doc_t, d, k, p)
                label = f"Điều {d}" + (f" khoản {k}" if k else "") + (f" điểm {p}" if p else "")
                if precision == "article" and len(found) == 1:      # Điều chỉ có một chunk: biết chính xác chunk nào bị tác động
                    precision = "clause"
                if fl.get("bad") or not found:
                    is_new = fl.get("new") or action == "bo_sung" or bool(re.search(r"\d+[a-z]$", k or "")) or bool(re.fullmatch(r"[a-zđ]\d+", p or "")) \
                        or bool(k and re.search(rf"bổ sung khoản[^;]*\b{re.escape(k)}\b", row["ghi_chu"]))
                    if is_new and not fl.get("bad"):
                        new.append(label)
                    else:
                        unresolved.append((doc_s, ref, f"{label}: không có trong văn bản gốc"))
                    continue
                if fl.get("new"):
                    unresolved.append((doc_s, ref, f"{label}: đánh dấu (mới) nhưng đã tồn tại"))
                groups[(_status(action, precision, fl.get("note")), precision)].extend(c["id"] for c in found)
            for (status, precision), ids in sorted(groups.items()):
                edges.append(Edge(f"{doc_s}#{ref}/{status}/{precision}", doc_s, ref, doc_t, action, status, precision, effective, applies, deferred,
                                  sources, tuple(dict.fromkeys(ids)), (), applies_refs=refs))
            if new or not groups:
                edges.append(Edge(f"{doc_s}#{ref}/added", doc_s, ref, doc_t, action, "added", "new", effective, applies, deferred,
                                  sources, (), tuple(new), applies_refs=refs))
        amending_docs = {e.amending_doc for e in edges}
        linked = {s for e in edges for s in e.source_ids}
        meta = {c["id"] for c in corpus if c["doc"] in amending_docs and c["id"] not in linked}
        orig_eff = {}
        for doc in {e.amended_doc for e in edges}:                       # mặc định: cả văn bản gốc có hiệu lực từ ngày của nó
            if doc in doc_eff:
                for c in corpus:
                    if c["doc"] == doc:
                        orig_eff[c["id"]] = (doc_eff[doc], (), "ngày hiệu lực văn bản")
        if original_effective_path and Path(original_effective_path).exists():
            for row in csv.DictReader(open(original_effective_path, encoding="utf-8-sig", newline="")):
                row = {k: _n(v) for k, v in row.items()}
                if not row["hieu_luc_tu"]:
                    continue                                              # mục không có ngày cụ thể: chỉ để tài liệu hoá
                found = resolve(row["doc"], row["dieu"], row["khoan"] or None, row["diem"] or None)
                if not found:
                    unresolved.append((row["doc"], "original_effective", f"Điều {row['dieu']} khoản {row['khoan']} điểm {row['diem']}: không có trong corpus"))
                src = tuple(x.strip() for x in row["nguon_chunk"].split(";") if x.strip())
                for x in src:
                    if x not in {c["id"] for c in corpus}:
                        unresolved.append((row["doc"], "original_effective", f"nguon_chunk không có trong corpus: {x}"))
                for c in found:
                    orig_eff[c["id"]] = (to_date(row["hieu_luc_tu"]), src, row["ghi_chu"])
        for cid in meta:
            doc = cid.split("|", 1)[0]
            if doc in doc_eff:
                orig_eff[cid] = (doc_eff[doc], (), "ngày hiệu lực văn bản")
        return cls(edges, corpus, unresolved, meta, orig_eff)

    # ---------- truy vấn theo thời điểm ----------
    def source_effective(self, cid):
        """Ngày sớm nhất chunk sửa đổi này có hiệu lực; None nếu không phải chunk sửa đổi (gốc hoặc meta)."""
        es = self.by_source.get(cid)
        return min(e.effective_from for e in es) if es else None

    def amendment_in_force(self, cid, as_of):
        d = self.source_effective(cid)
        return d is None or d <= to_date(as_of)

    def status(self, cid, as_of):
        """Trạng thái chunk gốc tại as_of: {'status', 'amended_by', 'pull_by', 'edges'}."""
        d = to_date(as_of)
        live = [e for e in self.by_target.get(cid, []) if e.effective_from <= d]
        own = self.orig_eff.get(cid)
        not_yet = own is not None and own[0] > d
        if not live and not not_yet:
            return {"status": "in_force", "amended_by": [], "pull_by": [], "replaced_by": [], "edges": []}
        live = sorted(live, key=lambda e: e.effective_from)
        top = max(live, key=lambda e: STATUS_RANK[e.status]).status if live else None
        by = list(dict.fromkeys(s for e in live for s in e.source_ids))
        pull = list(dict.fromkeys(s for e in live if e.pull for s in e.source_ids))
        repl = list(dict.fromkeys(s for e in live if e.status in ("superseded", "repealed") for s in e.source_ids))
        out = {"status": top, "amended_by": by, "pull_by": pull, "replaced_by": repl, "edges": [e.id for e in live]}
        if not_yet:                       # chưa có hiệu lực thì không "bị thay" được; vẫn giữ amended_by để biết về sau thế nào
            out.update(status="not_yet_effective", effective_from=own[0].isoformat(), explained_by=list(own[1]))
        return out

    def deferred_dates(self, doc, dieu, khoan, diem, as_of):
        """Các mốc áp dụng muộn (> as_of) của vị trí `(doc, dieu, khoan, diem)` mà bản sửa đổi ĐÃ có hiệu lực tại as_of.
        Chỉ khớp khi trích dẫn bằng hoặc mịn hơn vị trí bị hoãn (trích `khoản 5` không bị tính cho riêng `điểm l`)."""
        d = to_date(as_of)
        out = []
        for eff, dt, rdoc, rdieu, rk, rp in self.deferred_refs:
            if eff > d or to_date(dt) <= d or rdieu != dieu or (doc and rdoc != doc):
                continue
            if (rk is None or rk == khoan) and (rp is None or rp == diem):
                out.append(dt)
        return sorted(set(out))

    def flagged(self, as_of):
        """{id chunk gốc: status} cho mọi chunk gốc bị tác động tại as_of."""
        out = {}
        for cid in set(self.by_target) | set(self.orig_eff):
            s = self.status(cid, as_of)
            if s["status"] != "in_force":
                out[cid] = s["status"]
        return out

    def stats(self, as_of=None):
        by_status = defaultdict(int)
        for e in self.edges:
            by_status[e.status] += 1
        s = {"edges": len(self.edges), "edges_by_status": dict(by_status), "original_chunks_touched": len(self.by_target),
             "amending_chunks": len(self.by_source), "meta_chunks": len(self.meta_ids), "unresolved": len(self.unresolved)}
        if as_of:
            fl = self.flagged(as_of)
            s["as_of"] = str(to_date(as_of))
            s["flagged_at_as_of"] = {st: sum(v == st for v in fl.values()) for st in [*STATUS_RANK, "not_yet_effective"] if any(v == st for v in fl.values())}
            s["amending_chunks_in_force"] = sum(self.amendment_in_force(c, as_of) for c in self.by_source)
        return s

    def to_dict(self):
        return {"edges": [{**asdict(e), "effective_from": e.effective_from.isoformat()} for e in self.edges],
                "meta_chunks": sorted(self.meta_ids), "original_effective": {k: [v[0].isoformat(), list(v[1]), v[2]] for k, v in self.orig_eff.items() if v[1]}, "unresolved": self.unresolved}


class TemporalRetriever:
    """Bọc một retriever bất kỳ (bm25 / dense / hybrid): lọc chunk sửa đổi chưa hiệu lực, đánh dấu chunk gốc bị thay,
    kéo chunk sửa đổi đã hiệu lực lên ngay trước chunk gốc bị thay.
    superseded='flag' (mặc định): giữ chunk gốc kèm cờ; 'drop': bỏ chunk gốc bị thay/bãi bỏ (chunk sửa đổi vẫn còn).
    as_of=None: không làm gì (hành vi baseline)."""
    def __init__(self, base, graph, superseded="flag", pull=True, overfetch=20, max_pull=3, not_yet_effective="flag"):
        if superseded not in ("flag", "drop"):
            raise ValueError("superseded phải là 'flag' hoặc 'drop'")
        self.base, self.graph, self.superseded, self.pull, self.overfetch, self.max_pull = base, graph, superseded, pull, overfetch, max_pull
        if not_yet_effective not in ("flag", "drop"):
            raise ValueError("not_yet_effective phải là 'flag' hoặc 'drop'")
        self.not_yet_effective = not_yet_effective
        self.name = f"{base.name}+temporal"
        self.last_trace = {}

    def _mk(self, cid, score):
        c = self.graph.chunks[cid]
        return {"id": cid, "doc": c["doc"], "dieu": c["dieu"], "khoan": c["khoan"], "diem": c["diem"], "score": score}

    def _applies(self, cid):
        """Mốc áp dụng muộn của chunk sửa đổi: [{'from': ngày, 'ap_dung': nhãn}], để bước trả lời nói rõ "đã có hiệu lực nhưng áp dụng từ ..."."""
        return [{"from": d, "ap_dung": lb} for d, lb in sorted({a for e in self.graph.by_source[cid] for a in e.applies_from})]

    def search(self, query, k=10, as_of=None):
        if not as_of:
            return self.base.search(query, k, as_of=as_of)
        g, d = self.graph, to_date(as_of)
        raw = self.base.search(query, k + self.overfetch, as_of=as_of)
        trace = {"dropped_not_yet_effective": [], "dropped_superseded": [], "dropped_original_not_yet_effective": [], "pulled": []}
        in_raw = {h["id"]: h for h in raw}
        out, seen = [], set()

        def emit(h):
            if h["id"] in seen:
                return
            seen.add(h["id"]); out.append(h)

        visited = set()

        def visit(h):
            cid = h["id"]
            if cid in visited or cid in seen:
                return
            visited.add(cid)
            eff = g.source_effective(cid)
            if eff is not None:                                    # chunk sửa đổi
                if eff > d:
                    trace["dropped_not_yet_effective"].append(cid)
                    return
                emit(dict(h, status="amendment_in_force", effective_from=eff.isoformat(), applies_from=self._applies(cid)))
                return
            st = g.status(cid, d)                                  # chunk gốc hoặc điều khoản hiệu lực/chuyển tiếp
            if st["status"] == "not_yet_effective":
                if self.not_yet_effective == "drop":
                    trace["dropped_original_not_yet_effective"].append(cid)
                else:
                    emit(dict(h, status="not_yet_effective", effective_from=st["effective_from"], explained_by=st["explained_by"], amended_by=st["amended_by"]))
                if self.pull:                                      # kéo chunk giải thích mốc hiệu lực (vd 168 Điều 53 khoản 2)
                    for xid in st["explained_by"][: self.max_pull]:
                        if xid not in seen and xid in g.chunks:
                            visit(in_raw.get(xid) or dict(self._mk(xid, h["score"]), pulled=True))
                            if xid in seen and xid not in in_raw:
                                trace["pulled"].append(xid)
                return
            if st["status"] in ("superseded", "repealed") and self.superseded == "drop":
                trace["dropped_superseded"].append(cid)
                st_hit = None
            else:
                st_hit = dict(h, status=st["status"], amended_by=st["amended_by"], replaced_by=st["replaced_by"])
            if self.pull:
                for sid in st["pull_by"][: self.max_pull]:
                    if sid in seen or not g.amendment_in_force(sid, d):
                        continue
                    base_hit = in_raw.get(sid) or dict(self._mk(sid, h["score"]), pulled=True)
                    if "pulled" in base_hit:
                        trace["pulled"].append(sid)
                    e0 = g.source_effective(sid)
                    emit(dict(base_hit, status="amendment_in_force", effective_from=e0.isoformat(), applies_from=self._applies(sid)))
            if st_hit:
                emit(st_hit)

        for h in raw:
            visit(h)
        self.last_trace = trace
        for hit in out[:k]:
            chunk = g.chunks[hit["id"]]
            dates = g.deferred_dates(chunk["doc"], chunk["dieu"], chunk["khoan"], chunk["diem"], d)
            hit["pending_application"] = dates
        return out[:k]


def build_graph(cfg, corpus):
    t = cfg.get("temporal", {})
    return AmendmentGraph.from_csv(t.get("amendments", "data/amendments.csv"), corpus, t.get("manifest", "data/manifest.json"),
                                   t.get("original_effective", "data/original_effective.csv"))


def wrap_temporal(base, cfg, corpus, graph=None):
    t = cfg.get("temporal", {})
    return TemporalRetriever(base, graph or build_graph(cfg, corpus), t.get("superseded", "flag"), t.get("pull_amendments", True),
                             t.get("overfetch", 20), t.get("max_pull", 3), t.get("not_yet_effective", "flag"))


if __name__ == "__main__":
    from src.config import load_config
    from src.retrieval.corpus import load_corpus
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/baseline.yaml"); ap.add_argument("--as-of", default=None)
    ap.add_argument("--chunk", default=None, help="id chunk, vd '168/2024/NĐ-CP|6|3|m'"); ap.add_argument("--out", default=None)
    a = ap.parse_args()
    cfg = load_config(a.config)
    G = build_graph(cfg, load_corpus(cfg))
    print(json.dumps(G.stats(a.as_of), ensure_ascii=False, indent=2))
    for u in G.unresolved:
        print("  CẦN XEM:", u)
    if a.chunk and a.as_of:
        print(json.dumps(G.status(a.chunk, a.as_of), ensure_ascii=False, indent=2))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(G.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        print("->", a.out)
