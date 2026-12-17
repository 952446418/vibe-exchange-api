# LinkGen 活动后端。多阶段不必要（纯 Python），直接装依赖跑 uvicorn。
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Shanghai

WORKDIR /app

# 默认官方源；国内机器构建时传 --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ARG PIP_INDEX_URL=https://pypi.org/simple
ENV PIP_INDEX_URL=${PIP_INDEX_URL}

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY scripts ./scripts

# 非 root 运行：容器被拿下也只是普通用户
RUN useradd --create-home --uid 10001 vibe \
    && mkdir -p /app/var/media \
    && chown -R vibe:vibe /app
USER vibe

EXPOSE 8000

# proxy-headers + forwarded-allow-ips：让 X-Forwarded-For 生效（风控按真实 IP 聚合）
# workers=2：内存限流必须换 Redis（compose 里已设 RATE_LIMIT_BACKEND=redis）
CMD ["uvicorn", "app.main:app", \
     "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "2", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
