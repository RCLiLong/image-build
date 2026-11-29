# Wolfi Image Builder · Web 应用镜像
FROM python:3.12-alpine

# docker-cli：通过挂载的 /var/run/docker.sock 调用宿主机 Docker 引擎执行 build/push
# tzdata：让容器内的日志时间跟随 TZ 环境变量
RUN apk add --no-cache docker-cli tzdata

# 默认使用清华 PyPI 镜像加速国内构建，如需官方源：
#   docker build --build-arg PIP_INDEX_URL=https://pypi.org/simple .
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -i ${PIP_INDEX_URL} -r requirements.txt

COPY app ./app

ENV PYTHONUNBUFFERED=1 \
    DATA_DIR=/app/data

EXPOSE 8000
VOLUME ["/app/data"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
