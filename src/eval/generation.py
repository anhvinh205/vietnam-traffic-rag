"""Đánh giá lớp sinh (generation) cho RAG pháp luật giao thông — tách biệt với hit@k của truy xuất.

Gồm 4 trục chính:
1. Độ phủ & độ chính xác trích dẫn (citation precision / recall / F1) so với `cite_refs` hoặc `gold_refs`
   (hỗ trợ phân cấp khoản phủ các điểm bên dưới, và quy đổi cạnh sửa đổi qua `AmendmentGraph`).
2. Lỗi thời gian: trích điều khoản đã bị thay/bãi bỏ (`superseded`/`repealed`) hoặc chưa hiệu lực /
   chưa đến mốc áp dụng (`not_yet_effective`/`applies_from > as_of`) như thể đang áp dụng tại `as_of`
   (kiểm tra theo từng CÂU chứa trích dẫn, có suy ra số hiệu văn bản từ ngữ cảnh khi thiếu `doc`).
3. Hành vi từ chối 2 chiều: thu hồi đúng trên câu nên từ chối/bác bỏ tiền đề sai + tỷ lệ từ chối thừa trên câu trả lời được.
4. Tính bám ngữ cảnh (grounding): trích dẫn hoặc số tiền không xuất hiện trong các chunk đã truy xuất.

Chạy thử sanity-check trên đáp án mẫu của dev:
    python -m src.eval.generation --split dev --oracle
"""
import argparse
import datetime
import json
import re
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from src.config import load_config
from src.eval.citations import (
    _get_citations,
    _norm,
    normalize_doc as normalize_doc,
    parse_citations as parse_citations,
    split_sentences as split_sentences,
)
from src.eval.metrics import REFUSAL, answer_metrics, ref_matches
from src.retrieval.amendments import build_graph, to_date
from src.retrieval.corpus import load_corpus

# Ngữ cảnh thừa nhận lịch sử / tương lai — CHỈ kiểm tra trong chính CÂU chứa trích dẫn
_HISTORICAL_CTX = re.compile(
    r"(bị\s*sửa|được\s*(?:viết\s*lại|sửa|bổ\s*sung|thay\s*thế)|sửa\s*bởi|bổ\s*sung\s*bởi|"
    r"viết\s*lại\s*bởi|bị\s*bãi\s*bỏ|hết\s*hiệu\s*lực|không\s*còn|trước\s*khi|trước\s*đó|"
    r"trước\s*ngày|bản\s*gốc|chưa\s*được\s*sửa|quy\s*định\s*cũ|nghị\s*định\s*cũ)",
    re.I,
)
# Thừa nhận "chưa tới hạn" trong ĐÚNG CÂU chứa trích dẫn. Một ngày/năm chỉ tính là mốc tương lai khi LỚN HƠN as_of
# (chính ngày as_of hay năm đã qua trong câu KHÔNG làm câu trả lời sai được tha). Cụm yếu ("áp dụng từ", "kể từ ngày", ...)
# chỉ có giá trị khi đi kèm một mốc tương lai; cụm mạnh ("chưa có hiệu lực", "lộ trình", "dự kiến", ...) tự đủ.
_STRONG_FUTURE = re.compile(
    r"(chưa\s*có\s*hiệu\s*lực|chưa\s*áp\s*dụng|chưa\s*được\s*áp\s*dụng|chưa\s*bắt\s*buộc|chưa\s*bị\s*xử\s*phạt|"
    r"hoãn|dời\s*mốc|lộ\s*trình|dự\s*kiến|sẽ\s*(?:có\s*hiệu\s*lực|áp\s*dụng|được\s*áp\s*dụng|bị\s*xử\s*phạt))",
    re.I,
)
_WEAK_FUTURE = re.compile(
    r"(có\s*hiệu\s*lực\s*(?:thi\s*hành\s*)?(?:sớm\s*)?từ|áp\s*dụng\s*từ|kể\s*từ\s*ngày|từ\s*ngày|bắt\s*đầu\s*từ|thi\s*hành\s*từ)",
    re.I,
)
_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_DMY = re.compile(r"(?<!\d)(\d{1,2})/(\d{1,2})/(\d{4})(?!\d)")
_DMY_VI = re.compile(r"ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})", re.I)
_MY = re.compile(r"tháng\s+(\d{1,2})\s*(?:/|\s+năm\s+)\s*(\d{4})", re.I)
_YEAR = re.compile(r"(?<![\d/-])(20\d{2})(?![\d/-])")


