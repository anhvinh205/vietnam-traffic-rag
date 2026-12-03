"""Lớp dịch vụ dùng chung cho FastAPI và Streamlit (không phụ thuộc framework web).

Luồng `ask`:  câu hỏi → xác định ngày tham chiếu `as_of` → truy xuất theo thời điểm (đồ thị sửa đổi) → prompt có trạng thái pháp lý →
LLM trả JSON → kiểm tra sau sinh (trích dẫn có nằm trong ngữ cảnh không; có trích điều khoản đã bị thay / chưa hiệu lực không).

Kiểm tra sau sinh dùng CHÍNH bộ chấm lỗi thời gian của phần đánh giá (`src/eval/generation.py::temporal_errors`), nên lỗi được cảnh báo
lúc chạy giống với lỗi được đo lúc đánh giá. Khi LLM không dùng được (thiếu key, hết quota, lỗi mạng) dịch vụ hạ cấp về chế độ chỉ tra cứu
(`degraded=True`, vẫn trả các nguồn) thay vì trả lỗi.

Biến môi trường (xem `.env.example`): CONFIG_PATH, RETRIEVER (bm25|hybrid), LLM_ENABLED, GENERATION_PROVIDER/MODEL/BASE_URL,
LLM_DELAY_S, LLM_CACHE_DIR, GEMINI_API_KEY | OPENAI_API_KEY | GROQ_API_KEY | OPENROUTER_API_KEY, GIT_SHA.
"""
import datetime
import json
import logging
import os
import re
import unicodedata
import time
from pathlib import Path

from src.config import load_config
from src.eval.citations import normalize_doc
from src.eval.generation import temporal_errors
from src.generation.llm import FreeTierLLM, _resolve_api_key, llm_error_message
from src.generation.prompt import build_messages, extract_as_of
from src.retrieval.amendments import build_graph, to_date, wrap_temporal
from src.retrieval.corpus import corpus_sha256, load_corpus
from src.retrieval.retrievers import BM25Retriever, DenseRetriever, HybridRetriever
from src.version import __version__

log = logging.getLogger("vnrag.service")

VN_TZ = datetime.timezone(datetime.timedelta(hours=7))          # Việt Nam không có giờ mùa hè
MAX_QUESTION_CHARS = 1000
DISCLAIMER = ("Thông tin tham khảo do hệ thống tự động tạo từ các văn bản pháp luật đã nạp; không phải tư vấn pháp lý. "
              "Hãy đối chiếu văn bản chính thức và hỏi cơ quan có thẩm quyền hoặc luật sư trước khi áp dụng.")
STATUS_VI = {
    "in_force": "Đang hiệu lực",
    "superseded": "Đã bị thay thế",
    "repealed": "Đã bị bãi bỏ",
    "modified": "Đã được sửa đổi một phần",
    "maybe_modified": "Có thể đã được sửa đổi",
    "not_yet_effective": "Chưa có hiệu lực",
    "amendment_in_force": "Văn bản sửa đổi (đã có hiệu lực)",
    "amendment_not_yet_effective": "Văn bản sửa đổi (chưa có hiệu lực)",
}
GUARDRAIL_VI = {
    "superseded_cited_as_current": "Câu trả lời dẫn một điều khoản đã bị thay thế như đang áp dụng.",
    "repealed_cited_as_current": "Câu trả lời dẫn một điều khoản đã bị bãi bỏ như đang áp dụng.",
    "future_amendment_cited": "Câu trả lời dẫn một văn bản sửa đổi chưa có hiệu lực như đang áp dụng.",
    "not_yet_effective_cited": "Câu trả lời dẫn một điều khoản chưa có hiệu lực như đang áp dụng.",
    "not_yet_applicable_cited": "Câu trả lời dẫn một vị trí có mốc áp dụng muộn nhưng không nêu mốc đó.",
    "future_amount_used": "Câu trả lời nêu số tiền chỉ có trong bản sửa đổi chưa có hiệu lực.",
}


