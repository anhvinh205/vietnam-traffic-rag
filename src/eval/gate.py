"""Cổng chống suy giảm chất lượng truy xuất cho CI: chạy lại retriever xác định (mặc định BM25 + temporal) trên dev,
so với một lần chạy baseline đã lưu (`eval/baselines/`), ghép cặp theo câu, bằng chính công cụ `src/eval/compare.py`.

Thất bại (exit 1) khi:
  1. kho chunk hoặc bộ câu hỏi đổi so với baseline (hash lệch): số liệu không còn so được; cập nhật baseline có chủ đích;
  2. metric chính (`dieu.mrr`) giảm quá `--tolerance` (mặc định 0.005; BM25 tất định nên mọi thay đổi đều do mã/dữ liệu);
  3. có metric nào được nhãn "kém hơn" hoặc "xu hướng kém hơn" (khoảng tin cậy của Δ loại 0 về phía xấu).
Cải thiện không làm hỏng cổng, chỉ nhắc cập nhật baseline.

    python -m src.eval.gate --retriever bm25 --split dev                      # kiểm tra
    python -m src.eval.gate --retriever bm25 --split dev --update-baseline    # sau khi thay đổi có chủ đích (commit kèm lý do)
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from src.config import load_config
from src.eval import compare as C

BAD = ("kém hơn", "xu hướng kém hơn")


def baseline_path(retriever, split, root="eval/baselines"):
    return Path(root) / f"{retriever}_temporal_{split}.json"


def judge(report, meta_hash_problems, primary="dieu.mrr", tolerance=0.005):
    """Hàm thuần: từ báo cáo so sánh (A = baseline, B = mới) trả về (đạt, [lý do], [ghi chú cải thiện])."""
    reasons, notes = list(meta_hash_problems), []
    rows = {r["metric"]: r for r in report["pairs"][0]["rows"]}
    p = rows.get(primary)
    if p is None:
        reasons.append(f"không có metric chính '{primary}' để so sánh")
    elif p["delta"] < -tolerance:
        reasons.append(f"metric chính {primary} giảm {p['delta']:+.4f} (ngưỡng −{tolerance})")
    for m, r in rows.items():
        if r["verdict"] in BAD:
            reasons.append(f"{m}: {r['verdict']} (Δ {r['delta']:+.3f}, CI [{r['ci'][0]:+.3f}; {r['ci'][1]:+.3f}])")
        elif r["delta"] > tolerance and r["verdict"].endswith("tốt hơn"):
            notes.append(f"{m}: cải thiện {r['delta']:+.3f}")
    return (not reasons), list(dict.fromkeys(reasons)), notes


def run_gate(cfg, retriever, split, baseline, primary="dieu.mrr", tolerance=0.005, allow_data_change=False, n_boot=5000):
    from src.eval.run import run as eval_run
    if not Path(baseline).exists():
        raise SystemExit(f"Chưa có baseline {baseline}; tạo bằng --update-baseline.")
    tmp = tempfile.mkdtemp(prefix="gate_")
    try:
        _, fn = eval_run(cfg, retriever, split, out_dir=tmp, temporal=True, config_path=None)
        new_path = str(fn)
        new, old = json.loads(Path(new_path).read_text(encoding="utf-8")), json.loads(Path(baseline).read_text(encoding="utf-8"))
        problems = []
        questions = [json.loads(line) for line in Path(cfg["eval"]["questions"]).read_text(encoding="utf8").splitlines()]
        expected = {q["id"] for q in questions if q.get("split") == split or split == "all"}
        scored = {q["id"] for q in questions if q["id"] in expected and q.get("gold_refs")}
        for name, run in (("baseline", old), ("mới", new)):
            if set(run.get("per_question", {})) != expected:
                problems.append(f"{name}: tập ID không khớp với bộ câu hỏi")
            for level in ("dieu", "chunk"):
                ids = [r["id"] for r in run.get("reachability", []) if r.get("level") == level]
                if set(ids) != scored or len(ids) != len(scored):
                    problems.append(f"{name}: thiếu hoặc trùng kết quả chấm cấp {level}")
        if not allow_data_change:
            if new.get("corpus_sha256") != old.get("corpus_sha256"):
                problems.append(f"corpus_sha256 đổi ({str(old.get('corpus_sha256'))[:10]}… → {str(new.get('corpus_sha256'))[:10]}…): kho chunk khác baseline")
            if new.get("questions_sha256") != old.get("questions_sha256"):
                problems.append("questions_sha256 đổi: bộ câu hỏi khác baseline")
        report, meta = C.run_comparison([f"baseline={baseline}", f"mới={new_path}"], cfg, kind="retrieval", n_boot=n_boot, primary=[primary])
        ok, reasons, notes = judge(report, problems, primary, tolerance)
        return ok, reasons, notes, report, meta, new_path
    finally:
        pass        # giữ file tạm để người dùng xem; hệ điều hành sẽ dọn thư mục tạm


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", default="configs/baseline.yaml"); ap.add_argument("--retriever", default="bm25"); ap.add_argument("--split", default="dev")
    ap.add_argument("--baseline", default=None); ap.add_argument("--primary", default="dieu.mrr"); ap.add_argument("--tolerance", type=float, default=0.005)
    ap.add_argument("--allow-data-change", action="store_true"); ap.add_argument("--update-baseline", action="store_true"); ap.add_argument("--n-boot", type=int, default=5000)
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    base = a.baseline or str(baseline_path(a.retriever, a.split))
    if a.update_baseline:
        from src.eval.run import run as eval_run
        tmp = tempfile.mkdtemp(prefix="gate_")
        _, fn = eval_run(cfg, a.retriever, a.split, out_dir=tmp, temporal=True)
        Path(base).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(fn, base)
        print(f"Đã ghi baseline: {base}")
        return 0
    ok, reasons, notes, report, meta, new_path = run_gate(cfg, a.retriever, a.split, base, a.primary, a.tolerance, a.allow_data_change, a.n_boot)
    md = C.render_markdown(report, meta)
    head = [f"# Cổng chất lượng truy xuất: {'ĐẠT ✅' if ok else 'KHÔNG ĐẠT ❌'}", ""]
    head += [f"- ❌ {r}" for r in reasons] + [f"- 🔼 {n} — cân nhắc `--update-baseline` nếu có chủ đích" for n in notes] + [""]
    out = "\n".join(head) + md
    sys.stdout.reconfigure(encoding="utf-8")
    print(out)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(out + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
