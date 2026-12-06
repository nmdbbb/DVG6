# Worker cuML cho mô hình phân cụm (cần GPU NVIDIA; wheel cuml-cu12 kèm thư viện CUDA 12, host chỉ cần driver).
FROM qtdl/python:dev
WORKDIR /app
COPY analysis/requirements-clustering.txt /tmp/requirements-clustering.txt
RUN pip install --no-cache-dir --default-timeout=120 --retries 10 \
    --extra-index-url https://pypi.nvidia.com -r /tmp/requirements-clustering.txt
ENV PYTHONUNBUFFERED=1
