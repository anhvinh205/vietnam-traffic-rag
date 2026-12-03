"""Nhận diện văn bản, điều, khoản và điểm trong câu trả lời tiếng Việt."""

import re
import unicodedata


_DOC_MENTION = re.compile(
    r"(?<!\w)(?:(?:NĐ|ND|Nghị\s+định|Luật)\s*(?:số\s*)?\d{1,3}\b(?:/\d{4}(?:/[\w-]+)?)?"
    r"|\d{1,3}/\d{4}/[\w-]+)",
    re.I,
)

_DOC_BY_NUM = {"168": "168/2024/NĐ-CP", "238": "238/2026/NĐ-CP", "36": "36/2024/QH15", "118": "118/2025/QH15"}


def _fold(text):
    t = unicodedata.normalize("NFKD", text or "")
    return (
        "".join(ch for ch in t if not unicodedata.combining(ch)).replace("đ", "d").replace("Đ", "D").lower()
    )


def normalize_doc(raw):
    """Chuẩn hoá số hiệu văn bản mô hình trả về ("168/2024/ND-CP", "NĐ 168/2024", "Nghị định số 168", "168"...) về dạng gold.
    Chuỗi rỗng -> None; văn bản không nhận ra được giữ nguyên (để bị tính là trích dẫn sai văn bản)."""
    if raw is None:
        return None
    s_ = str(raw).strip()
    if not s_:
        return None
    t = _fold(s_)
    named_law = t.startswith("luat")
    named_decree = bool(re.match(r"(?:nd|nghi\s+dinh)", t))
    m = re.search(r"(?<!\d)(\d{1,3})\s*/\s*(\d{4})(?!\d)", t)
    if m:
        canon = _DOC_BY_NUM.get(m.group(1))
        suffix = re.match(r"\s*/\s*([a-z0-9-]+)", t[m.end() :])
        if canon and (
            (named_law and "QH" not in canon)
            or (named_decree and "NĐ" not in canon)
            or (suffix and suffix[1] != _fold(canon.split("/")[2]))
        ):
            return s_
        return canon if canon and canon.split("/")[1] == m.group(2) else s_
    nums = re.findall(r"\d+", t)
    if len(nums) == 1 and len(nums[0]) <= 3 and nums[0] in _DOC_BY_NUM:
        canon = _DOC_BY_NUM[nums[0]]
        if (named_law and "QH" not in canon) or (named_decree and "NĐ" not in canon):
            return s_
        return canon
    return s_


def _clean_part(x, words):
    """ "Điều 6" / " 6 " / 6 -> "6"; "điểm m" -> "m"; rỗng -> None."""
    if x is None:
        return None
    t = _norm(str(x)).strip().lower()
    t = re.sub(rf"^(?:{words})\s*", "", t).strip()
    return t or None


_CIT_A = re.compile(
    r"(?:điểm\s+(?P<diem>[a-zđ]\d*)\s+)?"
    r"(?:khoản\s+(?P<khoan>\d+[a-z]?)\s+)?"
    r"Điều\s+(?P<dieu>\d+[a-z]?)\b",
    re.I,
)
_CIT_B = re.compile(
    r"Điều\s+(?P<dieu>\d+[a-z]?)"
    r"(?:\s+khoản\s+(?P<khoan>\d+[a-z]?))?"
    r"(?:\s+điểm\s+(?P<diem>[a-zđ]\d*))?\b",
    re.I,
)
_SHARED_HEAD = re.compile(
    r"(?P<prefix>(?:(?:điểm\s+[a-zđ]\d*(?:\s*,\s*(?:điểm\s+)?[a-zđ]\d*)*\s+)?khoản\s+\d+[a-z]?(?:\s*(?:,|và)\s*(?:điểm\s+[a-zđ]\d*\s+)?(?:khoản\s+)?\d+[a-z]?)*))\s+"
    r"Điều\s+(?P<dieu>\d+[a-z]?)\b",
    re.I,
)
_SUB_DK = re.compile(r"(?:điểm\s+(?P<diem>[a-zđ]\d*)\s+)?khoản\s+(?P<khoan>\d+[a-z]?)", re.I)