def _mk_date(y, m, dd):
    try:
        return datetime.date(int(y), int(m), int(dd))
    except ValueError:
        return None


def _has_future_date(sent, d):
    """Câu có nêu ngày/tháng/năm SAU `d` (as_of) hay không."""
    for pat, order in ((_ISO, (0, 1, 2)), (_DMY, (2, 1, 0)), (_DMY_VI, (2, 1, 0))):
        for m in pat.finditer(sent):
            g = m.groups()
            dt = _mk_date(g[order[0]], g[order[1]], g[order[2]])
            if dt and dt > d:
                return True
    for m in _MY.finditer(sent):
        if (int(m.group(2)), int(m.group(1))) > (d.year, d.month):
            return True
    return any(int(m.group(1)) > d.year for m in _YEAR.finditer(sent))


def future_ack(sent, d):
    """Câu thừa nhận điều khoản/số liệu chưa tới hạn tại `d` (cụm mạnh, hoặc cụm yếu + mốc sau `d`)."""
    return bool(_STRONG_FUTURE.search(sent) or (_WEAK_FUTURE.search(sent) and _has_future_date(sent, d)))


_PREMISE_CORRECTION = re.compile(
    r"(không\s*(?:có|tồn\s*tại)\s*Điều|chỉ\s*có\s*\d+\s*Điều|không\s*quy\s*định|ngoài\s*phạm\s*vi)",
    re.I,
)
_MONEY_NUM = r"(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)"
_MONEY_SCALE = {"triệu": 1_000_000, "nghìn": 1000, "ngàn": 1000, "tỷ": 1_000_000_000, "tỉ": 1_000_000_000}
_MONEY_RE = re.compile(
    rf"(?<![\d.,])(?:(?P<lo>{_MONEY_NUM})\s*(?:đến|[-–—])\s*)?"
    rf"(?P<hi>{_MONEY_NUM})\s*(?P<unit>{'|'.join(_MONEY_SCALE)}|đồng|vnd)\b", re.I)


def _gold_chunk_ids(gold, graph):
    return {
        c["id"] for c in graph.chunks.values()
        if c["doc"] == gold["doc"] and c["dieu"] == gold["dieu"] and c["khoan"] == gold.get("khoan")
        and (gold.get("diem") == "*" or c["diem"] == gold.get("diem"))
    }


def _matches_new_target(cit, target):
    m = re.fullmatch(r"Điều (\w+)(?: khoản (\w+))?(?: điểm (\w+))?", target)
    return bool(m and cit["dieu"] == m[1] and cit["khoan"] in (None, m[2]) and cit["diem"] in (None, m[3]))


