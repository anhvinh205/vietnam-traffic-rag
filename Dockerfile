# syntax=docker/dockerfile:1.7
# Ba đích build (docker build --target <đích>):
#   api         FastAPI + BM25 + đồ thị sửa đổi (nhẹ, ~200 MB, không cần torch)         <- mặc định để triển khai
#   api-hybrid  như api nhưng retriever hybrid/dense (kéo torch CPU + tải model ~0.5 GB)
#   ui          giao diện Streamlit gọi API qua HTTP (API_URL)
ARG PYTHON_VERSION=3.12

# ---------------------------------------------------------------- nền chung
FROM python:${PYTHON_VERSION}-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin app

# ---------------------------------------------------------------- phụ thuộc (tách lớp để cache khi chỉ đổi mã)
FROM base AS deps-api
COPY requirements.txt ./
COPY requirements/api.txt requirements/constraints.txt ./requirements/
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install -c requirements/constraints.txt -r requirements/api.txt

FROM base AS deps-ui
COPY requirements/ui.txt requirements/constraints.txt ./requirements/
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install -c requirements/constraints.txt -r requirements/ui.txt

FROM deps-api AS deps-hybrid
COPY requirements/dense.txt ./requirements/
ENV HF_HOME=/opt/hf
RUN /opt/venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu \
 && /opt/venv/bin/pip install -c requirements/constraints.txt -r requirements/dense.txt \
 && /opt/venv/bin/python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('intfloat/multilingual-e5-small')"

# ---------------------------------------------------------------- mã + dữ liệu chạy (không gồm tests, runs, reports, eval)
FROM base AS code
COPY src ./src
COPY configs ./configs
COPY data/manifest.json data/amendments.csv data/original_effective.csv ./data/
COPY data/processed ./data/processed

# ---------------------------------------------------------------- đích: api
FROM base AS api
ARG GIT_SHA=unknown
ARG VERSION=0.1.0
LABEL org.opencontainers.image.title="vn-traffic-rag-api" \
      org.opencontainers.image.description="Hỏi đáp pháp luật giao thông theo thời điểm (FastAPI)" \
      org.opencontainers.image.revision="${GIT_SHA}" org.opencontainers.image.version="${VERSION}"
ENV PATH="/opt/venv/bin:$PATH" GIT_SHA=${GIT_SHA} RETRIEVER=bm25 LOG_FORMAT=json PORT=8000
COPY --from=deps-api /opt/venv /opt/venv
COPY --from=code --chown=app:app /app /app
# Thư mục cache LLM tạo sẵn với đúng chủ sở hữu: volume đặt tên mới tạo sẽ kế thừa quyền này (nếu không sẽ thuộc root và container không ghi được).
RUN mkdir -p /cache && chown 10001:10001 /cache
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:%s/ready' % os.environ.get('PORT','8000'), timeout=4)"]
# Một worker: chỉ mục BM25 và bộ đếm giới hạn tốc độ nằm trong bộ nhớ; mở rộng bằng cách chạy thêm bản sao (replica).
CMD ["sh", "-c", "exec uvicorn src.api.main:app --host 0.0.0.0 --port ${PORT} --no-server-header --no-proxy-headers"]

# ---------------------------------------------------------------- đích: api-hybrid
FROM api AS api-hybrid
USER 0:0
COPY --from=deps-hybrid /opt/venv /opt/venv
COPY --from=deps-hybrid /opt/hf /opt/hf
ENV RETRIEVER=hybrid HF_HOME=/opt/hf HF_HUB_OFFLINE=1
# Embedding của kho chunk được tính lần đầu rồi lưu vào /app/artifacts; gắn volume vào đó để không tính lại khi khởi động lại.
RUN mkdir -p /app/artifacts && chown app:app /app/artifacts
USER 10001:10001

# ---------------------------------------------------------------- đích: ui
FROM base AS ui
ARG GIT_SHA=unknown
LABEL org.opencontainers.image.title="vn-traffic-rag-ui" org.opencontainers.image.revision="${GIT_SHA}"
ENV PATH="/opt/venv/bin:$PATH" API_URL=http://api:8000
COPY --from=deps-ui /opt/venv /opt/venv
COPY --chown=app:app app ./app
COPY --chown=app:app src/__init__.py ./src/__init__.py
COPY --chown=app:app src/ui ./src/ui
USER 10001:10001
EXPOSE 8501
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"]
CMD ["python", "-m", "streamlit", "run", "app/streamlit_app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true", "--browser.gatherUsageStats=false"]