_AMEND_CLAUSE_SPLIT = re.compile(
    r"(?:[,;.(]|\b(?:đã\s+được|sau\s+khi|bị|sửa\s+bởi|bổ\s+sung\s+bởi|viết\s+lại\s+bởi)\b)", re.I
)
_SENT_SPLIT = re.compile(r"[.!?](?!\d)(?=\s|$)\s*|\n+")


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text or "")


def split_sentences(text: str):
    """Tách câu an toàn cho văn bản pháp lý (không tách tại dấu chấm trong `18.000.000`)."""
    t = _norm(text)
    out, start = [], 0
    for m in _SENT_SPLIT.finditer(t):
        out.append((start, m.start(), t[start : m.start()]))
        start = m.end()
    if start < len(t):
        out.append((start, len(t), t[start:]))
    return out


def _sentence_for_span(sentences, span):
    s, e = span
    for ss, se, stxt in sentences:
        if ss <= s <= se or ss <= e <= se:
            return stxt
    return ""


def _all_doc_mentions(text):
    return [(m.start(), m.end(), normalize_doc(m[0])) for m in _DOC_MENTION.finditer(text)]


def parse_citations(answer: str):
    """Trích xuất trích dẫn pháp lý từ câu trả lời:
    [{'doc': str|None, 'inferred_doc': str|None, 'dieu': str, 'khoan': str|None, 'diem': str|None, 'span': (s, e)}]."""
    text = _norm(answer)
    raw = []

    point_groups = list(
        re.finditer(
            r"điểm\s+([a-zđ]\d*(?:(?:\s*,\s*|\s+và\s+)(?:điểm\s+)?[a-zđ]\d*)+)\s+"
            r"khoản\s+(\d+[a-z]?)\s+Điều\s+(\d+[a-z]?)\b",
            text,
            re.I,
        )
    )
    for m in point_groups:
        for point in re.split(r"\s*,\s*|\s+và\s+", m[1].lower()):
            raw.append((m.start(), m.end(), m[3], m[2], re.sub(r"^điểm\s+", "", point)))

    for m in _SHARED_HEAD.finditer(text):
        if any(group.start() <= m.start() and m.end() <= group.end() for group in point_groups):
            continue
        d = m.group("dieu")
        pref = m.group("prefix")
        subs = list(_SUB_DK.finditer(pref))
        if subs:
            for sm in subs:
                raw.append(
                    (
                        m.start(),
                        m.end(),
                        d,
                        sm.group("khoan").lower(),
                        sm.group("diem").lower() if sm.group("diem") else None,
                    )
                )
            tail_after_last = pref[subs[-1].end() :]
            for nm in re.finditer(r"\b(\d+[a-z]?)\b", tail_after_last):
                raw.append((m.start(), m.end(), d, nm.group(1).lower(), None))

    for pat in (_CIT_A, _CIT_B):
        for m in pat.finditer(text):
            if any(group.start() <= m.start() and m.end() <= group.end() for group in point_groups):
                continue
            d = m.group("dieu")
            k = m.group("khoan")
            p = m.group("diem")
            raw.append((m.start(), m.end(), d, k.lower() if k else None, p.lower() if p else None))

    raw.sort(key=lambda x: (x[0], -(bool(x[3]) + bool(x[4])), -(x[1] - x[0])))
    prelim = []
    doc_mentions = _all_doc_mentions(text)
    seen_dkp_span = set()

    for s, e, d, k, p in raw:
        if (s, e, d, k, p) in seen_dkp_span:
            continue
        if k is None and any(
            ps <= s and e <= pe and pd == d and pk is not None for ps, pe, pd, pk, _ in seen_dkp_span
        ):
            continue
        seen_dkp_span.add((s, e, d, k, p))
        after_raw = text[e : min(len(text), e + 45)]
        after = _AMEND_CLAUSE_SPLIT.split(after_raw, 1)[0]
        before = text[max(0, s - 35) : s]
        following = _all_doc_mentions(after)
        preceding = _all_doc_mentions(_SENT_SPLIT.split(before)[-1])
        doc = following[0][2] if following else (preceding[-1][2] if preceding else None)
        prev_docs = [dm[2] for dm in doc_mentions if dm[1] <= s]
        inferred_doc = doc or (prev_docs[-1] if prev_docs else None)
        prelim.append(
            {"doc": doc, "inferred_doc": inferred_doc, "dieu": d, "khoan": k, "diem": p, "span": (s, e)}
        )

    return prelim