def _amendment_linked(cit, gold, graph, context, as_of=None):
    """Hai chiều liên kết giữa điều khoản gốc và bản sửa đổi:
    (B) trích dẫn là chunk SỬA ĐỔI đang có hiệu lực đã thay/bãi bỏ chunk gốc `gold` -> phủ `gold` (dùng đúng bản đang áp dụng);
    (A) `gold` là chunk sửa đổi `S` (vd 238|13) và câu trả lời trích điều khoản đích `T` bị `S` sửa (vd 168|42) đồng thời
        nhắc văn bản sửa đổi (`NĐ 238`/`Luật 118`) NGAY TRONG CÂU chứa trích dẫn đó (`context`)."""
    if graph is None:
        return False
    d = to_date(as_of) if as_of else None
    gids = _gold_chunk_ids(gold, graph)
    if gids:
        for c in _resolve_chunks_for_citation(cit, graph):
            for e in graph.by_source.get(c["id"], ()):
                if e.status in ("superseded", "repealed") and (d is None or e.effective_from <= d) and gids & set(e.target_ids):
                    return True
    target_doc = cit["doc"] or cit.get("inferred_doc")
    if not target_doc:
        return False
    g_prefix = f"{gold['doc']}|{gold['dieu']}|"
    for e in graph.edges:
        if d is not None and e.effective_from > d:
            continue
        if gold.get("diem") not in (None, "*") and not gids.intersection(e.source_ids):
            continue
        if not any(sid.startswith(g_prefix) for sid in e.source_ids):
            continue
        if gold.get("khoan") and not any(sid.startswith(f"{gold['doc']}|{gold['dieu']}|{gold['khoan']}|") for sid in e.source_ids):
            continue
        am_short = e.amending_doc.split("/")[0]
        if not re.search(rf"\b{re.escape(am_short)}\b", context or ""):
            continue
        for tid in e.target_ids:
            ch = graph.chunks.get(tid)
            if ch and ch["doc"] == target_doc and ch["dieu"] == cit["dieu"]:
                if cit["khoan"] in (None, ch["khoan"]) and cit["diem"] in (None, ch["diem"]):
                    return True
        if e.amended_doc == target_doc:
            for nt in e.new_targets:
                if _matches_new_target(cit, nt):
                    return True
    return False


def _cit_matches_gold(cit, gold, level="chunk", graph=None, context="", as_of=None):
    doc = cit["doc"] or cit.get("inferred_doc")
    if doc is not None and doc != gold["doc"]:
        return _amendment_linked(cit, gold, graph, context, as_of)
    if level == "dieu":
        if ref_matches(gold, {**cit, "doc": gold["doc"]}, level="dieu"):
            return True
        return _amendment_linked(cit, gold, graph, context, as_of)
    if ref_matches(gold, {**cit, "doc": gold["doc"]}, level="chunk"):
        return True
    return _amendment_linked(cit, gold, graph, context, as_of)


def citation_metrics(questions, results, level="chunk", graph=None):
    """Độ chính xác (precision), độ phủ (recall) và F1 của trích dẫn so với `cite_refs` hoặc `gold_refs`."""
    qs = [q for q in questions if q.get("cite_refs") or q.get("gold_refs")]
    precs, recs, f1s, exact = [], [], [], 0
    for q in qs:
        res = results.get(q["id"], {})
        ans = res.get("answer", "")
        cits = _get_citations(q, res)
        golds = q.get("cite_refs") or q["gold_refs"]
        if not cits:
            precs.append(0.0); recs.append(0.0); f1s.append(0.0)
            continue
        as_of = q.get("as_of")
        m = lambda c, g: _cit_matches_gold(c, g, level, graph, c.get("context") or ans, as_of)
        tp_cit = sum(any(m(c, g) for g in golds) for c in cits)
        tp_gold = sum(any(m(c, g) for c in cits) for g in golds)
        p = tp_cit / len(cits)
        r = tp_gold / len(golds)
        f1 = (2 * p * r / (p + r)) if (p + r) else 0.0
        precs.append(p); recs.append(r); f1s.append(f1)
        exact += int(p == 1.0 and r == 1.0)
    n = max(len(qs), 1)
    return {
        "precision": round(sum(precs) / n, 4),
        "recall": round(sum(recs) / n, 4),
        "f1": round(sum(f1s) / n, 4),
        "exact_match_rate": round(exact / n, 4),
        "n": len(qs),
    }


