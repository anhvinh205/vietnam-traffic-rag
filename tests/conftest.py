"""Cấu hình pytest dùng chung: đánh dấu test cần dữ liệu thật (data/processed) để CI trên bản clone sạch vẫn chạy được."""
from pathlib import Path

import pytest

DATA_OK = all(Path(p).exists() for p in (
    "data/processed/36-2024-qh15.jsonl", "data/processed/168-2024-nd-cp.jsonl",
    "data/processed/238-2026-nd-cp.jsonl", "data/processed/118-2025-qh15.jsonl"))

requires_data = pytest.mark.skipif(not DATA_OK, reason="cần data/processed (xem README, mục Dữ liệu)")
