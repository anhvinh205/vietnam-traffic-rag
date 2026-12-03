# Lệnh thường dùng. Trên Windows dùng Git Bash/WSL, hoặc chạy trực tiếp các lệnh bên dưới.
PY ?= python
export PYTHONUTF8 = 1

.PHONY: help install install-dev lint test cov data gate eval api ui docker-build up down clean

help:            ## Liệt kê lệnh
	@grep -E '^[a-z-]+:.*##' Makefile | sed 's/:.*##/\t/'

install:         ## Cài phụ thuộc chạy API + giao diện
	$(PY) -m pip install -c requirements/constraints.txt -r requirements/api.txt -r requirements/ui.txt

install-dev:     ## Cài thêm công cụ phát triển (pytest, ruff, coverage)
	$(PY) -m pip install -c requirements/constraints.txt -r requirements/dev.txt

lint:            ## Kiểm tra mã bằng ruff
	ruff check .

test:            ## Chạy toàn bộ test
	$(PY) -m pytest

cov:             ## Test kèm độ phủ (ngưỡng 80% như CI)
	$(PY) -m pytest --cov=src --cov-report=term-missing --cov-fail-under=80

data:            ## Kiểm tra toàn vẹn dữ liệu (kho chunk, bảng sửa đổi, bộ câu hỏi)
	$(PY) -m src.ingest.validate_data

gate:            ## Cổng chống suy giảm truy xuất so với baseline đã lưu
	$(PY) -m src.eval.gate --retriever bm25 --split dev

eval:            ## Eval truy xuất BM25 + temporal trên dev
	$(PY) -m src.eval.run --retriever bm25 --split dev --temporal

api:             ## Chạy API tại http://localhost:8000 (tài liệu: /docs); không có GEMINI_API_KEY thì chỉ tra cứu
	$(PY) -m uvicorn src.api.main:app --reload --port 8000 --no-proxy-headers

ui:              ## Chạy giao diện Streamlit (in-process; đặt API_URL để gọi API)
	$(PY) -m streamlit run app/streamlit_app.py

docker-build:    ## Build image api + ui
	docker compose build

up:              ## Chạy api + ui bằng docker compose
	docker compose up --build

down:            ## Dừng và xoá container + volume
	docker compose down -v

clean:           ## Xoá cache
	find . -name __pycache__ -prune -exec rm -rf {} + ; rm -rf .pytest_cache .ruff_cache .coverage coverage.xml htmlcov
