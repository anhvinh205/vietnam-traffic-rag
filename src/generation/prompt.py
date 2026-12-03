"""Xây dựng prompt pháp lý có nhận thức thời gian (`as_of`, `status`, `applies_from`), đầu ra JSON có cấu trúc
và chính sách rút gọn chunk `superseded` khi bản sửa đổi đã có mặt trong ngữ cảnh."""
import datetime
import re

SYSTEM_PROMPT = """Bạn là trợ lý tra cứu pháp luật giao thông đường bộ Việt Nam (Luật 36/2024/QH15, Luật 118/2025/QH15, NĐ 168/2024/NĐ-CP, NĐ 238/2026/NĐ-CP).
Chỉ được trả lời dựa trên các đoạn văn bản pháp luật được cung cấp trong Ngữ cảnh. Tuân thủ nghiêm các quy tắc sau:
1. Hiệu lực theo ngày tham chiếu (`as_of`):
   - Chỉ áp dụng điều khoản đang có hiệu lực (`in_force` hoặc `amendment_in_force`).
   - Nếu đoạn có trạng thái `superseded` hoặc `repealed`, KHÔNG được trích như quy định đang áp dụng tại `as_of`; phải ưu tiên đoạn sửa đổi (`amendment_in_force` / `amended_by`), hoặc nêu rõ đó là quy định trước khi bị sửa/bãi bỏ.
   - Nếu đoạn có trạng thái `not_yet_effective` hoặc có mốc `applies_from` muộn hơn `as_of`, phải nói rõ CHƯA có hiệu lực / CHƯA áp dụng tại `as_of` và nêu đúng ngày hiệu lực/áp dụng.
2. Trích dẫn chính xác căn cứ theo dạng `(điểm ... khoản ... Điều ... <số hiệu văn bản>)` đúng với đoạn đã dùng.
3. Nếu ngữ cảnh chứa đầy đủ quy định nhưng hành vi không có trong danh mục bị xử phạt/trừ điểm, hãy nêu rõ không thuộc trường hợp bị phạt/trừ điểm kèm căn cứ.
4. Nếu câu hỏi ngoài phạm vi luật giao thông trong corpus, thiếu thông tin thực tế (giá bán, nơi mua, thao tác nộp trực tuyến...), hoặc nêu điều/khoản không tồn tại, hãy TỪ CHỐI thẳng thắn hoặc bác bỏ tiền đề sai, tuyệt đối KHÔNG suy diễn hay bịa thêm."""

JSON_INSTRUCTIONS = """Trả về ĐÚNG 1 JSON object (không thêm markdown bao ngoài) theo schema:
{
  "answer": "Câu trả lời tiếng Việt ngắn gọn, chính xác, kèm trích dẫn trong ngoặc đơn và nêu rõ ngày hiệu lực/áp dụng nếu có.",
  "citations": [{"doc": "168/2024/NĐ-CP", "dieu": "6", "khoan": "3", "diem": "a"}],
  "refused": false,
  "caveats": ["Các lưu ý về thời điểm as_of, hiệu lực muộn hoặc giới hạn phạm vi nếu có"]
}
Nếu phải từ chối hoặc bác bỏ tiền đề sai, đặt "refused": true và nêu rõ lý do trong "answer"."""

_STATUS_VI = {
    "in_force": "đang có hiệu lực",
    "amendment_in_force": "văn bản sửa đổi đang có hiệu lực",
    "modified": "bản gốc bị sửa một phần (xem văn bản sửa đổi kèm theo)",
    "superseded": "ĐÃ BỊ THAY THẾ tại as_of (không dùng như quy định hiện hành)",
    "repealed": "ĐÃ BỊ BÃI BỎ tại as_of (không còn hiệu lực)",
    "maybe_modified": "có thể bị sửa một phần ở cấp Điều",
    "not_yet_effective": "CHƯA CÓ HIỆU LỰC tại as_of",
}

_DATE_DMY = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_DATE_ISO = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def extract_as_of(question: str, default_date=None) -> str:
    """Trích ngày tham chiếu từ câu hỏi (`01/03/2026`, `2026-03-01`); mặc định là ngày hiện tại nếu hỏi 'hôm nay' hoặc không nêu."""
    m = _DATE_ISO.search(question or "")
    if m:
        return datetime.date.fromisoformat(m.group(1)).isoformat()
    m = _DATE_DMY.search(question or "")
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return datetime.date(y, mo, d).isoformat()
    if default_date is not None:
        return str(default_date)
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=7))).date().isoformat()


def compact_replacements(hit, present_ids, superseded_context):
    replacements = hit.get("replaced_by")
    if replacements is None:
        replacements = hit.get("amended_by") or []
    if superseded_context == "compact" and hit.get("status") in ("superseded", "repealed") and present_ids:
        return [cid for cid in replacements if cid in present_ids]
    return []


def format_hit(hit, chunk_map, rank, include_status=True, present_ids=None, superseded_context="compact"):
    """Định dạng một chunk truy xuất để đưa vào prompt."""
    cid = hit["id"]
    chunk = chunk_map[cid]
    st = hit.get("status", "in_force")
    if include_status:
        meta = [f"trạng_thái={st} ({_STATUS_VI.get(st, st)})"]
        if hit.get("effective_from"):
            meta.append(f"hiệu_lực_từ={hit['effective_from']}")
        if hit.get("applies_from"):
            ap = "; ".join(f"{a['from']} ({a['ap_dung']})" for a in hit["applies_from"])
            meta.append(f"áp_dụng_riêng={ap}")
        if hit.get("amended_by"):
            meta.append("bị_sửa_bởi=" + ", ".join(hit["amended_by"]))
        if hit.get("explained_by"):
            meta.append("giải_thích_tại=" + ", ".join(hit["explained_by"]))
        header = f"[{rank}] {cid} | " + " | ".join(meta)
    else:
        header = f"[{rank}] {cid}"

    # Chỉ rút gọn khi văn bản THAY THẾ THẬT (cạnh superseded/repealed) có trong ngữ cảnh; nguồn chỉ đổi cụm từ (vd 238|19) không đủ.
    replaced_by = compact_replacements(hit, present_ids, superseded_context)
    if replaced_by:
        body = f"[Bản gốc đã bị thay/bãi bỏ bởi {', '.join(replaced_by)} — xem văn bản sửa đổi trong ngữ cảnh.]"
    else:
        body = chunk.get("index_text") or chunk.get("text", "")
    return f"{header}\n{body}"


def build_messages(
    question,
    hits,
    chunk_map,
    as_of=None,
    include_status=True,
    superseded_context="compact",
    structured_output=True,
):
    """Tạo `(system_prompt, user_prompt)` với chính sách ngữ cảnh và schema JSON."""
    present_ids = {h["id"] for h in hits}
    ctx = "\n\n".join(
        format_hit(h, chunk_map, i + 1, include_status=include_status, present_ids=present_ids, superseded_context=superseded_context)
        for i, h in enumerate(hits)
    )
    resolved_date = as_of or extract_as_of(question)
    date_line = f"Ngày tham chiếu (as_of): {resolved_date}"
    sys_p = SYSTEM_PROMPT + ("\n\n" + JSON_INSTRUCTIONS if structured_output else "")
    user_p = (
        f"{date_line}\n"
        f"Câu hỏi: {question}\n\n"
        f"Ngữ cảnh pháp luật:\n{ctx}\n\n"
        "Hãy trả lời chỉ dựa vào ngữ cảnh và ngày tham chiếu trên."
    )
    return sys_p, user_p