def _prose_matches(parsed, dieu, khoan, diem, doc):
    """Các lần xuất hiện trong văn xuôi của một trích dẫn có cấu trúc (khớp bằng hoặc thô hơn)."""
    out = []
    for p in parsed:
        if p["dieu"] != dieu or p["khoan"] not in (None, khoan) or p["diem"] not in (None, diem):
            continue
        pdoc = p["doc"] or p.get("inferred_doc")
        if doc and pdoc and pdoc != doc:
            continue
        out.append(p)
    return out


def _get_citations(question, result, mode="declared"):
    """Trích dẫn của một câu trả lời, mỗi mục có `spans` (vị trí trong văn xuôi), `sentences`, `context` (các câu chứa nó).
    - mode="declared": danh sách `citations` có cấu trúc nếu có (số hiệu văn bản đã chuẩn hoá), ngược lại đọc văn xuôi.
    - mode="all": thêm cả các trích dẫn chỉ xuất hiện trong văn xuôi (dùng cho kiểm tra lỗi thời gian, vì sai nằm ở văn xuôi).
    Trích dẫn có cấu trúc được định vị trong văn xuôi để kiểm tra theo ĐÚNG CÂU."""
    res = result or {}
    ans = _norm(res.get("answer", ""))
    parsed = parse_citations(ans)
    structured = res.get("citations")
    out, consumed = [], set()
    if isinstance(structured, list) and structured:
        for c in structured:
            if not isinstance(c, dict):
                continue
            dieu = _clean_part(c.get("dieu"), "điều|dieu")
            if not dieu:
                continue
            khoan = _clean_part(c.get("khoan"), "khoản|khoan")
            diem = _clean_part(c.get("diem"), "điểm|diem")
            doc = normalize_doc(c.get("doc"))
            ms = _prose_matches(parsed, dieu, khoan, diem, doc)
            consumed.update((m["span"], m["dieu"], m["khoan"], m["diem"]) for m in ms)
            cit = {
                "doc": doc,
                "inferred_doc": doc
                or next((m.get("inferred_doc") for m in ms if m.get("inferred_doc")), None),
                "dieu": dieu,
                "khoan": khoan,
                "diem": diem,
                "span": ms[0]["span"] if ms else None,
                "spans": [m["span"] for m in ms],
                "declared": True,
            }
            if not any(
                (o["doc"], o["dieu"], o["khoan"], o["diem"]) == (cit["doc"], dieu, khoan, diem) for o in out
            ):
                out.append(cit)
    if not out or mode == "all":
        for p in parsed:
            if (p["span"], p["dieu"], p["khoan"], p["diem"]) in consumed:
                continue
            key = ("doc", "inferred_doc", "dieu", "khoan", "diem")
            existing = next((o for o in out if all(o.get(k) == p.get(k) for k in key)), None)
            if existing is None:
                out.append(dict(p, spans=[p["span"]], declared=False))
            elif p["span"] not in existing["spans"]:
                existing["spans"].append(p["span"])
    sentences = split_sentences(ans)
    for o in out:
        sents = list(dict.fromkeys(_sentence_for_span(sentences, sp) for sp in o["spans"]))
        o["sentences"] = [x for x in sents if x]
        o["context"] = " ".join(o["sentences"]) or None
    return out