def _resolve_chunks_for_citation(cit, graph, retrieved_ids=None):
    """Tìm chunk khớp `(doc, dieu, khoan, diem)`. Nếu thiếu `doc`, thử `inferred_doc`, `retrieved_ids`, rồi toàn corpus."""
    doc_candidates = [cit["doc"]] if cit["doc"] else ([cit["inferred_doc"]] if cit.get("inferred_doc") else [])
    for doc_filter in (doc_candidates or [None]):
        out = [
            c for c in graph.chunks.values()
            if (doc_filter is None or c["doc"] == doc_filter)
            and c["dieu"] == cit["dieu"]
            and (cit["khoan"] is None or c["khoan"] == cit["khoan"])
            and (cit["diem"] is None or c["diem"] == cit["diem"])
        ]
        if out:
            if doc_filter is None and retrieved_ids:
                in_ret = [c for c in out if c["id"] in retrieved_ids]
                if in_ret:
                    return in_ret
            return out
    return []


def _has_amending_mention(text: str, amending_ids, graph) -> bool:
    docs = {graph.chunks[s]["doc"] for s in amending_ids if s in graph.chunks}
    return any(re.search(rf"\b{re.escape(d.split('/')[0])}\b", text) for d in docs)


def temporal_errors(questions, results, graph):
    """Phát hiện lỗi thời gian tại `as_of`, kiểm tra trong ĐÚNG CÂU chứa trích dẫn (cả trích dẫn có cấu trúc, được định vị trong văn xuôi):
    - future_amendment_cited: trích bản sửa đổi chưa hiệu lực như đang áp dụng;
    - superseded_cited_as_current / repealed_cited_as_current: trích điều khoản gốc đã bị thay/bãi bỏ như đang áp dụng;
    - not_yet_effective_cited: trích chunk gốc chưa có hiệu lực (hiệu lực riêng);
    - not_yet_applicable_cited: trích ĐÚNG vị trí có mốc áp dụng muộn (cột ap_dung_tu_vi_tri) mà không nêu mốc đó;
    - future_amount_used: nêu số tiền chỉ có trong bản sửa đổi chưa hiệu lực cho điều khoản được trích.
    `warnings` (không tính vào tỷ lệ lỗi): trích chunk sửa đổi có mốc áp dụng muộn mà không nhắc mốc."""
    errors, warnings, checked = [], [], 0
    for q in questions:
        as_of = q.get("as_of")
        if not as_of:
            continue
        checked += 1
        d = to_date(as_of)
        res = results.get(q["id"], {})
        ans = _norm(res.get("answer", ""))
        ret_ids = set(res.get("retrieved_ids") or [h.get("id") for h in res.get("retrieved", []) if isinstance(h, dict)])
        seen_err = set()

        def add(kind, cit, **extra):
            key = (kind, cit["dieu"], cit["khoan"], cit["diem"], cit.get("doc") or cit.get("inferred_doc"))
            if key not in seen_err:
                seen_err.add(key)
                errors.append({"id": q["id"], "as_of": str(d), "ref": cit, "error": kind, **extra})

        sent_chunks, sent_cit = defaultdict(set), {}
        for cit in _get_citations(q, res, mode="all"):
            sents = cit["sentences"] or [ans]
            doc = cit["doc"] or cit.get("inferred_doc")
            matched = _resolve_chunks_for_citation(cit, graph, ret_ids)
            amend_cids = [c["id"] for c in matched if graph.source_effective(c["id"]) is not None]
            statuses = [graph.status(c["id"], d) for c in matched]
            kind, extra = None, {}
            for sent in sents:
                for c in matched:
                    sent_chunks[sent].add(c["id"])
                sent_cit.setdefault(sent, cit)
                ack = future_ack(sent, d)
                if amend_cids:
                    if all(graph.source_effective(c) > d for c in amend_cids) and not ack and not _HISTORICAL_CTX.search(sent):
                        kind = "future_amendment_cited"
                        break
                    continue
                if matched and all(st["status"] == "not_yet_effective" for st in statuses):
                    if not ack:
                        kind = "not_yet_effective_cited"
                        break
                    continue
                if matched and all(st["status"] in ("superseded", "repealed") for st in statuses):
                    by_ids = [sid for st in statuses for sid in st["amended_by"]]
                    if not (_HISTORICAL_CTX.search(sent) or _has_amending_mention(sent, by_ids, graph)):
                        kind = f"{statuses[0]['status']}_cited_as_current"
                        break
                dates = graph.deferred_dates(doc, cit["dieu"], cit["khoan"], cit["diem"], d)
                if dates and not ack:
                    kind, extra = "not_yet_applicable_cited", {"applies_from": dates}
                    break
            if kind:
                add(kind, cit, **extra)
            elif amend_cids:
                ap = sorted({a[0] for cid in amend_cids for e in graph.by_source[cid] if e.effective_from <= d for a in e.applies_from if to_date(a[0]) > d})
                if ap and not any(future_ack(x, d) for x in sents):
                    warnings.append({"id": q["id"], "ref": cit, "warning": "deferred_application_not_acknowledged", "applies_from": ap})

        # Số tiền của bản sửa đổi chưa hiệu lực dùng cho điều khoản đang hiệu lực được trích trong cùng câu
        for sent, cids in sent_chunks.items():
            amts = _extract_amounts(sent)
            if not amts or future_ack(sent, d):
                continue
            cur = [c for c in cids if graph.source_effective(c) is None and graph.status(c, d)["status"] in ("in_force", "modified", "maybe_modified")]
            fut = set()
            for c in cur:
                for e in graph.by_target.get(c, ()):
                    if e.effective_from > d:
                        for sid in e.source_ids:
                            fut |= _extract_amounts(graph.chunks[sid].get("text", ""))
            have = set().union(*[_extract_amounts(graph.chunks[c].get("text", "")) for c in cids]) if cids else set()
            bad = sorted(a for a in amts if a in fut and a not in have)
            if bad:
                add("future_amount_used", sent_cit[sent], amounts=bad)
    bad_ids = {e["id"] for e in errors}
    return {
        "n_checked": checked,
        "n_questions_with_error": len(bad_ids),
        "temporal_error_rate": round(len(bad_ids) / max(checked, 1), 4),
        "errors": errors,
        "n_warnings": len(warnings),
        "warnings": warnings,
    }


