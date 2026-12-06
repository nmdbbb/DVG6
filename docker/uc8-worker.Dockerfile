# Worker suy luận UC8 (CPU). Cùng phiên bản scikit-learn với lúc huấn luyện để nạp tệp trọng số .joblib.
FROM qtdl/python:dev
WORKDIR /app
COPY analysis/requirements-uc8.txt /tmp/requirements-uc8.txt
RUN pip install --no-cache-dir --default-timeout=120 --retries 10 -r /tmp/requirements-uc8.txt joblib
ENV PYTHONUNBUFFERED=1 MPLBACKEND=Agg
