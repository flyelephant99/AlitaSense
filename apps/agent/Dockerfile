FROM python:3.11-slim

# uv：极快的 Python 包管理器
COPY --from=ghcr.io/astral-sh/uv:0.4.18 /uv /usr/local/bin/uv

WORKDIR /app

# 系统依赖（psycopg / rdflib 编译需要）
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev curl \
    && rm -rf /var/lib/apt/lists/*

# 先复制 pyproject 让缓存生效
COPY pyproject.toml ./
RUN uv sync --no-dev

# 拷源码
COPY src ./src
COPY scripts ./scripts

ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    PATH=/app/.venv/bin:$PATH

EXPOSE 8000

CMD ["uvicorn", "alita_sense.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