def _is_refused(res, behavior="answer"):
    if isinstance(res, dict) and isinstance(res.get("refused"), bool):
        return res["refused"]
    ans = (res or {}).get("answer") or ""
    if behavior == "correct_false_premise":
        return bool(_PREMISE_CORRECTION.search(ans) or REFUSAL.search(ans))
    return bool(REFUSAL.search(ans))


def refusal_metrics(questions, results):
    """Đánh giá từ chối 2 chiều: thu hồi trên câu nên từ chối + từ chối thừa trên câu trả lời được."""
    should_items, over_refusals = [], []
    for q in questions:
        beh = q.get("expected_behavior", "answer")
        res = results.get(q["id"], {})
        refused = _is_refused(res, beh)
        if beh.startswith(("refuse", "correct_false")):
            should_items.append({"id": q["id"], "type": q["type"], "expected_behavior": beh, "ok": refused})
        elif beh == "answer" and refused:
            over_refusals.append(q["id"])
    n_should = len(should_items)
    n_ans = sum(1 for q in questions if q.get("expected_behavior", "answer") == "answer")
    return {
        "n_should_refuse": n_should,
        "passed_should_refuse": sum(x["ok"] for x in should_items),
        "refusal_recall": round(sum(x["ok"] for x in should_items) / max(n_should, 1), 4),
        "n_answerable": n_ans,
        "over_refusal_count": len(over_refusals),
        "over_refusal_rate": round(len(over_refusals) / max(n_ans, 1), 4),
        "over_refusal_ids": over_refusals,
        "per_question": should_items,
    }


def _currency_number(raw):
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", raw):
        raw = raw.replace(".", "")
    return Decimal(raw.replace(",", "."))