class ServiceError(Exception):
    """Lỗi do đầu vào hoặc cấu hình; `status` là mã HTTP gợi ý cho lớp API."""

    def __init__(self, code, message, status=422):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def today_vn():
    return datetime.datetime.now(VN_TZ).date()


def citation_label(c):
    """`điểm m khoản 3 Điều 6 168/2024/NĐ-CP` (từ một chunk hoặc một trích dẫn)."""
    parts = []
    if c.get("diem"):
        parts.append(f"điểm {c['diem']}")
    if c.get("khoan"):
        parts.append(f"khoản {c['khoan']}")
    parts.append(f"Điều {c['dieu']}")
    doc = c.get("doc") or c.get("doc_id")
    return " ".join(parts) + (f" {doc}" if doc else "")


class LegalQAService:
    """Dịch vụ hỏi đáp pháp luật theo thời điểm. Có thể dựng bằng `from_config` hoặc tiêm thẳng các thành phần (dùng cho test)."""

    def __init__(self, cfg, corpus, graph, retriever, llm=None, retriever_name=None, retriever_requested=None,
                 doc_meta=None, startup_warnings=None, clock=today_vn, git_sha=None):
        self.cfg = cfg
        self.corpus = corpus
        self.chunks = {c["id"]: c for c in corpus}
        self.graph = graph
        self.retriever = retriever
        self.retriever_name = retriever_name or getattr(getattr(retriever, "base", retriever), "name", "bm25")
        self.retriever_requested = retriever_requested or self.retriever_name
        self.llm = llm
        self.doc_meta = doc_meta or {}
        self.startup_warnings = list(startup_warnings or [])
        self.clock = clock
        self.git_sha = git_sha or os.environ.get("GIT_SHA", "unknown")
        self.corpus_sha = corpus_sha256(corpus)
        gcfg = cfg.get("generation", {})
        self.gen_top_k = int(gcfg.get("top_k", 12))
        self.superseded_context = gcfg.get("superseded_context", "compact")
        self.structured = bool(gcfg.get("structured_output", True))
        self.earliest_effective = min((m["ngay_hieu_luc"] for m in self.doc_meta.values() if m.get("ngay_hieu_luc")), default=None)

    # ------------------------------------------------------------------ dựng từ cấu hình + biến môi trường
    @classmethod
    def from_config(cls, config_path=None, env=None):
        env = os.environ if env is None else env
        cfg = load_config(config_path or env.get("CONFIG_PATH", "configs/baseline.yaml"))
        warnings = []
        corpus = load_corpus(cfg)
        graph = build_graph(cfg, corpus)
        if graph.unresolved:
            raise ValueError(f"Đồ thị sửa đổi có {len(graph.unresolved)} vị trí không hợp lệ: {graph.unresolved[0]}")
        requested = env.get("RETRIEVER", "bm25").lower()
        bm = BM25Retriever(corpus, cfg)
        base = bm
        if requested in ("hybrid", "dense"):
            try:
                dn = DenseRetriever(corpus, cfg, cache_dir=cfg.get("artifacts_dir"))
                base = dn if requested == "dense" else HybridRetriever(bm, dn, **cfg["hybrid"])
            except Exception as e:      # thiếu sentence-transformers / chưa tải model / chưa có cache embedding
                warnings.append(f"Không dựng được retriever '{requested}' ({type(e).__name__}); dùng bm25. Xem README, mục Docker (WITH_DENSE).")
                log.warning("retriever %s không khả dụng: %s", requested, e)
        retriever = wrap_temporal(base, cfg, corpus, graph=graph)
        manifest = {}
        mp = Path(cfg.get("temporal", {}).get("manifest", "data/manifest.json"))
        if mp.exists():
            manifest = {v["so_hieu"]: {k: v.get(k) for k in ("so_hieu", "ngay_thong_qua", "ngay_hieu_luc", "nguon")}
                        for v in json.loads(mp.read_text(encoding="utf-8")).values()}
        llm = cls._build_llm(cfg, env, warnings)
        return cls(cfg, corpus, graph, retriever, llm, retriever_name=base.name, retriever_requested=requested,
                   doc_meta=manifest, startup_warnings=warnings, git_sha=env.get("GIT_SHA"))

    @staticmethod
    def _build_llm(cfg, env, warnings):
        if env.get("LLM_ENABLED", "true").lower() in ("0", "false", "no"):
            return None
        g = dict(cfg.get("generation", {}))
        provider = env.get("GENERATION_PROVIDER", g.get("provider", "gemini"))
        base_url = env.get("GENERATION_BASE_URL", g.get("base_url", ""))
        key = _resolve_api_key(provider, env=env) or _resolve_api_key(provider)
        if provider == "gemini" and not key:
            warnings.append("Chưa đặt GEMINI_API_KEY: chạy ở chế độ chỉ tra cứu (không sinh câu trả lời).")
            return None
        if provider != "gemini" and not base_url:
            warnings.append("Provider openai_compat cần GENERATION_BASE_URL: chạy ở chế độ chỉ tra cứu.")
            return None
        cache = env.get("LLM_CACHE_DIR", g.get("cache_dir"))
        return FreeTierLLM(
            provider=provider, api_key=key, model=env.get("GENERATION_MODEL", g.get("model", "gemini-2.5-flash")), base_url=base_url,
            temperature=g.get("temperature", 0.0), max_tokens=g.get("max_tokens", 1024), thinking_budget=g.get("thinking_budget", 0),
            structured_output=bool(g.get("structured_output", True)), delay_s=float(env.get("LLM_DELAY_S", g.get("delay_s", 4.0))),
            cache_dir=cache or None, max_concurrent=int(env.get("LLM_MAX_CONCURRENT", 4)))

    # ------------------------------------------------------------------ tiện ích
    @property
    def llm_available(self):
        return self.llm is not None

    def _check_question(self, question):
        q = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", question or "").strip()
        if not q:
            raise ServiceError("empty_question", "Câu hỏi không được để trống.")
        if len(q) > MAX_QUESTION_CHARS:
            raise ServiceError("question_too_long", f"Câu hỏi dài quá {MAX_QUESTION_CHARS} ký tự.")
        return q

    def _resolve_as_of(self, question, as_of):
        """Ưu tiên `as_of` truyền vào; nếu không thì ngày trong câu hỏi; nếu không thì hôm nay (giờ Việt Nam)."""
        if as_of:
            try:
                d = to_date(as_of)
            except ValueError:
                raise ServiceError("invalid_as_of", "as_of phải có dạng YYYY-MM-DD.") from None
            if not (2000 <= d.year <= 2100):
                raise ServiceError("invalid_as_of", "as_of ngoài khoảng 2000–2100.")
            return d.isoformat(), "request"
        try:
            found = extract_as_of(question, default_date="")
        except ValueError:
            raise ServiceError("invalid_as_of", "Ngày trong câu hỏi không hợp lệ.") from None
        if found:
            return self._resolve_as_of("", found)[0], "question"
        return self.clock().isoformat(), "default_today"

    def _date_warnings(self, as_of):
        w, d = [], to_date(as_of)
        if self.earliest_effective and d < to_date(self.earliest_effective):
            w.append(f"Ngày tham chiếu {as_of} trước khi các văn bản được nạp có hiệu lực ({self.earliest_effective}); kết quả có thể không áp dụng.")
        if d > self.clock():
            w.append(f"Ngày tham chiếu {as_of} ở tương lai: kết quả chỉ dựa trên văn bản đã được nạp, chưa tính các sửa đổi ban hành sau.")
        return w

    def _source(self, hit, rank, include_text=True):
        c = self.chunks[hit["id"]]
        st = hit.get("status", "in_force")
        out = {
            "rank": rank, "id": hit["id"], "doc": c["doc"], "dieu": c["dieu"], "khoan": c["khoan"], "diem": c["diem"],
            "citation": citation_label(c), "breadcrumb": c.get("breadcrumb"), "score": hit.get("score"),
            "status": st, "status_vi": STATUS_VI.get(st, st), "effective_from": hit.get("effective_from"),
            "amended_by": hit.get("amended_by") or [], "replaced_by": hit.get("replaced_by") or [],
            "explained_by": hit.get("explained_by") or [], "applies_from": hit.get("applies_from") or [],
            "pending_application": hit.get("pending_application", []),
            "pulled": bool(hit.get("pulled")),
        }
        if include_text:
            out["text"] = c.get("text", "")
        return out

    # ------------------------------------------------------------------ API nghiệp vụ
    def info(self):
        docs = {}
        for c in self.corpus:
            docs.setdefault(c["doc"], 0)
            docs[c["doc"]] += 1
        return {
            "version": __version__, "git_sha": self.git_sha,
            "retriever": self.retriever_name, "retriever_requested": self.retriever_requested, "temporal": True,
            "llm": {"configured": self.llm_available, "provider": getattr(self.llm, "provider", None), "model": getattr(self.llm, "model", None)},
            "corpus": {"n_chunks": len(self.corpus), "sha256": self.corpus_sha,
                       "documents": [{"doc": d, "n_chunks": n, **{k: v for k, v in self.doc_meta.get(d, {}).items() if k != "so_hieu"}} for d, n in docs.items()]},
            "amendment_graph": {"n_edges": len(self.graph.edges), "n_deferred_positions": len(self.graph.deferred_refs), "unresolved": len(self.graph.unresolved)},
            "today": self.clock().isoformat(), "startup_warnings": self.startup_warnings, "disclaimer": DISCLAIMER,
        }

    def retrieve(self, question, as_of=None, top_k=8, include_text=True):
        t0 = time.perf_counter()
        q = self._check_question(question)
        as_of, src = self._resolve_as_of(q, as_of)
        hits = self.retriever.search(q, int(top_k), as_of=as_of)
        return {
            "question": q, "as_of": as_of, "as_of_source": src, "retriever": self.retriever_name, "top_k": int(top_k),
            "sources": [self._source(h, i, include_text) for i, h in enumerate(hits, 1)],
            "warnings": self._date_warnings(as_of),
            "latency_ms": {"retrieval": round((time.perf_counter() - t0) * 1000, 1)}, "disclaimer": DISCLAIMER,
        }

    def ask(self, question, as_of=None, top_k=None, use_llm=True, include_text=True):
        t0 = time.perf_counter()
        q = self._check_question(question)
        as_of, src = self._resolve_as_of(q, as_of)
        k = int(top_k or self.gen_top_k)
        t1 = time.perf_counter()
        hits = self.retriever.search(q, k, as_of=as_of)
        t_ret = (time.perf_counter() - t1) * 1000
        sources = [self._source(h, i, include_text) for i, h in enumerate(hits, 1)]
        out = {
            "question": q, "as_of": as_of, "as_of_source": src, "retriever": self.retriever_name,
            "answer": None, "refused": None, "caveats": [], "citations": [], "sources": sources, "guardrail": [],
            "warnings": self._date_warnings(as_of), "degraded": False, "llm_error": None,
            "model": getattr(self.llm, "model", None), "usage": {}, "finish_reason": None, "cached": False, "disclaimer": DISCLAIMER,
        }
        if not use_llm:
            out["latency_ms"] = {"retrieval": round(t_ret, 1), "llm": 0.0, "total": round((time.perf_counter() - t0) * 1000, 1)}
            return out
        if not self.llm_available:
            out["degraded"] = True
            out["llm_error"] = "LLM chưa được cấu hình (thiếu API key hoặc LLM_ENABLED=false); chỉ trả về các nguồn tra cứu."
            out["latency_ms"] = {"retrieval": round(t_ret, 1), "llm": 0.0, "total": round((time.perf_counter() - t0) * 1000, 1)}
            return out

        sys_p, usr_p = build_messages(q, hits, self.chunks, as_of=as_of, include_status=True,
                                      superseded_context=self.superseded_context, structured_output=self.structured)
        t2 = time.perf_counter()
        try:
            resp = self.llm.call(sys_p, usr_p)
        except Exception as e:      # hết quota, lỗi mạng, key sai...: hạ cấp, không làm hỏng cả yêu cầu
            out["degraded"] = True
            out["llm_error"] = llm_error_message(e, self.llm)
            log.warning("llm lỗi: %s", out["llm_error"])
            out["latency_ms"] = {"retrieval": round(t_ret, 1), "llm": round((time.perf_counter() - t2) * 1000, 1),
                                 "total": round((time.perf_counter() - t0) * 1000, 1)}
            return out
        p = resp["parsed"]
        out.update(answer=p["answer"], refused=p["refused"], caveats=[str(c) for c in (p["caveats"] or [])],
                   usage=resp["usage"], finish_reason=resp["finish_reason"], cached=resp["cached"])
        if not (p["answer"] or "").strip():
            out.update(answer=None, refused=None, degraded=True, llm_error="Mô hình trả về câu trả lời rỗng.")
        else:
            out["citations"] = self._check_citations(p["citations"], sources)
            try:
                out["guardrail"], notices = self._guardrail(as_of, p["answer"], p["citations"], [s["id"] for s in sources])
                out["warnings"].extend(notices)
            except Exception:
                log.exception("Lỗi hậu kiểm câu trả lời")
                out["warnings"].append("Không thể kiểm tra hiệu lực của các điều khoản trong câu trả lời.")
        if resp["finish_reason"] and str(resp["finish_reason"]).upper() not in ("STOP", "STOP_SEQUENCE", "END_TURN"):
            out["warnings"].append(f"Câu trả lời có thể bị cắt cụt hoặc bị chặn (finish_reason={resp['finish_reason']}).")
        if self.structured and not p["json_ok"]:
            out["warnings"].append("Mô hình không trả JSON đúng định dạng: danh sách trích dẫn không có, hãy đối chiếu các nguồn bên dưới.")
        bad = [c for c in out["citations"] if not c["in_sources"]]
        if bad:
            out["warnings"].append("Có trích dẫn không nằm trong các nguồn được cung cấp cho mô hình: " + "; ".join(c["label"] for c in bad))
        out["latency_ms"] = {"retrieval": round(t_ret, 1), "llm": round((time.perf_counter() - t2) * 1000, 1), "total": round((time.perf_counter() - t0) * 1000, 1)}
        return out

    # ------------------------------------------------------------------ hậu kiểm
    def _check_citations(self, citations, sources):
        """Chuẩn hoá số hiệu văn bản và đánh dấu trích dẫn có nằm trong các nguồn đã cung cấp hay không."""
        res = []
        for c in citations or []:
            if not isinstance(c, dict) or not c.get("dieu"):
                continue
            doc = normalize_doc(c.get("doc"))
            dieu = re.sub(r"^(điều|dieu)\s*", "", unicodedata.normalize("NFC", str(c["dieu"])).strip().lower())
            khoan = re.sub(r"^(khoản|khoan)\s*", "", unicodedata.normalize("NFC", str(c.get("khoan") or "")).strip().lower()) or None
            diem = re.sub(r"^(điểm|diem)\s*", "", unicodedata.normalize("NFC", str(c.get("diem") or "")).strip().lower()) or None
            match = [s for s in sources if s["dieu"] == dieu and (doc is None or s["doc"] == doc)
                     and (khoan is None or s["khoan"] == khoan) and (diem is None or s["diem"] == diem)]
            ref = {"doc": doc, "dieu": dieu, "khoan": khoan, "diem": diem}
            res.append({**ref, "label": citation_label(ref), "in_sources": bool(match), "source_ids": [s["id"] for s in match],
                        "status": match[0]["status"] if match else None})
        return res

    def _guardrail(self, as_of, answer, citations, retrieved_ids):
        """Chạy bộ kiểm tra lỗi thời gian của phần đánh giá trên câu trả lời vừa sinh."""
        r = temporal_errors([{"id": "x", "as_of": as_of, "gold_refs": []}],
                            {"x": {"answer": answer or "", "citations": citations, "retrieved_ids": retrieved_ids}}, self.graph)
        out = []
        for e in r["errors"]:
            ref = {k: e["ref"].get(k) for k in ("doc", "dieu", "khoan", "diem")}
            ref["doc"] = ref["doc"] or e["ref"].get("inferred_doc")
            out.append({"error": e["error"], "message": GUARDRAIL_VI.get(e["error"], e["error"]), "ref": ref, "label": citation_label(ref),
                        **({"applies_from": e["applies_from"]} if "applies_from" in e else {}),
                        **({"amounts": e["amounts"]} if "amounts" in e else {})})
        notices = [f"{citation_label(w['ref'])} có quy định áp dụng muộn từ {', '.join(w['applies_from'])}."
                   for w in r["warnings"]]
        return out, notices

    def provision(self, chunk_id, as_of=None, include_history=True):
        """Một điều khoản + trạng thái tại `as_of` + lịch sử sửa đổi (các cạnh trong đồ thị)."""
        c = self.chunks.get(chunk_id)
        if c is None:
            raise ServiceError("not_found", f"Không có chunk '{chunk_id}'.", status=404)
        as_of, _ = self._resolve_as_of("", as_of)
        d = to_date(as_of)
        st = self.graph.status(chunk_id, as_of)
        src_eff = self.graph.source_effective(chunk_id)         # khác None khi đây là chunk của văn bản sửa đổi
        if src_eff is not None:
            status, eff = ("amendment_in_force" if src_eff <= d else "amendment_not_yet_effective"), src_eff.isoformat()
        else:
            status, eff = st["status"], st.get("effective_from")
        out = {
            "id": chunk_id, "doc": c["doc"], "dieu": c["dieu"], "khoan": c["khoan"], "diem": c["diem"], "citation": citation_label(c),
            "breadcrumb": c.get("breadcrumb"), "text": c.get("text", ""), "as_of": as_of, "status": status, "effective_from": eff,
            "amended_by": st["amended_by"], "replaced_by": st["replaced_by"], "explained_by": st.get("explained_by", []),
        }
        out["status_vi"] = STATUS_VI.get(out["status"], out["status"])
        if include_history:
            def edge(e, ids):
                return {"id": e.id, "amending_doc": e.amending_doc, "amending_ref": e.amending_ref, "action": e.action, "status": e.status,
                        "effective_from": e.effective_from.isoformat(), "in_force_at_as_of": e.effective_from <= d,
                        "applies_from": [{"from": a, "ap_dung": lb} for a, lb in e.applies_from],
                        "chunks": [{"id": i, "citation": citation_label(self.chunks[i])} for i in ids if i in self.chunks],
                        "new_targets": list(e.new_targets)}
            out["amended_by_edges"] = [edge(e, e.source_ids) for e in sorted(self.graph.by_target.get(chunk_id, []), key=lambda e: e.effective_from)]
            out["amends_edges"] = [edge(e, e.target_ids) for e in sorted(self.graph.by_source.get(chunk_id, []), key=lambda e: e.effective_from)]
            own = self.graph.orig_eff.get(chunk_id)
            out["own_effective_from"] = own[0].isoformat() if own else None
            deferred = [{"from": r[1], "doc": r[2], "dieu": r[3], "khoan": r[4], "diem": r[5], "since": r[0].isoformat()}
                        for r in self.graph.deferred_refs if r[2] == c["doc"] and r[3] == c["dieu"] and r[4] in (None, c["khoan"]) and r[5] in (None, c["diem"])]
            out["deferred_application"] = deferred
        return out
