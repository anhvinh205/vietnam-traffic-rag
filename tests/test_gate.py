"""Test cổng chống suy giảm truy xuất (src/eval/gate.py)."""
import pytest
import yaml
from conftest import requires_data

from src.eval import gate


def _report(rows):
    return {"pairs": [{"rows": [dict(metric=m, delta=d, verdict=v, ci=[d - 0.05, d + 0.05]) for m, d, v in rows]}]}


def test_judge_passes_when_nothing_changed():
    ok, reasons, notes = gate.judge(_report([("dieu.mrr", 0.0, "chưa phân biệt được"), ("chunk.mrr", 0.0, "chưa phân biệt được")]), [])
    assert ok and reasons == [] and notes == []


def test_judge_fails_on_primary_drop_beyond_tolerance_even_if_ci_includes_zero():
    ok, reasons, _ = gate.judge(_report([("dieu.mrr", -0.02, "chưa phân biệt được")]), [], tolerance=0.005)
    assert not ok and "dieu.mrr giảm" in reasons[0]
    assert gate.judge(_report([("dieu.mrr", -0.004, "chưa phân biệt được")]), [], tolerance=0.005)[0]            # trong ngưỡng: đạt


@pytest.mark.parametrize("verdict", ["kém hơn", "xu hướng kém hơn"])
def test_judge_fails_on_any_metric_with_bad_verdict(verdict):
    ok, reasons, _ = gate.judge(_report([("dieu.mrr", 0.0, "chưa phân biệt được"), ("chunk.hit@5", -0.1, verdict)]), [])
    assert not ok and any("chunk.hit@5" in r for r in reasons)


def test_judge_improvement_passes_with_a_note_and_data_change_fails():
    ok, reasons, notes = gate.judge(_report([("dieu.mrr", 0.08, "tốt hơn")]), [])
    assert ok and notes == ["dieu.mrr: cải thiện +0.080"]
    ok, reasons, _ = gate.judge(_report([("dieu.mrr", 0.0, "chưa phân biệt được")]), ["corpus_sha256 đổi"])
    assert not ok and reasons == ["corpus_sha256 đổi"]
    ok, reasons, _ = gate.judge({"pairs": [{"rows": []}]}, [])
    assert not ok and "không có metric chính" in reasons[0]


@requires_data
def test_gate_end_to_end_passes_on_identical_code_and_fails_on_real_regression(tmp_path, capsys):
    base = str(tmp_path / "baseline.json")
    assert gate.main(["--retriever", "bm25", "--split", "dev", "--baseline", base, "--update-baseline", "--n-boot", "300"]) == 0
    assert gate.main(["--retriever", "bm25", "--split", "dev", "--baseline", base, "--n-boot", "300"]) == 0       # cùng mã, BM25 tất định: Δ = 0
    cfg = yaml.safe_load(open("configs/baseline.yaml", encoding="utf-8"))
    cfg["temporal"]["pull_amendments"] = False                                                                       # tắt tính năng chính -> suy giảm thật
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    capsys.readouterr()
    assert gate.main(["--config", str(bad), "--retriever", "bm25", "--split", "dev", "--baseline", base, "--n-boot", "300"]) == 1
    out = capsys.readouterr().out
    assert "KHÔNG ĐẠT" in out and "dieu.mrr giảm" in out
    assert gate.main(["--config", str(bad), "--retriever", "bm25", "--split", "dev", "--baseline", base, "--n-boot", "300", "--tolerance", "0.5"]) == 1   # vẫn đỏ vì CI loại 0


def test_gate_requires_an_existing_baseline(tmp_path):
    with pytest.raises(SystemExit, match="Chưa có baseline"):
        gate.run_gate({"eval": {}}, "bm25", "dev", str(tmp_path / "none.json"))


@requires_data
def test_partial_baseline_cannot_pass(tmp_path):
    import json
    from pathlib import Path
    from src.config import load_config
    cfg = load_config()
    base = json.loads(Path("eval/baselines/bm25_temporal_dev.json").read_text(encoding="utf8"))
    base["reachability"] = base["reachability"][:2]
    path = tmp_path / "partial.json"
    path.write_text(json.dumps(base), encoding="utf8")
    ok, issues, *_ = gate.run_gate(cfg, "bm25", "dev", path, n_boot=100)
    assert not ok and any("thiếu hoặc trùng" in message for message in issues)