def _extract_amounts(text: str):
    """Chuẩn hoá các mốc tiền trong văn bản về tập giá trị số (đơn vị đồng)."""
    out = set()
    for m in _MONEY_RE.finditer(_norm(text).lower()):
        # Bỏ chuỗi số quá dài để không xuất giá trị ngoài miền tiền tệ.
        if len(m["hi"]) > 28 or len(m["lo"] or "") > 28:
            continue
        factor = _MONEY_SCALE.get(m["unit"], 1)
        hi = _currency_number(m["hi"])
        out.add(round(hi * factor))
        if m["lo"]:
            lo = _currency_number(m["lo"])
            # "5 đến 8 triệu" dùng chung đơn vị; "500.000 đến 1 triệu" ghi đầu dưới bằng đồng.
            lo_factor = 1 if lo >= 1000 and lo > hi else factor
            out.add(round(lo * lo_factor))
    return out


def grounding_metrics(questions, results, graph):
    """Hai kiểm tra bám ngữ cảnh rẻ:
    - Trích dẫn tới điều khoản không có trong `retrieved_ids`.
    - Số tiền xuất hiện trong đáp án nhưng không có trong văn bản các chunk đã truy xuất."""
    ungrounded_cit_qs, ungrounded_amt_qs, missing_retrieval, checked = [], [], [], 0
    for q in questions:
        res = results.get(q["id"], {})
        ret_ids = res.get("retrieved_ids")
        if ret_ids is None and isinstance(res.get("retrieved"), list):
            ret_ids = [h.get("id") for h in res["retrieved"] if isinstance(h, dict)]
        if ret_ids is None:
            missing_retrieval.append(q["id"])
            continue
        checked += 1
        ret_set = set(ret_ids)
        # Mở rộng tập ID hợp lệ sang các đích bị sửa bởi chunk sửa đổi có trong `ret_set` (vì chunk sửa đổi trích nguyên văn điều bị sửa)
        grounded_ids = set(ret_set)
        for rid in ret_set:
            for e in graph.by_source.get(rid, ()):
                if e.status == "superseded":
                    grounded_ids.update(e.target_ids)
        visible = res.get("context_body_ids", ret_ids)
        ctx_text = "\n".join(graph.chunks[i].get("index_text") or graph.chunks[i].get("text", "") for i in visible if i in graph.chunks)
        ctx_amounts = _extract_amounts(ctx_text)
        for cit in _get_citations(q, res, mode="all"):
            matched = _resolve_chunks_for_citation(cit, graph, grounded_ids)
            if not matched or not any(c["id"] in grounded_ids for c in matched):
                # Chấp nhận nếu là đích mới (`new_targets`) của một chunk sửa đổi nằm trong `ret_set`
                is_new_in_ret = any(
                    (cit["doc"] or cit.get("inferred_doc")) in (None, e.amended_doc) and _matches_new_target(cit, nt)
                    for rid in ret_set for e in graph.by_source.get(rid, ()) for nt in e.new_targets
                )
                if not is_new_in_ret:
                    ungrounded_cit_qs.append({"id": q["id"], "ref": cit})
        ans_amounts = _extract_amounts(res.get("answer", ""))
        missing_amt = sorted(a for a in ans_amounts if a not in ctx_amounts)
        if missing_amt:
            ungrounded_amt_qs.append({"id": q["id"], "amounts": missing_amt})
    return {
        "n_checked": checked,
        "missing_retrieval_ids": missing_retrieval,
        "ungrounded_citation_questions": len({x["id"] for x in ungrounded_cit_qs}),
        "ungrounded_citation_rate": round(len({x["id"] for x in ungrounded_cit_qs}) / max(checked, 1), 4),
        "ungrounded_amount_questions": len(ungrounded_amt_qs),
        "ungrounded_amount_rate": round(len(ungrounded_amt_qs) / max(checked, 1), 4),
        "citation_details": ungrounded_cit_qs,
        "amount_details": ungrounded_amt_qs,
    }


_OK_FINISH = {"", "STOP", "STOP_SEQUENCE", "END_TURN", "DRY_RUN"}


