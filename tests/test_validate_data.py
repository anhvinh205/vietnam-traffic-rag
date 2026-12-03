"""Test bộ kiểm tra toàn vẹn dữ liệu (src/ingest/validate_data.py) và trường breadcrumb của chunk."""
import copy
import csv

import yaml
from conftest import requires_data

from src.ingest import validate_data as vd


def _chunk(i, text="nội dung", **k):
    return {"id": i, "doc": "D", "dieu": "1", "khoan": None, "diem": None, "text": text, "index_text": text, **k}


def test_check_chunks_flags_duplicates_missing_fields_empty_text_and_absent_docs():
    corpus = [_chunk("a"), _chunk("a"), _chunk("b", text="  "), {"id": "c", "doc": "D"}]
    problems, per_doc = vd.check_chunks(corpus, ["D", "E"])
    joined = "\n".join(problems)
    assert "id chunk trùng: a (2 lần)" in joined and "chunk b rỗng" in joined and "chunk c thiếu trường" in joined and "văn bản E không có chunk nào" in joined
    assert per_doc == {"D": 4}
    assert vd.check_chunks([_chunk("a"), _chunk("b")], ["D"])[0] == []


def test_check_csv_requires_columns_and_valid_dates(tmp_path):
    p = tmp_path / "a.csv"
    p.write_text("van_ban_sua,dieu_sua\nx,1\n", encoding="utf-8")
    assert "thiếu cột" in vd.check_csv(p)[0]
    cols = list(vd.REQUIRED_CSV_COLS)
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, cols); w.writeheader()
        w.writerow({c: "" for c in cols} | {"hieu_luc_tu": "2026-08-15"})
        w.writerow({c: "" for c in cols} | {"hieu_luc_tu": "15/08/2026"})
        w.writerow({c: "" for c in cols} | {"hieu_luc_tu": "2026-13-40"})
    problems = vd.check_csv(p)
    assert len(problems) == 2 and ":3 " in problems[0] and ":4 " in problems[1]


@requires_data
def test_real_data_is_valid_and_hash_is_stable():
    from src.config import load_config
    problems, info = vd.validate(load_config("configs/baseline.yaml"))
    assert problems == [] and info["n_chunks"] == 1892 and info["corpus_sha256"].startswith("42919afc3569") and info["n_edges"] >= 80


@requires_data
def test_real_data_corruption_is_detected(tmp_path):
    from src.config import load_config
    rows = list(csv.DictReader(open("data/amendments.csv", encoding="utf-8-sig", newline="")))
    fields = list(rows[0].keys())
    rows[0]["dieu"] = "9999"                                                      # vị trí bị sửa không tồn tại trong văn bản gốc
    bad = tmp_path / "amendments.csv"
    with open(bad, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fields); w.writeheader(); w.writerows(rows)
    cfg = copy.deepcopy(load_config("configs/baseline.yaml"))
    cfg["temporal"]["amendments"] = str(bad)
    problems, _ = vd.validate(cfg)
    assert any("9999" in p for p in problems)


@requires_data
def test_main_exit_codes(tmp_path, capsys):
    assert vd.main([]) == 0
    cfg = yaml.safe_load(open("configs/baseline.yaml", encoding="utf-8"))
    cfg["corpus"]["files"][0]["path"] = str(tmp_path / "khong_ton_tai.jsonl")
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    assert vd.main(["--config", str(p)]) == 1 and "thiếu dữ liệu đã parse" in capsys.readouterr().out


@requires_data
def test_chunks_carry_breadcrumb_for_display_without_changing_the_corpus_hash():
    from src.config import load_config
    from src.retrieval.corpus import corpus_sha256, load_corpus
    c = load_corpus(load_config("configs/baseline.yaml"))
    assert all(x["breadcrumb"] for x in c) and corpus_sha256(c).startswith("42919afc3569")


@requires_data
def test_validator_uses_the_selected_questions_file(tmp_path):
    from src.config import load_config
    cfg = load_config()
    questions = tmp_path / "questions.jsonl"
    cfg["eval"]["questions"] = str(questions)
    for contents in (None, "", "{}"):
        if contents is not None:
            questions.write_text(contents, encoding="utf8")
        issues, info = vd.validate(cfg)
        assert issues and info.get("n_questions", 0) == 0
