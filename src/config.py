import yaml
from pathlib import Path

REQUIRED = ["corpus", "tokenizer", "bm25", "retrieval", "eval"]

def load_config(path="configs/baseline.yaml"):
    cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED if k not in cfg]
    if missing:
        raise ValueError(f"Thiếu mục cấu hình: {missing}")
    return cfg