def result_validity(res):
    """None nếu kết quả hợp lệ để chấm; ngược lại là lý do HẠ TẦNG (không phải lỗi của mô hình):
    missing (chưa chạy) / error (lỗi gọi API) / truncated (hết `max_tokens`) / blocked (bị chặn: SAFETY...) / empty (rỗng)."""
    if not res:
        return "missing"
    if res.get("error"):
        return "error"
    fr = str(res.get("finish_reason") or "").upper()
    if fr == "DRY_RUN":
        return "dry_run"
    if fr not in _OK_FINISH:
        return "truncated" if fr in ("MAX_TOKENS", "LENGTH") else "blocked"
    if not (res.get("answer") or "").strip() and res.get("refused") is not True and not res.get("citations"):
        return "empty"
    return None


def evaluate_generation(questions, results, graph, exclude_invalid=True):
    """Tổng hợp đánh giá lớp sinh: facts + trích dẫn (chunk/dieu) + lỗi thời gian + từ chối 2 chiều + bám ngữ cảnh.
    Câu có kết quả không hợp lệ do hạ tầng (lỗi API, cắt cụt, bị chặn, rỗng, chưa chạy) bị LOẠI khỏi mẫu số và liệt kê ở `validity`
    (không bị tính như mô hình trả lời sai). Đặt exclude_invalid=False để chấm tất cả."""
    reasons = {q["id"]: result_validity(results.get(q["id"])) for q in questions}
    qs = [q for q in questions if not reasons[q["id"]]] if exclude_invalid else list(questions)
    n_struct = sum(1 for q in qs if (results.get(q["id"]) or {}).get("structured"))
    n_json_fail = sum(1 for q in qs if (results.get(q["id"]) or {}).get("structured") and (results.get(q["id"]) or {}).get("json_ok") is False)
    return {
        "validity": {
            "n_questions": len(questions),
            "n_evaluated": len(qs),
            "n_invalid": sum(1 for v in reasons.values() if v),
            "invalid": [{"id": k, "reason": v} for k, v in reasons.items() if v],
            "excluded": bool(exclude_invalid),
            "n_structured": n_struct,
            "n_json_fail": n_json_fail,
            "json_ok_rate": round(1 - n_json_fail / n_struct, 4) if n_struct else None,
        },
        "answer_metrics": answer_metrics(qs, results),
        "citations": {
            "chunk": citation_metrics(qs, results, level="chunk", graph=graph),
            "dieu": citation_metrics(qs, results, level="dieu", graph=graph),
        },
        "temporal": temporal_errors(qs, results, graph),
        "refusal": refusal_metrics(qs, results),
        "grounding": grounding_metrics(qs, results, graph),
    }


def _load_predictions(path, questions):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if "per_question" in raw:
        raw = raw["per_question"]
    return {q["id"]: (raw.get(q["id"]) or {}) for q in questions}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/baseline.yaml")
    ap.add_argument("--split", default="dev", choices=["dev", "test", "all"])
    ap.add_argument("--predictions", default=None)
    ap.add_argument("--oracle", action="store_true", help="Chạy kiểm thử trên chính đáp án mẫu trong eval/questions.jsonl")
    ap.add_argument("--include-invalid", action="store_true", help="Chấm cả các câu lỗi API / cắt cụt / rỗng (mặc định: loại khỏi mẫu số, liệt kê ở validity)")
    args = ap.parse_args()

    cfg = load_config(args.config)
    qs = [json.loads(l) for l in open(cfg["eval"]["questions"], encoding="utf-8")]
    qs = [q for q in qs if args.split == "all" or q.get("split") == args.split]
    graph = build_graph(cfg, load_corpus(cfg))
    if args.oracle:
        res = {q["id"]: {"answer": q["answer"],
                         "retrieved_ids": sorted({cid for ref in q["gold_refs"] for cid in _gold_chunk_ids(ref, graph)})}
               for q in qs}
    elif args.predictions:
        res = _load_predictions(args.predictions, qs)
    else:
        raise SystemExit("Cần truyền --oracle hoặc --predictions <file.json>.")

    print(json.dumps(evaluate_generation(qs, res, graph, exclude_invalid=not args.include_invalid), ensure_ascii=False, indent=2))
